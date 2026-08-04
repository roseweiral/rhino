import json
import os
import time
from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app import config as config_module
from app.query_engine import (
    CSV_FIELDS,
    QueryEngineError,
    QueryTimeoutError,
    SELECT_COLUMNS,
    _execute_with_timeout,
    resolve_partition_files,
    run_event_query,
)
from app.query_validation import ParsedQuery

# This suite writes real Parquet files with PyArrow into real Hive-style
# partition directories and runs the real DuckDB-backed query engine
# against them. Fake/mocked repositories (used everywhere else in this
# project) would never exercise DuckDB's own type conversions or its
# Hive-partition file discovery -- exactly the kind of gap that let a
# Decimal-vs-int mismatch slip past mocked tests in the pipeline
# statistics feature. Real files are the only way to catch that class of
# bug here too.


def _row(**overrides):
    base = {
        "date_time": datetime(2026, 8, 4, 15, 45, 0, tzinfo=timezone.utc),
        "server_ip": "10.0.0.1",
        "server_host_name": "db-server-018",
        "ip_address": "10.0.0.2",
        "client_ip": "10.0.0.3",
        "client_host_name": "app-01",
        "server_type": "postgres",
        "source_program": "psql",
        "database_name": "orders",
        "service_name": "orders-svc",
        "db_user_name": "engineer123",
        "os_user": "root",
        "uid_chain": "root->engineer123",
        "sql_verb": "SELECT",
        "object_name": "orders.customers",
        "full_sql": "SELECT * FROM customers",
        "event_id": "evt-1",
        "source_archive": "events_20260804.tgz",
        "source_filename": "events_20260804.csv",
        "source_record_number": 1,
        "batch_id": "batch-1",
        "sql_fingerprint": "fp-1",
    }
    base.update(overrides)
    return base


def _write_partition(root, bucket, rows, filename="part0.parquet"):
    partition_dir = os.path.join(
        root,
        f"year={bucket.year:04d}",
        f"month={bucket.month:02d}",
        f"day={bucket.day:02d}",
        f"hour={bucket.hour:02d}",
    )
    os.makedirs(partition_dir, exist_ok=True)

    arrays = {}
    for name in SELECT_COLUMNS:
        values = [row[name] for row in rows]
        if name == "date_time":
            arrays[name] = pa.array(values, type=pa.timestamp("us", tz="UTC"))
        elif name == "source_record_number":
            arrays[name] = pa.array(values, type=pa.int64())
        else:
            arrays[name] = pa.array(values, type=pa.string())
    table = pa.table(arrays)
    path = os.path.join(partition_dir, filename)
    pq.write_table(table, path)
    return path


def _query(root, start, end, filters=None, page=1, page_size=100, sort_field="date_time", sort_direction="desc"):
    cfg = config_module.Config(
        log_level="INFO",
        data_store_root="/data-store",
        control_port=8084,
        parquet_query_path=root,
        event_query_max_range_days=31,
        event_query_default_page_size=100,
        event_query_max_page_size=500,
        event_query_timeout_seconds=30,
    )
    parsed = ParsedQuery(
        start_time=start,
        end_time=end,
        filters=filters or {},
        page=page,
        page_size=page_size,
        sort_field=sort_field,
        sort_direction=sort_direction,
    )
    return run_event_query(cfg, parsed)


def test_start_time_is_inclusive(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    start = datetime(2026, 8, 4, 15, 40, 0, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=start)])

    result = _query(str(tmp_path), start, start + timedelta(minutes=10))
    assert result.total_matching_rows == 1


def test_end_time_is_exclusive(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    end = datetime(2026, 8, 4, 15, 50, 0, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=end)])

    result = _query(str(tmp_path), end - timedelta(minutes=10), end)
    assert result.total_matching_rows == 0


def test_no_matching_rows_returns_http_200_shape_cleanly(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(db_user_name="someone-else")])

    result = _query(
        str(tmp_path),
        bucket,
        bucket + timedelta(hours=1),
        filters={"db_user_name": "engineer123"},
    )
    assert result.total_matching_rows == 0
    assert result.total_pages == 0
    assert result.rows == []


def test_empty_data_store_returns_empty_result_cleanly(tmp_path):
    empty_root = str(tmp_path / "nothing-here")  # never created
    start = datetime(2026, 8, 4, 15, 40, 0, tzinfo=timezone.utc)

    result = _query(empty_root, start, start + timedelta(minutes=10))
    assert result.total_matching_rows == 0
    assert result.total_pages == 0
    assert result.rows == []


def test_multiple_files_and_partitions_are_queried_correctly(tmp_path):
    hour15 = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    hour16 = datetime(2026, 8, 4, 16, tzinfo=timezone.utc)
    _write_partition(
        str(tmp_path), hour15, [_row(date_time=hour15 + timedelta(minutes=10), event_id="a")], "part0.parquet"
    )
    _write_partition(
        str(tmp_path), hour15, [_row(date_time=hour15 + timedelta(minutes=20), event_id="b")], "part1.parquet"
    )
    _write_partition(
        str(tmp_path), hour16, [_row(date_time=hour16 + timedelta(minutes=5), event_id="c")], "part0.parquet"
    )

    result = _query(str(tmp_path), hour15, hour16 + timedelta(hours=1))
    assert result.total_matching_rows == 3
    assert {row["event_id"] for row in result.rows} == {"a", "b", "c"}


def test_hive_partition_pruning_resolves_only_requested_hour_buckets(tmp_path):
    in_range_bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    out_of_range_bucket = datetime(2026, 1, 1, 3, tzinfo=timezone.utc)

    in_range_path = _write_partition(
        str(tmp_path), in_range_bucket, [_row(date_time=in_range_bucket + timedelta(minutes=5))]
    )
    _write_partition(str(tmp_path), out_of_range_bucket, [_row(date_time=out_of_range_bucket)])

    files = resolve_partition_files(
        str(tmp_path), in_range_bucket, in_range_bucket + timedelta(hours=1)
    )
    assert files == [in_range_path]


def test_partition_pruning_never_touches_files_outside_the_range(tmp_path):
    """A stronger proof than filtering alone: place a file that would make
    DuckDB error if it were ever opened, in a partition entirely outside
    the requested range. If pruning genuinely restricts which files are
    passed to read_parquet(), the query below succeeds; if pruning were
    broken and the whole tree got scanned, this would raise a DuckDB
    error instead."""
    in_range_bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    out_of_range_bucket = datetime(2020, 1, 1, 0, tzinfo=timezone.utc)

    _write_partition(str(tmp_path), in_range_bucket, [_row(date_time=in_range_bucket + timedelta(minutes=5))])

    corrupt_dir = os.path.join(
        str(tmp_path),
        f"year={out_of_range_bucket.year:04d}",
        f"month={out_of_range_bucket.month:02d}",
        f"day={out_of_range_bucket.day:02d}",
        f"hour={out_of_range_bucket.hour:02d}",
    )
    os.makedirs(corrupt_dir, exist_ok=True)
    with open(os.path.join(corrupt_dir, "corrupt.parquet"), "wb") as fh:
        fh.write(b"this is not a parquet file")

    result = _query(str(tmp_path), in_range_bucket, in_range_bucket + timedelta(hours=1))
    assert result.total_matching_rows == 1


def test_all_original_csv_columns_are_returned(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=bucket + timedelta(minutes=5))])

    result = _query(str(tmp_path), bucket, bucket + timedelta(hours=1))
    assert len(result.rows) == 1
    for field_name in CSV_FIELDS:
        assert field_name in result.rows[0]


def test_timestamps_are_json_serialisable_utc_values(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=bucket + timedelta(minutes=5))])

    result = _query(str(tmp_path), bucket, bucket + timedelta(hours=1))
    payload = result.to_dict()
    encoded = json.dumps(payload)  # must not raise
    decoded = json.loads(encoded)
    assert decoded["rows"][0]["date_time"] == "2026-08-04T15:05:00Z"
    assert decoded["generated_at"].endswith("Z")


def test_and_combination_across_multiple_filters(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    rows = [
        _row(date_time=bucket + timedelta(minutes=1), event_id="match", server_host_name="db-server-018",
             db_user_name="engineer123", sql_verb="DELETE"),
        _row(date_time=bucket + timedelta(minutes=2), event_id="wrong-verb", server_host_name="db-server-018",
             db_user_name="engineer123", sql_verb="SELECT"),
        _row(date_time=bucket + timedelta(minutes=3), event_id="wrong-user", server_host_name="db-server-018",
             db_user_name="someone-else", sql_verb="DELETE"),
        _row(date_time=bucket + timedelta(minutes=4), event_id="wrong-host", server_host_name="other-host",
             db_user_name="engineer123", sql_verb="DELETE"),
    ]
    _write_partition(str(tmp_path), bucket, rows)

    result = _query(
        str(tmp_path),
        bucket,
        bucket + timedelta(hours=1),
        filters={"server_host_name": "db-server-018", "db_user_name": "engineer123", "sql_verb": "DELETE"},
    )
    assert result.total_matching_rows == 1
    assert result.rows[0]["event_id"] == "match"


def test_filter_values_are_parameterised_not_concatenated(tmp_path):
    """A value containing SQL-meaningful characters must be treated as an
    ordinary literal exact-match string -- never as part of the query
    text. If values were ever concatenated instead of bound as
    parameters, this would either raise a DuckDB syntax error or (worse)
    silently change what the query does; a parameterised query just finds
    zero matches, exactly like any other non-matching literal value."""
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=bucket + timedelta(minutes=5))])

    malicious_value = "db-server-018' OR '1'='1"
    result = _query(
        str(tmp_path),
        bucket,
        bucket + timedelta(hours=1),
        filters={"server_host_name": malicious_value},
    )
    assert result.total_matching_rows == 0

    # And the same value, when it genuinely IS the stored value, still
    # matches exactly -- proving it's treated as literal data both ways.
    _write_partition(str(tmp_path), bucket, [_row(server_host_name=malicious_value)])
    result = _query(
        str(tmp_path),
        bucket,
        bucket + timedelta(hours=1),
        filters={"server_host_name": malicious_value},
    )
    assert result.total_matching_rows == 1


def test_sorting_by_allowed_column_is_applied_by_the_backend(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    rows = [
        _row(date_time=bucket + timedelta(minutes=1), object_name="zebra"),
        _row(date_time=bucket + timedelta(minutes=2), object_name="apple"),
        _row(date_time=bucket + timedelta(minutes=3), object_name="mango"),
    ]
    _write_partition(str(tmp_path), bucket, rows)

    result = _query(
        str(tmp_path), bucket, bucket + timedelta(hours=1), sort_field="object_name", sort_direction="asc"
    )
    assert [row["object_name"] for row in result.rows] == ["apple", "mango", "zebra"]


def test_result_counts_are_correct_across_pages(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    rows = [
        _row(date_time=bucket + timedelta(minutes=i), event_id=f"evt-{i}", source_record_number=i)
        for i in range(12)
    ]
    _write_partition(str(tmp_path), bucket, rows)

    seen_ids = []
    for page in (1, 2, 3):
        result = _query(
            str(tmp_path), bucket, bucket + timedelta(hours=1), page=page, page_size=5, sort_direction="asc"
        )
        assert result.total_matching_rows == 12
        assert result.total_pages == 3
        assert result.page == page
        seen_ids.extend(row["event_id"] for row in result.rows)

    assert len(seen_ids) == 12
    assert len(set(seen_ids)) == 12  # no duplicates or gaps across pages


def test_query_timeout_with_exhausted_budget_returns_controlled_error(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=bucket + timedelta(minutes=5))])

    cfg = config_module.Config(
        log_level="INFO",
        data_store_root="/data-store",
        control_port=8084,
        parquet_query_path=str(tmp_path),
        event_query_max_range_days=31,
        event_query_default_page_size=100,
        event_query_max_page_size=500,
        event_query_timeout_seconds=0,  # budget already exhausted before the first statement runs
    )
    parsed = ParsedQuery(start_time=bucket, end_time=bucket + timedelta(hours=1))

    with pytest.raises(QueryTimeoutError):
        run_event_query(cfg, parsed)


def test_execute_with_timeout_interrupts_a_genuinely_slow_real_query():
    import duckdb

    connection = duckdb.connect(":memory:")
    started = time.monotonic()
    with pytest.raises(QueryTimeoutError):
        _execute_with_timeout(
            connection,
            "SELECT count(*) FROM range(2000000000) a, range(30) b",
            [],
            0.3,
        )
    elapsed = time.monotonic() - started
    # Proves the query was actually cancelled rather than left to finish
    # naturally (which takes several seconds at this scale).
    assert elapsed < 5


def test_duckdb_errors_do_not_expose_internal_sql(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    partition_dir = os.path.join(
        str(tmp_path), f"year={bucket.year:04d}", f"month={bucket.month:02d}", f"day={bucket.day:02d}",
        f"hour={bucket.hour:02d}",
    )
    os.makedirs(partition_dir, exist_ok=True)
    with open(os.path.join(partition_dir, "corrupt.parquet"), "wb") as fh:
        fh.write(b"not a real parquet file")

    with pytest.raises(QueryEngineError) as exc_info:
        _query(str(tmp_path), bucket, bucket + timedelta(hours=1))

    message = str(exc_info.value)
    assert "SELECT" not in message
    assert "read_parquet" not in message


def test_query_engine_sql_templates_are_select_only():
    """Structural proxy for 'the Parquet volume is accessed read-only':
    the only two SQL statements this module ever builds are fixed SELECT
    templates -- there is no code path that can emit a write/DDL
    statement, independent of how the underlying volume is mounted (which
    is verified for real in full-stack end-to-end verification)."""
    import inspect

    source = inspect.getsource(__import__("app.query_engine", fromlist=["query_engine"]))
    forbidden = ("INSERT ", "UPDATE ", "DELETE FROM", "DROP ", "ATTACH ", "COPY (", " CREATE ")
    sql_lines = [line for line in source.splitlines() if "SELECT" in line or "read_parquet" in line]
    assert sql_lines, "expected to find the query templates"
    for line in sql_lines:
        for keyword in forbidden:
            assert keyword not in line
