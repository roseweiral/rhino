import hashlib
from datetime import datetime

_DATE_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%f"


def _format_date_time(date_time: datetime) -> str:
    return date_time.strftime(_DATE_TIME_FORMAT) + "Z"


def compute_event_id(
    source_archive: str,
    source_filename: str,
    source_record_number: int,
    date_time: datetime,
    server_host_name: str,
    db_user_name: str,
    full_sql: str,
) -> str:
    """Deterministic SHA-256 event_id over stable source and event fields.

    Reprocessing the exact same source row (same archive, same CSV, same
    row number, same event data) always produces the same event_id -- no
    randomness (no UUID). date_time is formatted to a fixed-precision string
    so the hash doesn't depend on how the original CSV text happened to be
    formatted, only on the instant it represents.
    """
    parts = [
        source_archive,
        source_filename,
        str(source_record_number),
        _format_date_time(date_time),
        server_host_name,
        db_user_name,
        full_sql,
    ]
    payload = "|".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
