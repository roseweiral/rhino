import glob
import logging
import math
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import duckdb

logger = logging.getLogger("data-store.query_engine")

# Original CSV fields, in the order the task spec lists them.
CSV_FIELDS = (
    "date_time",
    "server_ip",
    "server_host_name",
    "ip_address",
    "client_ip",
    "client_host_name",
    "server_type",
    "source_program",
    "database_name",
    "service_name",
    "db_user_name",
    "os_user",
    "uid_chain",
    "sql_verb",
    "object_name",
    "full_sql",
)

# Lineage/technical fields the API may also return -- the CSV fields above
# must always be present regardless.
TECHNICAL_FIELDS = (
    "event_id",
    "source_archive",
    "source_filename",
    "source_record_number",
    "batch_id",
    "sql_fingerprint",
)

SELECT_COLUMNS = CSV_FIELDS + TECHNICAL_FIELDS
_SELECT_COLUMNS_SQL = ", ".join(SELECT_COLUMNS)


class QueryTimeoutError(Exception):
    """Raised when a query does not complete within the configured timeout."""


class QueryEngineError(Exception):
    """Wraps an unexpected DuckDB failure with a message that is safe to
    return to a client -- never the underlying SQL or DuckDB's own message,
    which may echo back query text."""


@dataclass(frozen=True)
class QueryResult:
    generated_at: datetime
    query_duration_ms: int
    page: int
    page_size: int
    total_matching_rows: int
    total_pages: int
    sort_field: str
    sort_direction: str
    rows: list

    def to_dict(self):
        return {
            "generated_at": _isoformat(self.generated_at),
            "query_duration_ms": self.query_duration_ms,
            "page": self.page,
            "page_size": self.page_size,
            "total_matching_rows": self.total_matching_rows,
            "total_pages": self.total_pages,
            "sort": {"field": self.sort_field, "direction": self.sort_direction},
            "rows": self.rows,
        }


def _isoformat(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _serialize_value(value):
    if isinstance(value, datetime):
        return _isoformat(value)
    if isinstance(value, Decimal):
        # Not expected in this schema (see CSV_FIELDS/TECHNICAL_FIELDS
        # types), but DuckDB can produce Decimal from some aggregates/casts
        # -- guard the same way the pipeline-statistics endpoint had to
        # guard against Postgres's own numeric/Decimal surprise.
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    return value


def _serialize_row(column_names, row) -> dict:
    return {name: _serialize_value(value) for name, value in zip(column_names, row)}


def _hour_buckets(start: datetime, end: datetime):
    """Every UTC hour whose partition directory could contain a row in
    [start, end). Computed from `end` minus one microsecond so that a range
    ending exactly on an hour boundary does not pull in the following,
    entirely irrelevant, hour partition."""
    current = start.replace(minute=0, second=0, microsecond=0)
    last_moment = end - timedelta(microseconds=1)
    last_bucket = last_moment.replace(minute=0, second=0, microsecond=0)
    if last_bucket < current:
        last_bucket = current

    buckets = []
    cursor = current
    while cursor <= last_bucket:
        buckets.append(cursor)
        cursor += timedelta(hours=1)
    return buckets


def resolve_partition_files(parquet_root: str, start: datetime, end: datetime) -> list:
    """Expands the requested UTC range into concrete Parquet file paths,
    restricted to only the hourly Hive partitions that can possibly contain
    a matching row. A ten-minute query normally resolves to one, or at
    most two, partition directories -- this is the partition pruning the
    task requires, done explicitly in Python rather than left to DuckDB's
    optimizer, so it is simple to test and behaves identically whether or
    not a partition directory exists yet."""
    files = []
    for bucket in _hour_buckets(start, end):
        pattern = os.path.join(
            parquet_root,
            f"year={bucket.year:04d}",
            f"month={bucket.month:02d}",
            f"day={bucket.day:02d}",
            f"hour={bucket.hour:02d}",
            "*.parquet",
        )
        files.extend(sorted(glob.glob(pattern)))
    return files


def _build_where(filters: dict, start: datetime, end: datetime):
    # `date_time` predicates enforce the exact range regardless of which
    # partitions were resolved; filter column names come only from the
    # FILTERABLE_FIELDS allow-list already enforced in query_validation.py
    # before this function is ever called, so interpolating the *name*
    # here never touches unchecked client input -- only the *value* is
    # user-controlled, and every value is passed as a bound parameter.
    conditions = ["date_time >= ?", "date_time < ?"]
    params = [start, end]
    for name, value in filters.items():
        conditions.append(f"{name} = ?")
        params.append(value)
    return " AND ".join(conditions), params


def _execute_with_timeout(connection, sql: str, params: list, timeout_seconds: float):
    if timeout_seconds <= 0:
        raise QueryTimeoutError("query timed out")

    result_box = {}

    def _run():
        try:
            cursor = connection.execute(sql, params)
            result_box["rows"] = cursor.fetchall()
            result_box["columns"] = [d[0] for d in cursor.description]
        except Exception as exc:  # noqa: BLE001 - re-raised on the caller's thread below
            result_box["error"] = exc

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    thread.join(timeout_seconds)

    if thread.is_alive():
        # interrupt() cancels whatever is running on this connection; safe
        # here because every connection is single-use, one per request
        # (see run_event_query), so this can never cancel someone else's
        # query.
        connection.interrupt()
        thread.join(5)
        raise QueryTimeoutError("query timed out")

    if "error" in result_box:
        raise result_box["error"]

    return result_box["rows"], result_box["columns"]


def run_event_query(config, parsed) -> QueryResult:
    start_perf = time.perf_counter()
    deadline = start_perf + config.event_query_timeout_seconds

    files = resolve_partition_files(config.parquet_query_path, parsed.start_time, parsed.end_time)

    if not files:
        return QueryResult(
            generated_at=datetime.now(timezone.utc),
            query_duration_ms=int((time.perf_counter() - start_perf) * 1000),
            page=parsed.page,
            page_size=parsed.page_size,
            total_matching_rows=0,
            total_pages=0,
            sort_field=parsed.sort_field,
            sort_direction=parsed.sort_direction,
            rows=[],
        )

    where_sql, base_params = _build_where(parsed.filters, parsed.start_time, parsed.end_time)

    # One connection per request, over an in-memory catalog with no
    # attached database file -- there is nothing for this connection to
    # persist or write to. Every statement issued against it is one of the
    # two fixed, hardcoded SELECT templates below; no code path in this
    # module ever builds or executes CREATE/INSERT/COPY/ATTACH. Combined
    # with the read-only OS mount of the Parquet volume (see
    # docker-compose.yml), this is the practical equivalent of a read-only
    # connection for a query engine that never opens a persistent DuckDB
    # database file.
    connection = duckdb.connect(database=":memory:")
    try:
        remaining = deadline - time.perf_counter()
        count_rows, _count_columns = _execute_with_timeout(
            connection,
            f"SELECT COUNT(*) FROM read_parquet(?, hive_partitioning=true) WHERE {where_sql}",
            [files, *base_params],
            remaining,
        )
        total_matching_rows = int(count_rows[0][0])

        rows = []
        if total_matching_rows > 0:
            order_sql = f"{parsed.sort_field} {parsed.sort_direction.upper()}"
            offset = (parsed.page - 1) * parsed.page_size
            remaining = deadline - time.perf_counter()
            page_rows, columns = _execute_with_timeout(
                connection,
                f"SELECT {_SELECT_COLUMNS_SQL} FROM read_parquet(?, hive_partitioning=true) "
                f"WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                [files, *base_params, parsed.page_size, offset],
                remaining,
            )
            rows = [_serialize_row(columns, row) for row in page_rows]
    except QueryTimeoutError:
        raise
    except Exception as exc:
        logger.exception("event_query_duckdb_error")
        raise QueryEngineError("event query failed") from exc
    finally:
        connection.close()

    total_pages = math.ceil(total_matching_rows / parsed.page_size) if total_matching_rows else 0

    return QueryResult(
        generated_at=datetime.now(timezone.utc),
        query_duration_ms=int((time.perf_counter() - start_perf) * 1000),
        page=parsed.page,
        page_size=parsed.page_size,
        total_matching_rows=total_matching_rows,
        total_pages=total_pages,
        sort_field=parsed.sort_field,
        sort_direction=parsed.sort_direction,
        rows=rows,
    )
