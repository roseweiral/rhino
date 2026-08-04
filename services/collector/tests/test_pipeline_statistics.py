"""Tests for PostgresFileRepository.get_pipeline_statistics(), exercised
against FakeFileRepository's mirrored implementation.

The "processing" stage and failed.batch_count are sourced from
parquet_batches / parquet_batch_sources in production (owned by
parquet-processor, not simulated here) -- tests for that JOIN logic live in
parquet-processor's own suite. Here we verify the assembly/field-mapping
contract using set_processing_stats()/set_failed_batch_count(), and the
ingested_files-derived stages (awaiting_ingestion, collected, processed,
failed.file_count) end to end against the fake's real bucketing logic.

The real SQL query (a single statement, so inherently one consistent
snapshot under Postgres MVCC) was verified directly against a live
Postgres instance during full-stack verification -- see the README.
"""

from datetime import datetime, timedelta, timezone

from tests.fakes import FakeFileRepository


def _identify(repo, filename, size_bytes=1000):
    repo.insert_identified_file(filename, size_bytes=size_bytes, identified_on=datetime.now(timezone.utc))


def test_newly_identified_file_is_counted_as_awaiting_ingestion():
    repo = FakeFileRepository()
    _identify(repo, "events_a.tgz", size_bytes=500)

    stats = repo.get_pipeline_statistics()

    assert stats.awaiting_ingestion.file_count == 1
    assert stats.awaiting_ingestion.total_size_bytes == 500
    assert stats.collected.file_count == 0


def test_stability_check_file_still_counts_as_awaiting_ingestion():
    repo = FakeFileRepository()
    _identify(repo, "events_b.tgz")
    repo.mark_stability_check_started("events_b.tgz")

    stats = repo.get_pipeline_statistics()

    assert stats.awaiting_ingestion.file_count == 1


def test_confirmed_and_extracted_file_is_counted_as_collected():
    repo = FakeFileRepository()
    _identify(repo, "events_c.tgz", size_bytes=1000)
    repo.mark_stable("events_c.tgz", size_bytes=1000)
    repo.mark_collected("events_c.tgz", csv_size_bytes=200, when=datetime.now(timezone.utc))

    stats = repo.get_pipeline_statistics()

    assert stats.awaiting_ingestion.file_count == 0
    assert stats.collected.file_count == 1
    assert stats.collected.total_size_bytes == 1200  # archive + csv


def test_claimed_source_is_counted_as_processing():
    repo = FakeFileRepository()
    repo.set_processing_stats(file_count=5, active_batch_count=2, known_row_count=1234)

    stats = repo.get_pipeline_statistics()

    assert stats.processing.file_count == 5
    assert stats.processing.active_batch_count == 2
    assert stats.processing.known_row_count == 1234


def test_completed_source_is_counted_as_processed():
    repo = FakeFileRepository()
    _identify(repo, "events_d.tgz", size_bytes=1000)
    repo.mark_collected("events_d.tgz", csv_size_bytes=300, when=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_d.tgz", datetime.now(timezone.utc))

    stats = repo.get_pipeline_statistics()

    assert stats.collected.file_count == 0
    assert stats.processed.file_count == 1


def test_retained_processed_source_contributes_to_total_retained_size():
    repo = FakeFileRepository()
    _identify(repo, "events_e.tgz", size_bytes=1_000_000)
    repo.mark_collected("events_e.tgz", csv_size_bytes=250_000, when=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_e.tgz", datetime.now(timezone.utc))

    stats = repo.get_pipeline_statistics()

    assert stats.processed.total_size_bytes == 1_250_000


def test_retention_deletion_removes_source_from_processed_count():
    repo = FakeFileRepository()
    _identify(repo, "events_f.tgz", size_bytes=1000)
    repo.mark_collected("events_f.tgz", csv_size_bytes=200, when=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_f.tgz", datetime.now(timezone.utc))
    assert repo.get_pipeline_statistics().processed.file_count == 1

    repo.mark_deleted_from_processed("events_f.tgz", datetime.now(timezone.utc))

    stats = repo.get_pipeline_statistics()
    assert stats.processed.file_count == 0


def test_retention_deletion_does_not_remove_the_historical_row():
    repo = FakeFileRepository()
    _identify(repo, "events_g.tgz", size_bytes=1000)
    repo.mark_collected("events_g.tgz", csv_size_bytes=200, when=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_g.tgz", datetime.now(timezone.utc))

    repo.mark_deleted_from_processed("events_g.tgz", datetime.now(timezone.utc))

    record = repo.get_file_record("events_g.tgz")
    assert record is not None
    assert record.lifecycle_status == "retention_deleted"
    assert record.deleted_from_processed_at is not None


def test_failed_source_is_counted_as_failed():
    repo = FakeFileRepository()
    _identify(repo, "events_h.tgz")
    repo.mark_collection_failed("events_h.tgz", "unsafe archive entry: ../evil.csv")

    stats = repo.get_pipeline_statistics()

    assert stats.failed.file_count == 1
    assert repo.get_file_record("events_h.tgz").failure_message


def test_failed_batch_count_is_independent_of_file_count():
    repo = FakeFileRepository()
    repo.set_failed_batch_count(3)

    stats = repo.get_pipeline_statistics()

    assert stats.failed.batch_count == 3
    assert stats.failed.file_count == 0


def test_one_source_is_never_counted_in_two_stages():
    repo = FakeFileRepository()
    _identify(repo, "events_i.tgz")
    _identify(repo, "events_j.tgz")
    repo.mark_collected("events_j.tgz", csv_size_bytes=100, when=datetime.now(timezone.utc))
    _identify(repo, "events_k.tgz")
    repo.mark_collected("events_k.tgz", csv_size_bytes=100, when=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_k.tgz", datetime.now(timezone.utc))
    _identify(repo, "events_l.tgz")
    repo.mark_collection_failed("events_l.tgz", "boom")

    stats = repo.get_pipeline_statistics()

    total_counted = (
        stats.awaiting_ingestion.file_count
        + stats.collected.file_count
        + stats.processed.file_count
        + stats.failed.file_count
    )
    assert total_counted == 4  # every one of the 4 rows appears in exactly one bucket
    assert stats.awaiting_ingestion.file_count == 1
    assert stats.collected.file_count == 1
    assert stats.processed.file_count == 1
    assert stats.failed.file_count == 1


def test_byte_totals_are_correct():
    repo = FakeFileRepository()
    _identify(repo, "events_m.tgz", size_bytes=111)
    _identify(repo, "events_n.tgz", size_bytes=222)

    stats = repo.get_pipeline_statistics()

    assert stats.awaiting_ingestion.total_size_bytes == 333


def test_archive_and_csv_are_treated_as_one_logical_source():
    repo = FakeFileRepository()
    _identify(repo, "events_o.tgz", size_bytes=1000)
    repo.mark_collected("events_o.tgz", csv_size_bytes=500, when=datetime.now(timezone.utc))

    stats = repo.get_pipeline_statistics()

    # One row, one file -- not two, even though it has both an archive size
    # and a csv size.
    assert stats.collected.file_count == 1
    assert stats.collected.total_size_bytes == 1500


def test_oldest_processed_timestamp_is_correct():
    repo = FakeFileRepository()
    now = datetime.now(timezone.utc)
    _identify(repo, "events_p.tgz")
    repo.mark_collected("events_p.tgz", csv_size_bytes=1, when=now)
    repo.mark_parquet_completed("events_p.tgz", now - timedelta(hours=3))

    _identify(repo, "events_q.tgz")
    repo.mark_collected("events_q.tgz", csv_size_bytes=1, when=now)
    repo.mark_parquet_completed("events_q.tgz", now - timedelta(hours=1))

    stats = repo.get_pipeline_statistics()

    assert stats.processed.oldest_processed_at == now - timedelta(hours=3)


def test_empty_pipeline_returns_zeros():
    repo = FakeFileRepository()

    stats = repo.get_pipeline_statistics()

    assert stats.awaiting_ingestion.file_count == 0
    assert stats.awaiting_ingestion.total_size_bytes == 0
    assert stats.collected.file_count == 0
    assert stats.collected.total_size_bytes == 0
    assert stats.processing.file_count == 0
    assert stats.processing.active_batch_count == 0
    assert stats.processing.known_row_count == 0
    assert stats.processed.file_count == 0
    assert stats.processed.total_size_bytes == 0
    assert stats.processed.oldest_processed_at is None
    assert stats.failed.file_count == 0
    assert stats.failed.batch_count == 0


def test_snapshot_accounts_for_every_row_exactly_once():
    """Proxy for "the query returns one consistent snapshot": every row
    inserted is reflected in exactly one stage, with no gaps or double
    counting, regardless of how many stages are queried."""
    repo = FakeFileRepository()
    for i in range(3):
        _identify(repo, f"events_awaiting_{i}.tgz")
    for i in range(2):
        _identify(repo, f"events_collected_{i}.tgz")
        repo.mark_collected(f"events_collected_{i}.tgz", csv_size_bytes=1, when=datetime.now(timezone.utc))

    stats = repo.get_pipeline_statistics()

    assert stats.awaiting_ingestion.file_count == 3
    assert stats.collected.file_count == 2
    assert stats.processed.file_count == 0
    assert stats.failed.file_count == 0


def test_total_files_seen_counts_every_row_regardless_of_current_status():
    repo = FakeFileRepository()
    _identify(repo, "events_awaiting.tgz")
    _identify(repo, "events_collected.tgz")
    repo.mark_collected("events_collected.tgz", csv_size_bytes=1, when=datetime.now(timezone.utc))
    _identify(repo, "events_failed.tgz")
    repo.mark_collection_failed("events_failed.tgz", failure_message="bad archive")
    _identify(repo, "events_retention_deleted.tgz")
    repo.mark_collected("events_retention_deleted.tgz", csv_size_bytes=1, when=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_retention_deleted.tgz", when=datetime.now(timezone.utc))
    repo.mark_deleted_from_processed("events_retention_deleted.tgz", when=datetime.now(timezone.utc))

    stats = repo.get_pipeline_statistics()

    # A lifetime total: every one of the four files identified above counts,
    # including the failed one and the one that has since been
    # retention-deleted -- this is deliberately not filtered by
    # lifecycle_status the way the five stage buckets are.
    assert stats.total_files_seen == 4


def test_total_files_seen_is_zero_for_an_empty_pipeline():
    repo = FakeFileRepository()
    stats = repo.get_pipeline_statistics()
    assert stats.total_files_seen == 0


def test_total_events_stored_reflects_lifetime_parquet_row_count():
    repo = FakeFileRepository()
    repo.set_total_events_stored(1_234_567)

    stats = repo.get_pipeline_statistics()

    assert stats.total_events_stored == 1_234_567


def test_total_events_stored_is_zero_when_nothing_has_been_written_yet():
    repo = FakeFileRepository()
    stats = repo.get_pipeline_statistics()
    assert stats.total_events_stored == 0
