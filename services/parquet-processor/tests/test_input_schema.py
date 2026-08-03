from datetime import timezone

import pytest

from app.input_schema import CSV_HEADER, parse_date_time, validate_header, validate_row
from app.models import SourceValidationError


def test_validate_header_accepts_exact_expected_header():
    validate_header(list(CSV_HEADER))  # does not raise


def test_validate_header_rejects_wrong_order():
    reordered = list(CSV_HEADER)
    reordered[0], reordered[1] = reordered[1], reordered[0]
    with pytest.raises(SourceValidationError):
        validate_header(reordered)


def test_validate_header_rejects_missing_column():
    with pytest.raises(SourceValidationError):
        validate_header(CSV_HEADER[:-1])


def test_parse_date_time_handles_z_suffix_with_microseconds():
    parsed = parse_date_time("2026-08-03T13:42:18.123456Z")
    assert parsed.tzinfo is not None
    assert parsed.astimezone(timezone.utc).isoformat() == "2026-08-03T13:42:18.123456+00:00"


def test_parse_date_time_rejects_invalid_value():
    with pytest.raises(ValueError):
        parse_date_time("not-a-timestamp")


def _valid_row():
    return [
        "2026-08-03T13:42:18.123456Z",
        "10.0.0.1",
        "db-server-001",
        "10.0.0.1",
        "10.0.0.2",
        "app-server-001",
        "PostgreSQL",
        "psql",
        "customer_db",
        "customer-api",
        "app_customer",
        "svc_customer",
        "user1>svc_customer>app_customer",
        "SELECT",
        "public.customers",
        "SELECT * FROM public.customers",
    ]


def test_validate_row_accepts_valid_row():
    record = validate_row(_valid_row(), row_number=1)
    assert record["sql_verb"] == "SELECT"
    assert record["date_time"].tzinfo is not None


def test_validate_row_rejects_wrong_column_count():
    row = _valid_row()[:-1]
    with pytest.raises(SourceValidationError) as exc_info:
        validate_row(row, row_number=7)
    assert exc_info.value.row_number == 7


def test_validate_row_rejects_invalid_date_time():
    row = _valid_row()
    row[0] = "not-a-timestamp"
    with pytest.raises(SourceValidationError) as exc_info:
        validate_row(row, row_number=3)
    assert exc_info.value.row_number == 3
