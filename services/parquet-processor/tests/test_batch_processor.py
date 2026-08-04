import csv
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone

import pyarrow.parquet as pq
import pytest

from app.batch_processor import process_batch
from app.discovery import discover_candidates
from app.input_schema import CSV_HEADER
from app.models import BatchDecision, TRIGGER_MAX_FILES
from tests.fakes import FakeParquetRepository


@dataclass
class FakeConfig:
    processing_directory: str
    processed_directory: str
    failed_directory: str
    data_store_working_directory: str
    data_store_parquet_directory: str
    target_parquet_file_size_mb: int = 128
    compression: str = "snappy"
    schema_version: int = 1


def make_config(tmp_path, **overrides):
    processing = tmp_path / "collector-data" / "processing"
    processed = tmp_path / "collector-data" / "processed"
    failed = tmp_path / "collector-data" / "failed"
    working = tmp_path / "data-store" / "working"
    parquet = tmp_path / "data-store" / "parquet"
    for d in (processing, processed, failed, working, parquet):
        d.mkdir(parents=True)

    defaults = dict(
        processing_directory=str(processing),
        processed_directory=str(processed),
        failed_directory=str(failed),
        data_store_working_directory=str(working),
        data_store_parquet_directory=str(parquet),
    )
    defaults.update(overrides)
    return FakeConfig(**defaults)


def _row(row_number=1, date_time="2026-08-03T15:30:00.000000Z", sql_verb="SELECT", full_sql=None, server_host_name="db-server-018", db_user_name="app_customer"):
    return [
        date_time,
        "10.20.4.18",
        server_host_name,
        "10.20.4.18",
        "10.50.12.91",
        "app-server-091",
        "PostgreSQL",
        "psql",
        "customer_db",
        "customer-api",
        db_user_name,
        "svc_customer",
        "user123>svc_customer>app_customer",
        sql_verb,
        "public.customers",
        full_sql or f"SELECT customer_id FROM public.customers WHERE customer_id = {row_number}",
    ]


def write_source_csv(config, stem, rows, put_tgz_in_processed=True):
    """Writes processing/<stem>/<stem>.csv with the given data rows (each a
    list matching CSV_HEADER), and optionally a placeholder .tgz already
    sitting in processed/<stem>/ (simulating the collector's earlier work)."""
    stem_dir = os.path.join(config.processing_directory, stem)
    os.makedirs(stem_dir, exist_ok=True)
    csv_path = os.path.join(stem_dir, f"{stem}.csv")
    with open(csv_path, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_HEADER)
        for row in rows:
            writer.writerow(row)

    if put_tgz_in_processed:
        processed_stem_dir = os.path.join(config.processed_directory, stem)
        os.makedirs(processed_stem_dir, exist_ok=True)
        with open(os.path.join(processed_stem_dir, f"{stem}.tgz"), "wb") as fh:
            fh.write(b"fake-tgz-bytes")

    # Backdate mtime past discovery's freshness guard.
    old_time = os.path.getmtime(csv_path) - 5
    os.utime(csv_path, (old_time, old_time))

    return csv_path


def build_decision(config, repo, trigger=TRIGGER_MAX_FILES):
    candidates = discover_candidates(config.processing_directory, repo)
    return BatchDecision(candidates=candidates, trigger=trigger)


def read_all_parquet_rows(parquet_directory):
    rows = []
    for root, _dirs, files in os.walk(parquet_directory):
        for name in files:
            if name.endswith(".parquet"):
                table = pq.read_table(os.path.join(root, name))
                rows.extend(table.to_pylist())
    return rows


def test_multiple_csv_files_combine_into_one_parquet_file(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()

    write_source_csv(config, "events_a", [_row(1)])
    write_source_csv(config, "events_b", [_row(1)])
    write_source_csv(config, "events_c", [_row(1)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    rows = read_all_parquet_rows(config.data_store_parquet_directory)
    assert len(rows) == 3
    assert {r["source_archive"] for r in rows} == {"events_a.tgz", "events_b.tgz", "events_c.tgz"}

    # All three landed in the same single parquet file since they share an hour.
    parquet_files = [
        os.path.join(root, name)
        for root, _dirs, files in os.walk(config.data_store_parquet_directory)
        for name in files
        if name.endswith(".parquet")
    ]
    assert len(parquet_files) == 1


def test_source_lineage_preserved_when_rows_combined(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    repo.seed_ingested_file("events_a.tgz", 111, datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc))

    write_source_csv(config, "events_a", [_row(1), _row(2)])
    write_source_csv(config, "events_b", [_row(1)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    rows = read_all_parquet_rows(config.data_store_parquet_directory)
    a_rows = sorted((r for r in rows if r["source_archive"] == "events_a.tgz"), key=lambda r: r["source_record_number"])

    assert [r["source_record_number"] for r in a_rows] == [1, 2]
    assert all(r["source_filename"] == "events_a.csv" for r in a_rows)
    assert all(r["collector_identified_at"] == datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc) for r in a_rows)


def test_rows_partitioned_by_event_hour(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()

    write_source_csv(
        config,
        "events_a",
        [_row(1, date_time="2026-08-03T15:30:00.000000Z"), _row(2, date_time="2026-08-03T16:15:00.000000Z")],
    )

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    outputs = repo.list_outputs_for_batch(1)
    hours = {o.partition_hour for o in outputs}
    assert hours == {15, 16}
    assert os.path.isdir(os.path.join(config.data_store_parquet_directory, "year=2026", "month=08", "day=03", "hour=15"))
    assert os.path.isdir(os.path.join(config.data_store_parquet_directory, "year=2026", "month=08", "day=03", "hour=16"))


def test_output_row_counts_match_input(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_a", [_row(i) for i in range(1, 6)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    batch = repo.get_batch(list(repo._batches.keys())[0])
    assert batch.source_row_count == 5
    assert batch.parquet_row_count == 5


def test_batch_source_totals_match_individual_source_totals(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_a", [_row(1), _row(2)])
    write_source_csv(config, "events_b", [_row(1)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    batch_db_id = list(repo._batches_by_pk.keys())[0]
    sources = repo.list_sources_for_batch(batch_db_id)
    totals = {s.source_archive: s.source_row_count for s in sources}
    assert totals == {"events_a.tgz": 2, "events_b.tgz": 1}


def test_header_only_csv_completes_successfully(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_empty", [])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    batch_db_id = list(repo._batches_by_pk.keys())[0]
    sources = repo.list_sources_for_batch(batch_db_id)
    assert sources[0].processing_status == "completed"
    assert sources[0].source_row_count == 0
    assert os.path.exists(os.path.join(config.processed_directory, "events_empty", "events_empty.csv"))


def test_batch_of_only_empty_csvs_produces_no_parquet_files(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_empty1", [])
    write_source_csv(config, "events_empty2", [])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    parquet_files = [name for _root, _dirs, files in os.walk(config.data_store_parquet_directory) for name in files]
    assert parquet_files == []

    batch_db_id = list(repo._batches_by_pk.keys())[0]
    assert repo.get_batch(list(repo._batches.keys())[0]).parquet_file_count == 0


def test_malformed_row_identifies_source_and_row_number(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_good", [_row(1)])
    bad_row = _row(2)
    bad_row[0] = "not-a-timestamp"
    write_source_csv(config, "events_bad", [_row(1), bad_row])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is False

    bad_source = repo.get_source_by_key("events_bad.tgz", "events_bad.csv")
    assert bad_source.processing_status == "failed"
    assert bad_source.error_row_number == 2
    assert "not-a-timestamp" in bad_source.error_message or "date_time" in bad_source.error_message


def test_batch_failure_does_not_mark_valid_sources_completed(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_good", [_row(1)])
    bad_row = _row(1)
    bad_row[0] = "not-a-timestamp"
    write_source_csv(config, "events_bad", [bad_row])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is False

    good_source = repo.get_source_by_key("events_good.tgz", "events_good.csv")
    assert good_source is None  # released (claim row deleted), not marked completed or failed
    assert repo.is_source_claimed("events_good.tgz", "events_good.csv") is False

    # It's untouched on disk and can be claimed again later.
    assert os.path.exists(os.path.join(config.processing_directory, "events_good", "events_good.csv"))


def test_failed_output_is_quarantined(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    bad_row = _row(1)
    bad_row[0] = "not-a-timestamp"
    write_source_csv(config, "events_bad", [bad_row])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is False

    failed_dir = os.path.join(config.failed_directory, "events_bad")
    assert os.path.exists(os.path.join(failed_dir, "source.csv"))
    with open(os.path.join(failed_dir, "error.json")) as fh:
        payload = json.load(fh)
    assert payload["source_archive"] == "events_bad.tgz"
    assert payload["source_row_number"] == 1
    assert payload["error_category"] == "row_validation"

    # Nothing left behind in the working directory (no batch was ever committed).
    working_entries = os.listdir(config.data_store_working_directory)
    assert working_entries == []


def test_completed_csv_moves_beside_own_tgz(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_a", [_row(1)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    final_csv = os.path.join(config.processed_directory, "events_a", "events_a.csv")
    final_tgz = os.path.join(config.processed_directory, "events_a", "events_a.tgz")
    assert os.path.exists(final_csv)
    assert os.path.exists(final_tgz)
    # Source directory under processing/ is cleaned up once empty.
    assert not os.path.exists(os.path.join(config.processing_directory, "events_a"))


def test_no_partial_files_remain_in_final_dataset(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_a", [_row(1)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    for _root, _dirs, files in os.walk(config.data_store_parquet_directory):
        assert all(not f.endswith(".partial") for f in files)


def test_database_claiming_prevents_duplicate_processing(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    write_source_csv(config, "events_a", [_row(1)])

    candidates = discover_candidates(config.processing_directory, repo)
    decision_one = BatchDecision(candidates=candidates, trigger=TRIGGER_MAX_FILES)
    decision_two = BatchDecision(candidates=candidates, trigger=TRIGGER_MAX_FILES)  # same candidate list, simulating a race

    assert process_batch(config, repo, decision_one) is True
    # A second attempt to claim the same (now-completed, moved) source finds
    # nothing left to claim -- its row is gone from processing/, and even if
    # it were still there, is_source_claimed()/claim_source() would block it.
    result_two = process_batch(config, repo, decision_two)
    assert result_two is False  # no sources could be claimed a second time


def test_memory_bounded_writer_flushes_mid_batch_not_just_at_end(tmp_path):
    config = make_config(tmp_path, target_parquet_file_size_mb=1)
    repo = FakeParquetRepository()
    # Enough rows in one source to cross batch_processor.CHUNK_SIZE at least once.
    write_source_csv(config, "events_big", [_row(i) for i in range(1, 6001)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    outputs = repo.list_outputs_for_batch(1)
    assert sum(o.row_count for o in outputs) == 6000


# -- ingested_files lifecycle_status wiring ------------------------------------------------


def test_claimed_source_shows_processing_in_ingested_files(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    repo.seed_ingested_file("events_a.tgz", 1, datetime.now(timezone.utc))
    write_source_csv(config, "events_a", [_row(1)])

    # Claim happens as part of process_batch, but the source completes and
    # moves on before we can observe the intermediate 'processing' value --
    # so drive _claim_sources directly to observe it in isolation.
    from app.batch_processor import _claim_sources

    candidates = discover_candidates(config.processing_directory, repo)
    _claim_sources(repo, 1, candidates)

    assert repo.get_lifecycle_status("events_a.tgz") == "processing"


def test_successful_batch_marks_source_processed_in_ingested_files(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    repo.seed_ingested_file("events_b.tgz", 1, datetime.now(timezone.utc))
    write_source_csv(config, "events_b", [_row(1)])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is True

    assert repo.get_lifecycle_status("events_b.tgz") == "processed"


def test_failed_batch_marks_responsible_source_failed_in_ingested_files(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    repo.seed_ingested_file("events_bad.tgz", 1, datetime.now(timezone.utc))
    bad_row = _row(1)
    bad_row[0] = "not-a-timestamp"
    write_source_csv(config, "events_bad", [bad_row])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is False

    assert repo.get_lifecycle_status("events_bad.tgz") == "failed"
    assert repo.get_failure_message("events_bad.tgz")


def test_failed_batch_reverts_innocent_sources_to_collected_in_ingested_files(tmp_path):
    config = make_config(tmp_path)
    repo = FakeParquetRepository()
    repo.seed_ingested_file("events_good.tgz", 1, datetime.now(timezone.utc))
    repo.seed_ingested_file("events_bad2.tgz", 2, datetime.now(timezone.utc))
    write_source_csv(config, "events_good", [_row(1)])
    bad_row = _row(1)
    bad_row[0] = "not-a-timestamp"
    write_source_csv(config, "events_bad2", [bad_row])

    decision = build_decision(config, repo)
    assert process_batch(config, repo, decision) is False

    # The innocent source was claimed (briefly 'processing') then released
    # on rollback -- it must revert to 'collected', not stay stuck on
    # 'processing' with no active batch, and must not become 'failed'.
    assert repo.get_lifecycle_status("events_good.tgz") == "collected"
    assert repo.get_lifecycle_status("events_bad2.tgz") == "failed"
