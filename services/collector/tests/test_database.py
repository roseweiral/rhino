import psycopg2
import pytest

from app import config as config_module
from app import database


def make_config(**overrides):
    defaults = dict(
        log_level="INFO",
        source_archive_directory="/data/archive",
        collector_data_root="/collector-data",
        incoming_directory="/collector-data/incoming",
        processing_directory="/collector-data/processing",
        processed_directory="/collector-data/processed",
        poll_interval_seconds=5,
        stability_wait_seconds=60,
        retention_hours=4,
        postgres_db="db",
        postgres_user="user",
        postgres_password="pw",
        postgres_host="host",
        postgres_port=5432,
        db_connect_retry_interval_seconds=1,
        control_port=8082,
    )
    defaults.update(overrides)
    return config_module.Config(**defaults)


class FakeConnection:
    pass


def test_connect_with_retry_retries_until_database_is_ready():
    cfg = make_config()
    attempts = {"count": 0}
    sleeps = []

    def flaky_connect(**kwargs):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise psycopg2.OperationalError("database is starting up")
        return FakeConnection()

    connection = database.connect_with_retry(
        cfg,
        sleep_func=sleeps.append,
        connect_func=flaky_connect,
    )

    assert isinstance(connection, FakeConnection)
    assert attempts["count"] == 3
    assert sleeps == [cfg.db_connect_retry_interval_seconds, cfg.db_connect_retry_interval_seconds]


def test_connect_with_retry_stops_when_shutdown_requested():
    cfg = make_config()
    state = {"should_continue": True, "attempts": 0}

    def always_fails(**kwargs):
        state["attempts"] += 1
        raise psycopg2.OperationalError("still starting")

    def fake_sleep(_seconds):
        # Simulate shutdown being requested while we were waiting to retry.
        state["should_continue"] = False

    with pytest.raises(RuntimeError):
        database.connect_with_retry(
            cfg,
            should_continue=lambda: state["should_continue"],
            sleep_func=fake_sleep,
            connect_func=always_fails,
        )

    assert state["attempts"] == 1
