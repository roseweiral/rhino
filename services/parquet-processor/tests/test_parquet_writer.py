import os
from datetime import date, datetime, timezone

import pyarrow.parquet as pq
import pytest

from app.parquet_writer import BatchWriter, validate_parquet_file


def make_row(event_hour=15, event_date=date(2026, 8, 3), **overrides):
    row = {
        "event_id": "abc123",
        "date_time": datetime(2026, 8, 3, event_hour, 0, 0, tzinfo=timezone.utc),
        "server_ip": "10.0.0.1",
        "server_host_name": "db-server-001",
        "ip_address": "10.0.0.1",
        "client_ip": "10.0.0.2",
        "client_host_name": "app-server-001",
        "server_type": "PostgreSQL",
        "source_program": "psql",
        "database_name": "customer_db",
        "service_name": "customer-api",
        "db_user_name": "app_customer",
        "os_user": "svc_customer",
        "uid_chain": "user1>svc_customer>app_customer",
        "sql_verb": "SELECT",
        "object_name": "public.customers",
        "full_sql": "SELECT * FROM public.customers",
        "source_archive": "events_a.tgz",
        "source_filename": "events_a.csv",
        "source_record_number": 1,
        "collector_identified_at": datetime(2026, 8, 3, 14, 0, 0, tzinfo=timezone.utc),
        "batch_id": "20260803T160000-a82f19c4",
        "processed_at": datetime(2026, 8, 3, 16, 0, 0, tzinfo=timezone.utc),
        "event_date": event_date,
        "event_hour": event_hour,
        "is_read": True,
        "is_write": False,
        "is_ddl": False,
        "is_privilege_change": False,
        "sql_fingerprint": "deadbeef",
        "schema_version": 1,
    }
    row.update(overrides)
    return row


def test_small_batch_produces_one_file_on_finalize(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-1", target_size_bytes=128 * 1024 * 1024, compression="snappy")
    for i in range(5):
        writer.add_row(make_row(source_record_number=i))

    outputs = writer.finalize()

    assert len(outputs) == 1
    assert outputs[0].row_count == 5
    assert outputs[0].partial_path.endswith(".partial")
    assert os.path.exists(outputs[0].partial_path)


def test_different_hours_never_mixed_in_one_file(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-2", target_size_bytes=128 * 1024 * 1024, compression="snappy")
    for h in (15, 16, 17):
        writer.add_row(make_row(event_hour=h))

    outputs = writer.finalize()

    assert len(outputs) == 3
    assert {o.partition_key[3] for o in outputs} == {15, 16, 17}
    for output in outputs:
        table = pq.read_table(output.partial_path)
        assert set(table.column("event_hour").to_pylist()) == {output.partition_key[3]}


def test_one_batch_can_write_multiple_hour_partitions(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-3", target_size_bytes=128 * 1024 * 1024, compression="snappy")
    writer.add_row(make_row(event_hour=15))
    writer.add_row(make_row(event_hour=15))
    writer.add_row(make_row(event_hour=16))

    outputs = writer.finalize()
    partitions = {o.partition_key for o in outputs}

    assert (2026, 8, 3, 15) in partitions
    assert (2026, 8, 3, 16) in partitions


def test_flush_triggers_once_target_size_reached(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-4", target_size_bytes=1, compression="snappy")  # tiny target
    for i in range(3):
        writer.add_row(make_row(source_record_number=i))
        writer.maybe_flush()

    # With a 1-byte target, every maybe_flush() call after the first row should trigger a flush.
    assert len(writer.outputs) >= 1
    # No rows should still be buffered by the time we're done, once finalized.
    remaining = writer.finalize()
    total_rows = sum(o.row_count for o in writer.outputs)
    assert total_rows == 3


def test_partial_files_are_named_with_partial_suffix(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-5", target_size_bytes=128 * 1024 * 1024, compression="snappy")
    writer.add_row(make_row())
    outputs = writer.finalize()

    assert outputs[0].filename.endswith(".parquet")
    assert not outputs[0].filename.endswith(".partial")
    assert outputs[0].partial_path.endswith(".parquet.partial")


def test_validate_parquet_file_passes_for_correct_row_count(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-6", target_size_bytes=128 * 1024 * 1024, compression="snappy")
    for i in range(7):
        writer.add_row(make_row(source_record_number=i))
    outputs = writer.finalize()

    validate_parquet_file(outputs[0].partial_path, expected_row_count=7)  # does not raise


def test_validate_parquet_file_raises_on_row_count_mismatch(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-7", target_size_bytes=128 * 1024 * 1024, compression="snappy")
    for i in range(4):
        writer.add_row(make_row(source_record_number=i))
    outputs = writer.finalize()

    with pytest.raises(ValueError):
        validate_parquet_file(outputs[0].partial_path, expected_row_count=999)


def test_no_output_when_writer_never_receives_rows(tmp_path):
    writer = BatchWriter(str(tmp_path), "batch-8", target_size_bytes=128 * 1024 * 1024, compression="snappy")
    outputs = writer.finalize()
    assert outputs == []
