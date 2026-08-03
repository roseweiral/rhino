from datetime import datetime, timezone

from app.models import SourceValidationError

CSV_HEADER = [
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
]


def validate_header(header_row) -> None:
    if header_row != CSV_HEADER:
        raise SourceValidationError(
            f"unexpected CSV header: expected {CSV_HEADER}, got {header_row}", row_number=None
        )


def parse_date_time(value: str) -> datetime:
    """Parses the file-intake ISO 8601 UTC format (...Z with microseconds)
    and any other ISO 8601 timestamp, always returning an aware UTC datetime."""
    text = value.strip()
    if text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def validate_row(row, row_number: int) -> dict:
    """Validates one data row (1-based row_number, counting only data rows)
    and returns a dict keyed by CSV_HEADER with date_time parsed to an aware
    UTC datetime. Raises SourceValidationError on any problem."""
    if len(row) != len(CSV_HEADER):
        raise SourceValidationError(
            f"expected {len(CSV_HEADER)} columns, got {len(row)}", row_number=row_number
        )

    record = dict(zip(CSV_HEADER, row))

    try:
        record["date_time"] = parse_date_time(record["date_time"])
    except (ValueError, TypeError) as exc:
        raise SourceValidationError(f"invalid date_time: {record['date_time']!r}", row_number=row_number) from exc

    return record
