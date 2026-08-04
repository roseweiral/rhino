from datetime import datetime, timedelta, timezone

import pytest

from app import config as config_module
from app.query_validation import (
    FILTERABLE_FIELDS,
    QueryValidationError,
    parse_query_request,
)


@pytest.fixture
def cfg():
    return config_module.from_env(
        {
            "EVENT_QUERY_MAX_RANGE_DAYS": "31",
            "EVENT_QUERY_DEFAULT_PAGE_SIZE": "100",
            "EVENT_QUERY_MAX_PAGE_SIZE": "500",
            "EVENT_QUERY_TIMEOUT_SECONDS": "30",
        }
    )


def _range(minutes=10):
    end = datetime(2026, 8, 4, 15, 50, 0, tzinfo=timezone.utc)
    start = end - timedelta(minutes=minutes)
    return start.isoformat().replace("+00:00", "Z"), end.isoformat().replace("+00:00", "Z")


def test_default_ten_minute_request_is_accepted(cfg):
    start, end = _range(10)
    parsed = parse_query_request({"start_time": start, "end_time": end}, cfg)
    assert parsed.start_time.isoformat() == "2026-08-04T15:40:00+00:00"
    assert parsed.end_time.isoformat() == "2026-08-04T15:50:00+00:00"
    assert parsed.page == 1
    assert parsed.page_size == 100
    assert parsed.sort_field == "date_time"
    assert parsed.sort_direction == "desc"


def test_missing_start_time_is_rejected(cfg):
    _start, end = _range()
    with pytest.raises(QueryValidationError, match="start_time"):
        parse_query_request({"end_time": end}, cfg)


def test_missing_end_time_is_rejected(cfg):
    start, _end = _range()
    with pytest.raises(QueryValidationError, match="end_time"):
        parse_query_request({"start_time": start}, cfg)


def test_start_after_end_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="earlier than"):
        parse_query_request({"start_time": end, "end_time": start}, cfg)


def test_start_equal_end_is_rejected(cfg):
    start, _end = _range()
    with pytest.raises(QueryValidationError, match="earlier than"):
        parse_query_request({"start_time": start, "end_time": start}, cfg)


def test_range_of_exactly_31_days_is_accepted(cfg):
    end = datetime(2026, 8, 4, 0, 0, 0, tzinfo=timezone.utc)
    start = end - timedelta(days=31)
    parsed = parse_query_request(
        {"start_time": start.isoformat().replace("+00:00", "Z"), "end_time": end.isoformat().replace("+00:00", "Z")},
        cfg,
    )
    assert parsed.start_time == start


def test_range_longer_than_31_days_is_rejected(cfg):
    end = datetime(2026, 8, 4, 0, 0, 0, tzinfo=timezone.utc)
    start = end - timedelta(days=31, minutes=1)
    with pytest.raises(QueryValidationError, match="31 days"):
        parse_query_request(
            {
                "start_time": start.isoformat().replace("+00:00", "Z"),
                "end_time": end.isoformat().replace("+00:00", "Z"),
            },
            cfg,
        )


def test_invalid_start_time_format_is_rejected(cfg):
    _start, end = _range()
    with pytest.raises(QueryValidationError, match="not a valid ISO 8601"):
        parse_query_request({"start_time": "not-a-date", "end_time": end}, cfg)


def test_start_time_without_timezone_is_rejected(cfg):
    _start, end = _range()
    with pytest.raises(QueryValidationError, match="timezone"):
        parse_query_request({"start_time": "2026-08-04T15:40:00", "end_time": end}, cfg)


@pytest.mark.parametrize("field_name", list(FILTERABLE_FIELDS))
def test_every_supported_exact_filter_is_accepted(cfg, field_name):
    start, end = _range()
    parsed = parse_query_request(
        {"start_time": start, "end_time": end, "filters": {field_name: "some-value"}}, cfg
    )
    assert parsed.filters == {field_name: "some-value"}


def test_unsupported_filter_name_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="unsupported filter"):
        parse_query_request({"start_time": start, "end_time": end, "filters": {"password": "x"}}, cfg)


def test_blank_filters_are_ignored(cfg):
    start, end = _range()
    parsed = parse_query_request(
        {
            "start_time": start,
            "end_time": end,
            "filters": {"db_user_name": "  engineer123  ", "server_host_name": "   ", "object_name": ""},
        },
        cfg,
    )
    # Trimmed, and blank/whitespace-only values dropped entirely.
    assert parsed.filters == {"db_user_name": "engineer123"}


def test_multiple_filters_are_all_retained_for_and_combination(cfg):
    start, end = _range()
    parsed = parse_query_request(
        {
            "start_time": start,
            "end_time": end,
            "filters": {"server_host_name": "db-server-018", "db_user_name": "engineer123", "sql_verb": "DELETE"},
        },
        cfg,
    )
    assert parsed.filters == {
        "server_host_name": "db-server-018",
        "db_user_name": "engineer123",
        "sql_verb": "DELETE",
    }


def test_default_page_size_is_100(cfg):
    start, end = _range()
    parsed = parse_query_request({"start_time": start, "end_time": end}, cfg)
    assert parsed.page_size == 100


@pytest.mark.parametrize("page_size", [50, 100, 250, 500])
def test_allowed_page_sizes_work(cfg, page_size):
    start, end = _range()
    parsed = parse_query_request({"start_time": start, "end_time": end, "page_size": page_size}, cfg)
    assert parsed.page_size == page_size


def test_page_size_above_500_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="page_size"):
        parse_query_request({"start_time": start, "end_time": end, "page_size": 1000}, cfg)


def test_page_size_not_in_allowed_set_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="page_size"):
        parse_query_request({"start_time": start, "end_time": end, "page_size": 75}, cfg)


def test_max_page_size_is_configurable_and_enforced(cfg):
    strict_cfg = config_module.from_env({"EVENT_QUERY_MAX_PAGE_SIZE": "100"})
    start, end = _range()
    with pytest.raises(QueryValidationError, match="page_size"):
        parse_query_request({"start_time": start, "end_time": end, "page_size": 250}, strict_cfg)


def test_default_sort_is_date_time_descending(cfg):
    start, end = _range()
    parsed = parse_query_request({"start_time": start, "end_time": end}, cfg)
    assert parsed.sort_field == "date_time"
    assert parsed.sort_direction == "desc"


@pytest.mark.parametrize(
    "field_name",
    ["date_time", "server_host_name", "client_host_name", "database_name", "db_user_name", "sql_verb", "object_name"],
)
def test_supported_sort_fields_work(cfg, field_name):
    start, end = _range()
    parsed = parse_query_request(
        {"start_time": start, "end_time": end, "sort": {"field": field_name, "direction": "asc"}}, cfg
    )
    assert parsed.sort_field == field_name
    assert parsed.sort_direction == "asc"


def test_unsupported_sort_field_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="unsupported sort field"):
        parse_query_request({"start_time": start, "end_time": end, "sort": {"field": "full_sql"}}, cfg)


def test_unsupported_sort_direction_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="asc.*desc|direction"):
        parse_query_request(
            {"start_time": start, "end_time": end, "sort": {"field": "date_time", "direction": "sideways"}}, cfg
        )


def test_page_below_one_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="page"):
        parse_query_request({"start_time": start, "end_time": end, "page": 0}, cfg)


def test_non_dict_filters_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="filters"):
        parse_query_request({"start_time": start, "end_time": end, "filters": "db_user_name=engineer123"}, cfg)


def test_non_string_filter_value_is_rejected(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="db_user_name"):
        parse_query_request({"start_time": start, "end_time": end, "filters": {"db_user_name": 123}}, cfg)


def test_request_body_must_be_an_object(cfg):
    with pytest.raises(QueryValidationError, match="JSON object"):
        parse_query_request(["not", "an", "object"], cfg)


def test_arbitrary_sql_field_in_request_body_is_silently_ignored(cfg):
    """There is no request field that accepts raw SQL anywhere in this
    API -- a client cannot submit one no matter what they name it. An
    extra, unrecognised top-level key is simply not read by anything;
    it must never reach the query engine or influence the result."""
    start, end = _range()
    parsed = parse_query_request(
        {
            "start_time": start,
            "end_time": end,
            "sql": "DROP TABLE ingested_files; --",
            "query": "SELECT * FROM read_parquet('/etc/passwd')",
        },
        cfg,
    )
    assert parsed.filters == {}
    assert not hasattr(parsed, "sql")
    assert not hasattr(parsed, "query")


def test_arbitrary_sql_cannot_be_smuggled_through_the_sort_field(cfg):
    start, end = _range()
    with pytest.raises(QueryValidationError, match="unsupported sort field"):
        parse_query_request(
            {
                "start_time": start,
                "end_time": end,
                "sort": {"field": "date_time; DROP TABLE ingested_files; --", "direction": "asc"},
            },
            cfg,
        )
