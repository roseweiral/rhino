from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

# Exact-match filter fields -> user-friendly label (label is used by the
# frontend; kept here too so the allow-list and its labels can never drift
# apart). Order matches the task spec's field table.
FILTERABLE_FIELDS = {
    "server_host_name": "Server host name",
    "server_ip": "Server IP",
    "ip_address": "IP address",
    "client_host_name": "Client host name",
    "client_ip": "Client IP",
    "server_type": "Server type",
    "source_program": "Source program",
    "database_name": "Database name",
    "service_name": "Service name",
    "db_user_name": "Database user",
    "os_user": "OS user",
    "uid_chain": "UID chain",
    "sql_verb": "SQL verb",
    "object_name": "Object name",
    "full_sql": "Full SQL",
}

# Columns the results may be sorted by. Only these names are ever allowed
# into an ORDER BY clause -- never a raw client-supplied string.
SORTABLE_FIELDS = (
    "date_time",
    "server_host_name",
    "client_host_name",
    "database_name",
    "db_user_name",
    "sql_verb",
    "object_name",
)

SORT_DIRECTIONS = ("asc", "desc")

ALLOWED_PAGE_SIZES = (50, 100, 250, 500)

DEFAULT_SORT_FIELD = "date_time"
DEFAULT_SORT_DIRECTION = "desc"


class QueryValidationError(Exception):
    """Raised for any request that fails validation. `message` is safe to
    return to the client verbatim -- it never includes raw SQL or internal
    detail, only a description of which input was wrong."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class ParsedQuery:
    start_time: datetime
    end_time: datetime
    filters: dict = field(default_factory=dict)
    page: int = 1
    page_size: int = 100
    sort_field: str = DEFAULT_SORT_FIELD
    sort_direction: str = DEFAULT_SORT_DIRECTION


def _parse_utc_timestamp(value, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise QueryValidationError(f"{field_name} is required")

    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise QueryValidationError(f"{field_name} is not a valid ISO 8601 timestamp") from exc

    if parsed.tzinfo is None:
        raise QueryValidationError(f"{field_name} must include a UTC timezone (e.g. a trailing 'Z')")

    return parsed.astimezone(timezone.utc)


def _parse_filters(raw_filters) -> dict:
    if raw_filters is None:
        return {}
    if not isinstance(raw_filters, dict):
        raise QueryValidationError("filters must be an object")

    parsed = {}
    for name, value in raw_filters.items():
        if name not in FILTERABLE_FIELDS:
            raise QueryValidationError(f"unsupported filter field: {name}")
        if value is None:
            continue
        if not isinstance(value, str):
            raise QueryValidationError(f"filter {name} must be a string")
        trimmed = value.strip()
        if trimmed == "":
            # Blank filters are ignored, not rejected.
            continue
        parsed[name] = trimmed
    return parsed


def _parse_page(raw_page) -> int:
    if raw_page is None:
        return 1
    if isinstance(raw_page, bool) or not isinstance(raw_page, int):
        raise QueryValidationError("page must be a positive integer")
    if raw_page < 1:
        raise QueryValidationError("page must be a positive integer")
    return raw_page


def _parse_page_size(raw_page_size, config) -> int:
    if raw_page_size is None:
        return config.event_query_default_page_size

    if isinstance(raw_page_size, bool) or not isinstance(raw_page_size, int):
        raise QueryValidationError("page_size must be one of the allowed values")

    allowed = tuple(size for size in ALLOWED_PAGE_SIZES if size <= config.event_query_max_page_size)
    if raw_page_size not in allowed:
        raise QueryValidationError(f"page_size must be one of {allowed}")
    return raw_page_size


def _parse_sort(raw_sort) -> tuple:
    if raw_sort is None:
        return DEFAULT_SORT_FIELD, DEFAULT_SORT_DIRECTION
    if not isinstance(raw_sort, dict):
        raise QueryValidationError("sort must be an object")

    sort_field = raw_sort.get("field", DEFAULT_SORT_FIELD)
    sort_direction = raw_sort.get("direction", DEFAULT_SORT_DIRECTION)

    if sort_field not in SORTABLE_FIELDS:
        raise QueryValidationError(f"unsupported sort field: {sort_field}")

    if not isinstance(sort_direction, str) or sort_direction.lower() not in SORT_DIRECTIONS:
        raise QueryValidationError("sort direction must be 'asc' or 'desc'")

    return sort_field, sort_direction.lower()


def parse_query_request(body, config) -> ParsedQuery:
    if not isinstance(body, dict):
        raise QueryValidationError("request body must be a JSON object")

    start_time = _parse_utc_timestamp(body.get("start_time"), "start_time")
    end_time = _parse_utc_timestamp(body.get("end_time"), "end_time")

    if start_time >= end_time:
        raise QueryValidationError("start_time must be earlier than end_time")

    max_range = timedelta(days=config.event_query_max_range_days)
    if end_time - start_time > max_range:
        raise QueryValidationError(
            f"query range must not exceed {config.event_query_max_range_days} days"
        )

    filters = _parse_filters(body.get("filters"))
    page = _parse_page(body.get("page"))
    page_size = _parse_page_size(body.get("page_size"), config)
    sort_field, sort_direction = _parse_sort(body.get("sort"))

    return ParsedQuery(
        start_time=start_time,
        end_time=end_time,
        filters=filters,
        page=page,
        page_size=page_size,
        sort_field=sort_field,
        sort_direction=sort_direction,
    )
