import logging
import time

import psycopg2

logger = logging.getLogger("file-intake.database")


def connect_with_retry(config, should_continue=lambda: True, sleep_func=time.sleep, connect_func=None):
    """Connect to Postgres, retrying indefinitely until it becomes available.

    Same pattern as collector.database.connect_with_retry -- duplicated
    rather than shared, since each service owns its own code end to end.
    file-intake otherwise has no need for a database at all; this
    connection exists solely to support the service_control (start/stop)
    feature.
    """
    connect_func = connect_func or psycopg2.connect
    attempt = 0

    while should_continue():
        attempt += 1
        try:
            connection = connect_func(
                dbname=config.postgres_db,
                user=config.postgres_user,
                password=config.postgres_password,
                host=config.postgres_host,
                port=config.postgres_port,
            )
            connection.autocommit = True
            logger.info(
                "database_connection_established attempt=%s host=%s db=%s", attempt, config.postgres_host, config.postgres_db
            )
            return connection
        except psycopg2.OperationalError as exc:
            logger.warning(
                "database_connection_failed attempt=%s host=%s retry_in_seconds=%s error=%s",
                attempt,
                config.postgres_host,
                config.db_connect_retry_interval_seconds,
                exc,
            )
            sleep_func(config.db_connect_retry_interval_seconds)

    raise RuntimeError("shutdown requested before database connection was established")


class ControlRepository:
    """Minimal Postgres access for file-intake: health ping and
    service_control (start/stop) persistence. file-intake has no other
    reason to talk to the database."""

    def __init__(self, connection):
        self._connection = connection

    def ping(self) -> bool:
        try:
            with self._connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            return True
        except psycopg2.Error:
            return False

    def ensure_service_control_row(self, service_name: str, default_state: str = "running") -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO service_control (service_name, desired_state) VALUES (%s, %s) "
                "ON CONFLICT (service_name) DO NOTHING",
                (service_name, default_state),
            )

    def get_desired_state(self, service_name: str) -> str:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT desired_state FROM service_control WHERE service_name = %s", (service_name,)
            )
            row = cursor.fetchone()
            return row[0] if row else "running"

    def set_desired_state(self, service_name: str, desired_state: str) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE service_control SET desired_state = %s, updated_at = NOW() WHERE service_name = %s",
                (desired_state, service_name),
            )
