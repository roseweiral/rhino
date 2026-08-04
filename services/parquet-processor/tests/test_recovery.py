import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.recovery import recover_stale_batches
from tests.fakes import FakeParquetRepository


@dataclass
class FakeConfig:
    data_store_working_directory: str
    stale_batch_minutes: int = 30


def test_stale_processing_batch_is_rolled_back(tmp_path):
    repo = FakeParquetRepository()
    now = datetime.now(timezone.utc)
    old_start = now - timedelta(minutes=45)

    batch_db_id = repo.create_batch("batch-old", schema_version=1)
    repo.mark_batch_ready(batch_db_id, "max_wait", 1, 10)
    repo.mark_batch_processing(batch_db_id, old_start)
    source_id = repo.claim_source(batch_db_id, None, "events_a.tgz", "events_a.csv", "/x", 100, 10)

    working_dir = tmp_path / "working" / "batch-old"
    working_dir.mkdir(parents=True)
    (working_dir / "manifest.json").write_text("{}")

    cfg = FakeConfig(data_store_working_directory=str(tmp_path / "working"))
    recovered = recover_stale_batches(cfg, repo, now=now)

    assert recovered == 1
    assert repo.get_batch("batch-old").batch_status == "failed"
    assert repo.list_sources_for_batch(batch_db_id) == []  # released
    assert not working_dir.exists()
    # The source is immediately reclaimable again.
    assert repo.is_source_claimed("events_a.tgz", "events_a.csv") is False


def test_recently_started_batch_is_not_yet_stale(tmp_path):
    repo = FakeParquetRepository()
    now = datetime.now(timezone.utc)
    recent_start = now - timedelta(minutes=5)

    batch_db_id = repo.create_batch("batch-recent", schema_version=1)
    repo.mark_batch_processing(batch_db_id, recent_start)
    repo.claim_source(batch_db_id, None, "events_b.tgz", "events_b.csv", "/x", 100, 10)

    cfg = FakeConfig(data_store_working_directory=str(tmp_path / "working"), stale_batch_minutes=30)
    recovered = recover_stale_batches(cfg, repo, now=now)

    assert recovered == 0
    assert repo.get_batch("batch-recent").batch_status == "processing"
    assert repo.is_source_claimed("events_b.tgz", "events_b.csv") is True


def test_completed_batches_are_never_touched(tmp_path):
    repo = FakeParquetRepository()
    now = datetime.now(timezone.utc)
    long_ago = now - timedelta(hours=10)

    batch_db_id = repo.create_batch("batch-done", schema_version=1)
    repo.mark_batch_processing(batch_db_id, long_ago)
    repo.mark_batch_completed(batch_db_id, long_ago, parquet_row_count=10, parquet_file_count=1)

    cfg = FakeConfig(data_store_working_directory=str(tmp_path / "working"))
    recovered = recover_stale_batches(cfg, repo, now=now)

    assert recovered == 0
    assert repo.get_batch("batch-done").batch_status == "completed"


def test_recovery_reverts_released_sources_to_collected_in_ingested_files(tmp_path):
    repo = FakeParquetRepository()
    now = datetime.now(timezone.utc)
    old_start = now - timedelta(minutes=45)

    repo.seed_ingested_file("events_a.tgz", 1, now)
    repo.mark_source_claimed_in_ingested_files("events_a.tgz")
    assert repo.get_lifecycle_status("events_a.tgz") == "processing"

    batch_db_id = repo.create_batch("batch-old", schema_version=1)
    repo.mark_batch_processing(batch_db_id, old_start)
    repo.claim_source(batch_db_id, None, "events_a.tgz", "events_a.csv", "/x", 100, 10)

    cfg = FakeConfig(data_store_working_directory=str(tmp_path / "working"))
    recover_stale_batches(cfg, repo, now=now)

    assert repo.get_lifecycle_status("events_a.tgz") == "collected"


def test_recovery_leaves_final_parquet_outputs_alone(tmp_path):
    """Recovery must never delete already-committed final Parquet files --
    only the working directory (temporary artefacts) is removed."""
    repo = FakeParquetRepository()
    now = datetime.now(timezone.utc)
    old_start = now - timedelta(minutes=45)

    parquet_dir = tmp_path / "parquet" / "year=2026" / "month=08" / "day=03" / "hour=15"
    parquet_dir.mkdir(parents=True)
    final_file = parquet_dir / "part-batch-crash-0001.parquet"
    final_file.write_text("already-committed-data")

    batch_db_id = repo.create_batch("batch-crash", schema_version=1)
    repo.mark_batch_processing(batch_db_id, old_start)
    repo.record_output(batch_db_id, 2026, 8, 3, 15, str(final_file), row_count=5, size_bytes=100)

    cfg = FakeConfig(data_store_working_directory=str(tmp_path / "working"))
    recover_stale_batches(cfg, repo, now=now)

    assert final_file.exists()
    assert repo.get_batch("batch-crash").batch_status == "failed"
