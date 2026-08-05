import csv
import logging
import os
import random
import tarfile
import threading
import time
from datetime import datetime, timezone

from app import fake_data
from app import markers

logger = logging.getLogger("file-intake.generator")

# Guards run_burst() so two overlapping bursts (e.g. a double click) never
# run concurrently. Per-file filenames are already unique (see
# fake_data.build_file_stem), so concurrent generation would actually be
# *safe* -- this lock exists to keep one burst's reported count/duration
# meaningful, not to prevent a filesystem race.
_burst_lock = threading.Lock()


class GenerationError(Exception):
    pass


class BurstAlreadyInProgress(Exception):
    pass


def generate_csv(csv_path: str, row_count: int, config, rng=random) -> markers.MarkerStats:
    """Writes `row_count` rows to `csv_path`. Each row is, independently,
    a ~`config.marker_event_percentage`% chance to be a "fish in the
    barrel" marker row (see app/markers.py) -- most rows are always normal
    synthetic data. Returns the per-file MarkerStats for the caller's
    aggregate log line; individual marker rows/values are never logged.
    """
    base_time = datetime.now(timezone.utc)
    stats = markers.MarkerStats()

    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(fake_data.CSV_HEADER)
        for _ in range(row_count):
            row_values = fake_data.build_row(base_time)
            if markers.is_marker_row(rng, config.marker_event_percentage):
                row = dict(zip(fake_data.CSV_HEADER, row_values))
                categories = markers.choose_marker_categories(
                    rng, config.marker_min_fields_per_event, config.marker_max_fields_per_event
                )
                markers.apply_marker(row, categories, rng)
                stats.record(categories)
                row_values = [row[field_name] for field_name in fake_data.CSV_HEADER]
            writer.writerow(row_values)
        fh.flush()
        os.fsync(fh.fileno())

    return stats


def build_archive(csv_path: str, tgz_path: str) -> None:
    arcname = os.path.basename(csv_path)
    with tarfile.open(tgz_path, "w:gz") as tar:
        tar.add(csv_path, arcname=arcname)


def validate_archive(tgz_path: str, expected_member: str) -> bool:
    try:
        with tarfile.open(tgz_path, "r:gz") as tar:
            names = tar.getnames()
    except tarfile.TarError:
        return False
    return names == [expected_member]


def atomic_move(src_path: str, dest_directory: str) -> str:
    dest_path = os.path.join(dest_directory, os.path.basename(src_path))
    os.replace(src_path, dest_path)
    return dest_path


def _quarantine(path: str) -> None:
    if not os.path.exists(path):
        return
    failed_path = f"{path}.failed"
    try:
        os.replace(path, failed_path)
        logger.error("retained_failed_file path=%s", failed_path)
    except OSError:
        logger.exception("failed_to_retain_failed_file path=%s", path)


def process_single_file(config, index: int) -> bool:
    """Returns True if the file was generated, validated, and moved into
    archive/ successfully; False if it failed and was quarantined. Never
    raises -- a single bad file must never stop the caller (the interval
    loop, or a burst) from continuing to the next one."""
    start = time.monotonic()
    stem = fake_data.build_file_stem()
    csv_filename = f"{stem}.csv"
    tgz_filename = f"{stem}.tgz"
    csv_path = os.path.join(config.generator_working_directory, csv_filename)
    tgz_path = os.path.join(config.generator_working_directory, tgz_filename)

    logger.info("file_generation_started index=%s filename=%s", index, csv_filename)

    try:
        row_count = random.randint(config.min_rows_per_file, config.max_rows_per_file)

        marker_stats = generate_csv(csv_path, row_count, config)
        logger.info("csv_completed path=%s rows=%s", csv_path, row_count)

        build_archive(csv_path, tgz_path)
        logger.info("archive_completed path=%s", tgz_path)

        if not validate_archive(tgz_path, csv_filename):
            raise GenerationError(f"archive validation failed for {tgz_path}")

        size_bytes = os.path.getsize(tgz_path)
        dest_path = atomic_move(tgz_path, config.archive_directory)
        os.remove(csv_path)

        duration_ms = int((time.monotonic() - start) * 1000)
        marker_fields = marker_stats.as_log_fields(row_count)
        logger.info(
            "event_file_created filename=%s rows=%s size_bytes=%s archive_path=%s duration_ms=%s "
            "marker_rows=%s marker_percentage=%s fish_user_markers=%s dog_server_markers=%s "
            "knight_database_markers=%s server_ip_markers=%s client_ip_markers=%s sql_verb_markers=%s",
            tgz_filename,
            row_count,
            size_bytes,
            dest_path,
            duration_ms,
            marker_fields["marker_rows"],
            marker_fields["marker_percentage"],
            marker_fields["fish_user_markers"],
            marker_fields["dog_server_markers"],
            marker_fields["knight_database_markers"],
            marker_fields["server_ip_markers"],
            marker_fields["client_ip_markers"],
            marker_fields["sql_verb_markers"],
        )
        return True
    except Exception:
        logger.exception("file_generation_failed filename=%s", csv_filename)
        _quarantine(tgz_path)
        _quarantine(csv_path)
        return False


def run_interval(config) -> None:
    logger.info("generation_interval_started")
    file_count = random.randint(config.min_files_per_interval, config.max_files_per_interval)
    logger.info("files_selected_for_interval count=%s", file_count)
    for index in range(1, file_count + 1):
        process_single_file(config, index)
    logger.info("generation_interval_completed files=%s", file_count)


def run_burst(config, file_count: int = None) -> dict:
    """Generates `file_count` (default config.burst_file_count) files
    immediately -- the "100 files burst" manual on-demand action triggered
    from the dashboard's File Intake card. Independent of the normal
    interval loop and runs regardless of whether the worker is currently
    started or stopped, since the whole point is deliberately injecting
    data on demand rather than waiting for (or enabling) the regular
    cadence.

    Raises BurstAlreadyInProgress instead of running if another burst is
    already in flight -- see _burst_lock above for why that's a UX
    safeguard rather than a correctness requirement.
    """
    if not _burst_lock.acquire(blocking=False):
        raise BurstAlreadyInProgress("a burst is already running")

    try:
        count = config.burst_file_count if file_count is None else file_count
        start = time.monotonic()
        logger.info("burst_started file_count=%s", count)

        succeeded = 0
        failed = 0
        for index in range(1, count + 1):
            if process_single_file(config, index):
                succeeded += 1
            else:
                failed += 1

        duration_ms = int((time.monotonic() - start) * 1000)
        logger.info(
            "burst_completed requested=%s succeeded=%s failed=%s duration_ms=%s",
            count,
            succeeded,
            failed,
            duration_ms,
        )
        return {
            "requested": count,
            "succeeded": succeeded,
            "failed": failed,
            "duration_ms": duration_ms,
        }
    finally:
        _burst_lock.release()
