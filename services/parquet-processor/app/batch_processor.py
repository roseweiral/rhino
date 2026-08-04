import csv
import json
import logging
import os
import shutil
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from app import input_schema
from app.models import SourceValidationError
from app.parquet_writer import BatchWriter, validate_parquet_file
from app.row_transform import build_output_row

logger = logging.getLogger("parquet-processor.batch_processor")

# Rows read (summed across sources) between periodic writer flush checks --
# bounds how large any single in-progress partition buffer can grow before
# it's re-evaluated against the target file size.
CHUNK_SIZE = 5000


@dataclass
class ClaimedSource:
    candidate: object  # CsvCandidate
    source_db_id: int
    ingested_file_id: Optional[int]
    collector_identified_at: Optional[datetime]
    actual_row_count: int = field(default=0)


def generate_batch_id(now=None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"


def process_batch(config, repository, decision) -> bool:
    """Runs one batch end to end per the Safe Output Workflow.

    Nothing is written to final storage (config.data_store_parquet_directory)
    or recorded as completed in the database until every claimed source has
    been fully read and validated, and every resulting Parquet output has
    itself been validated. Up to that point, all work lives under
    working_dir and is trivially discarded on any failure -- this is the
    whole rollback strategy: there's nothing to "undo" in final storage
    because nothing was ever written there before the entire batch proved
    good.

    Returns True on success, False on failure. Both outcomes are fully
    logged and recorded internally; the caller just moves on to the next
    poll cycle either way.
    """
    batch_id = generate_batch_id()
    logger.info(
        "batch_started batch_id=%s trigger=%s candidate_files=%s",
        batch_id,
        decision.trigger,
        len(decision.candidates),
    )
    start = time.monotonic()

    batch_db_id = repository.create_batch(batch_id, config.schema_version)

    claimed = _claim_sources(repository, batch_db_id, decision.candidates)
    if not claimed:
        logger.error("batch_no_sources_claimed batch_id=%s", batch_id)
        repository.mark_batch_failed(batch_db_id, "no sources could be claimed", datetime.now(timezone.utc))
        return False

    logger.info(
        "files_claimed batch_id=%s count=%s source_rows=%s",
        batch_id,
        len(claimed),
        sum(c.candidate.row_count for c in claimed),
    )

    working_dir = os.path.join(config.data_store_working_directory, batch_id)
    os.makedirs(working_dir, exist_ok=True)
    _write_manifest(working_dir, batch_id, claimed, decision.trigger)

    try:
        return _run_claimed_batch(config, repository, batch_id, batch_db_id, working_dir, claimed, decision, start)
    except Exception as exc:  # last-resort safety net: never crash the poll loop
        logger.exception("batch_unexpected_error batch_id=%s", batch_id)
        _rollback(config, repository, batch_id, batch_db_id, working_dir, claimed, None, str(exc))
        return False


def _run_claimed_batch(config, repository, batch_id, batch_db_id, working_dir, claimed, decision, start) -> bool:
    for claimed_source in claimed:
        try:
            _validate_header(claimed_source.candidate.path)
        except SourceValidationError as exc:
            logger.error(
                "source_header_invalid batch_id=%s filename=%s error=%s",
                batch_id,
                claimed_source.candidate.source_filename,
                exc,
            )
            _rollback(config, repository, batch_id, batch_db_id, working_dir, claimed, claimed_source, exc)
            return False

    repository.mark_batch_ready(
        batch_db_id, decision.trigger, len(claimed), sum(c.candidate.row_count for c in claimed)
    )
    processing_started_at = datetime.now(timezone.utc)
    repository.mark_batch_processing(batch_db_id, processing_started_at)

    target_size_bytes = config.target_parquet_file_size_mb * 1024 * 1024
    writer = BatchWriter(working_dir, batch_id, target_size_bytes, config.compression)

    total_input_rows = 0
    rows_since_flush_check = 0

    for claimed_source in claimed:
        repository.mark_source_processing(claimed_source.source_db_id)
        logger.info(
            "source_processing_started batch_id=%s filename=%s",
            batch_id,
            claimed_source.candidate.source_filename,
        )
        try:
            row_count = _process_source(config, batch_id, claimed_source, writer, processed_at=processing_started_at)
        except SourceValidationError as exc:
            logger.error(
                "source_row_invalid batch_id=%s filename=%s row=%s error=%s",
                batch_id,
                claimed_source.candidate.source_filename,
                exc.row_number,
                exc,
            )
            _rollback(config, repository, batch_id, batch_db_id, working_dir, claimed, claimed_source, exc)
            return False

        claimed_source.actual_row_count = row_count
        total_input_rows += row_count
        logger.info(
            "source_completed_reading batch_id=%s filename=%s rows=%s",
            batch_id,
            claimed_source.candidate.source_filename,
            row_count,
        )

        rows_since_flush_check += row_count
        if rows_since_flush_check >= CHUNK_SIZE:
            writer.maybe_flush()
            rows_since_flush_check = 0

    outputs = writer.finalize()
    total_output_rows = sum(o.row_count for o in outputs)

    if total_output_rows != total_input_rows:
        message = f"row count mismatch: input={total_input_rows} output={total_output_rows}"
        logger.error("batch_row_count_mismatch batch_id=%s message=%s", batch_id, message)
        _rollback(config, repository, batch_id, batch_db_id, working_dir, claimed, None, message)
        return False

    logger.info(
        "partitions_selected batch_id=%s partitions=%s",
        batch_id,
        sorted(o.partition_key for o in outputs),
    )

    try:
        for output in outputs:
            validate_parquet_file(output.partial_path, output.row_count)
        logger.info("output_validation_passed batch_id=%s files=%s", batch_id, len(outputs))
    except ValueError as exc:
        logger.error("batch_output_validation_failed batch_id=%s error=%s", batch_id, exc)
        _rollback(config, repository, batch_id, batch_db_id, working_dir, claimed, None, str(exc))
        return False

    for output in outputs:
        final_path = _commit_output(config, output)
        year, month, day, hour = output.partition_key
        repository.record_output(
            batch_db_id, year, month, day, hour, final_path, output.row_count, output.size_bytes
        )
        logger.info(
            "final_parquet_file_created batch_id=%s path=%s rows=%s size_bytes=%s",
            batch_id,
            final_path,
            output.row_count,
            output.size_bytes,
        )

    completed_at = datetime.now(timezone.utc)
    repository.mark_batch_completed(batch_db_id, completed_at, total_output_rows, len(outputs))

    for claimed_source in claimed:
        repository.mark_source_completed(claimed_source.source_db_id, completed_at, claimed_source.actual_row_count)
        _move_source_to_processed(claimed_source.candidate, config.processed_directory)
        repository.mark_parquet_completed(claimed_source.candidate.source_archive, completed_at)
        logger.info(
            "source_file_moved batch_id=%s filename=%s", batch_id, claimed_source.candidate.source_filename
        )

    shutil.rmtree(working_dir, ignore_errors=True)

    duration_ms = int((time.monotonic() - start) * 1000)
    logger.info(
        "batch_completed batch_id=%s source_files=%s source_rows=%s parquet_rows=%s parquet_files=%s "
        "partitions=%s total_size_bytes=%s trigger=%s duration_ms=%s",
        batch_id,
        len(claimed),
        total_input_rows,
        total_output_rows,
        len(outputs),
        len({o.partition_key for o in outputs}),
        sum(o.size_bytes for o in outputs),
        decision.trigger,
        duration_ms,
    )
    return True


# -- helpers -----------------------------------------------------------------------------


def _claim_sources(repository, batch_db_id, candidates):
    claimed = []
    for candidate in candidates:
        ingested_file = repository.get_ingested_file(candidate.source_archive)
        ingested_file_id = ingested_file["id"] if ingested_file else None
        collector_identified_at = ingested_file["identified_on_file_intake"] if ingested_file else None

        source_db_id = repository.claim_source(
            batch_db_id,
            ingested_file_id,
            candidate.source_archive,
            candidate.source_filename,
            candidate.path,
            candidate.size_bytes,
            candidate.row_count,
        )
        if source_db_id is None:
            logger.info("source_claim_lost filename=%s", candidate.source_filename)
            continue

        repository.mark_source_claimed_in_ingested_files(candidate.source_archive)
        claimed.append(
            ClaimedSource(
                candidate=candidate,
                source_db_id=source_db_id,
                ingested_file_id=ingested_file_id,
                collector_identified_at=collector_identified_at,
            )
        )
    return claimed


def _write_manifest(working_dir, batch_id, claimed, trigger) -> None:
    manifest = {
        "batch_id": batch_id,
        "trigger": trigger,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sources": [
            {
                "source_archive": c.candidate.source_archive,
                "source_filename": c.candidate.source_filename,
                "source_path": c.candidate.path,
                "expected_row_count": c.candidate.row_count,
            }
            for c in claimed
        ],
    }
    with open(os.path.join(working_dir, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2, default=str)


def _validate_header(path: str) -> None:
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            header = next(csv.reader(fh), None)
    except OSError as exc:
        raise SourceValidationError(f"cannot read source file: {exc}", row_number=None) from exc

    if header is None:
        raise SourceValidationError("CSV file is completely empty (no header row)", row_number=None)

    input_schema.validate_header(header)


def _process_source(config, batch_id, claimed_source, writer, processed_at) -> int:
    candidate = claimed_source.candidate
    row_count = 0

    with open(candidate.path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        next(reader)  # header, already validated

        for row_number, row in enumerate(reader, start=1):
            record = input_schema.validate_row(row, row_number)
            output_row = build_output_row(
                record,
                source_archive=candidate.source_archive,
                source_filename=candidate.source_filename,
                source_record_number=row_number,
                collector_identified_at=claimed_source.collector_identified_at,
                batch_id=batch_id,
                processed_at=processed_at,
                schema_version=config.schema_version,
            )
            writer.add_row(output_row)
            row_count += 1

    return row_count


def _commit_output(config, output) -> str:
    year, month, day, hour = output.partition_key
    partition_dir = os.path.join(
        config.data_store_parquet_directory,
        f"year={year:04d}",
        f"month={month:02d}",
        f"day={day:02d}",
        f"hour={hour:02d}",
    )
    os.makedirs(partition_dir, exist_ok=True)

    final_path = os.path.join(partition_dir, output.filename)
    if os.path.exists(final_path):
        # batch_id + per-partition sequence number is unique per batch, and
        # batch_ids are never reused, so this should be unreachable -- but
        # we never silently overwrite an existing final Parquet file.
        raise RuntimeError(f"refusing to overwrite existing final parquet file: {final_path}")

    os.replace(output.partial_path, final_path)
    return final_path


def _move_source_to_processed(candidate, processed_directory) -> None:
    dest_dir = os.path.join(processed_directory, candidate.stem)
    os.makedirs(dest_dir, exist_ok=True)
    os.replace(candidate.path, os.path.join(dest_dir, candidate.source_filename))
    _remove_if_empty(os.path.dirname(candidate.path))


def _remove_if_empty(directory: str) -> None:
    try:
        if os.path.isdir(directory) and not os.listdir(directory):
            os.rmdir(directory)
    except OSError:
        logger.exception("processing_dir_cleanup_failed path=%s", directory)


def _rollback(config, repository, batch_id, batch_db_id, working_dir, claimed, responsible_source, error) -> None:
    now = datetime.now(timezone.utc)
    error_message = str(error)
    error_row_number = getattr(error, "row_number", None)

    repository.mark_batch_failed(batch_db_id, error_message, now)

    if responsible_source is not None:
        repository.mark_source_failed(responsible_source.source_db_id, error_row_number, error_message, now)
        repository.mark_source_failed_in_ingested_files(responsible_source.candidate.source_archive, error_message)
        _quarantine_failed_source(config, batch_id, responsible_source.candidate, error_row_number, error_message, now)

    for claimed_source in claimed:
        if responsible_source is not None and claimed_source.source_db_id == responsible_source.source_db_id:
            continue
        # release_source() also reverts this source's ingested_files
        # lifecycle_status back to 'collected' -- see database.py.
        repository.release_source(claimed_source.source_db_id)

    shutil.rmtree(working_dir, ignore_errors=True)

    logger.error(
        "batch_failed batch_id=%s error=%s responsible_source=%s",
        batch_id,
        error_message,
        responsible_source.candidate.source_filename if responsible_source else None,
    )


def _quarantine_failed_source(config, batch_id, candidate, error_row_number, error_message, now) -> None:
    dest_dir = os.path.join(config.failed_directory, candidate.stem)
    os.makedirs(dest_dir, exist_ok=True)

    if os.path.exists(candidate.path):
        shutil.move(candidate.path, os.path.join(dest_dir, "source.csv"))

    error_payload = {
        "batch_id": batch_id,
        "source_archive": candidate.source_archive,
        "source_filename": candidate.source_filename,
        "source_row_number": error_row_number,
        "error_category": "header_validation" if error_row_number is None else "row_validation",
        "error_message": error_message,
        "failure_timestamp": now.isoformat(),
    }
    with open(os.path.join(dest_dir, "error.json"), "w") as fh:
        json.dump(error_payload, fh, indent=2)

    _remove_if_empty(os.path.dirname(candidate.path))

    logger.info(
        "failed_source_quarantined batch_id=%s filename=%s destination=%s",
        batch_id,
        candidate.source_filename,
        dest_dir,
    )
