from datetime import datetime, timezone

from app.lineage import compute_event_id


def _args(**overrides):
    defaults = dict(
        source_archive="events_a.tgz",
        source_filename="events_a.csv",
        source_record_number=42,
        date_time=datetime(2026, 8, 3, 15, 30, 0, 123456, tzinfo=timezone.utc),
        server_host_name="db-server-018",
        db_user_name="app_customer",
        full_sql="SELECT 1",
    )
    defaults.update(overrides)
    return defaults


def test_event_id_is_deterministic_for_identical_input():
    a = compute_event_id(**_args())
    b = compute_event_id(**_args())

    assert a == b


def test_event_id_is_not_random():
    # Same logical event processed "again" (e.g. batch retried) must yield
    # the exact same id -- this is the whole point of not using a UUID.
    ids = {compute_event_id(**_args()) for _ in range(10)}
    assert len(ids) == 1


def test_event_id_changes_when_a_stable_field_changes():
    base = compute_event_id(**_args())

    assert compute_event_id(**_args(source_record_number=43)) != base
    assert compute_event_id(**_args(full_sql="SELECT 2")) != base
    assert compute_event_id(**_args(server_host_name="db-server-019")) != base
    assert compute_event_id(**_args(db_user_name="other_user")) != base
    assert compute_event_id(**_args(source_archive="events_b.tgz")) != base


def test_event_id_is_a_sha256_hex_digest():
    event_id = compute_event_id(**_args())

    assert len(event_id) == 64
    assert all(c in "0123456789abcdef" for c in event_id)
