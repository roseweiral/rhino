import logging
import time

import psycopg2
import psycopg2.extras

from app.models import IngestedFile

logger = logging.getLogger("collector.database")


def connect_with_retry(config, should_continue=lambda: True, sleep_func=time.sleep, connect_func=None):
    """Connect to Postgres, retrying indefinitely until it becomes available.

    Tolerates the database container still starting up rather than crashing
    the collector on the first failed connection attempt.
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
            logger.info("database_connection_established attempt=%s host=%s db=%s", attempt, config.postgres_host, config.postgres_db)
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


class PostgresFileRepository:
    """Persistence for the ingested_files table.

    Business logic in collector.py talks to this class only through the
    methods below, so it can be swapped for an in-memory fake in tests
    without needing a live Postgres instance.
    """

    def __init__(self, connection):
        self._connection = connection

    def insert_identified_file(self, filename: str, size_bytes: int, identified_on) -> bool:
        """Returns True if a new row was inserted, False if filename already existed."""
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO ingested_files (filename, identified_on_file_intake, size_bytes, confirmed_not_growing)
                VALUES (%s, %s, %s, FALSE)
                ON CONFLICT (filename) DO NOTHING
                RETURNING id
                """,
                (filename, identified_on, size_bytes),
            )
            return cursor.fetchone() is not None

    def get_file_record(self, filename: str):
        with self._connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, date_time, filename, identified_on_file_intake, size_bytes,
                       confirmed_not_growing, uncompressed_at, deleted_from_processed_at,
                       deleted_from_archive_at, parquet_completed_at
                FROM ingested_files
                WHERE filename = %s
                """,
                (filename,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            return IngestedFile(**row)

    def update_size(self, filename: str, size_bytes: int) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET size_bytes = %s WHERE filename = %s",
                (size_bytes, filename),
            )

    def mark_stable(self, filename: str, size_bytes: int) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET size_bytes = %s, confirmed_not_growing = TRUE WHERE filename = %s",
                (size_bytes, filename),
            )

    def mark_uncompressed(self, filename: str, when) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET uncompressed_at = %s WHERE filename = %s",
                (when, filename),
            )

    def mark_deleted_from_processed(self, filename: str, when) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET deleted_from_processed_at = %s WHERE filename = %s",
                (when, filename),
            )

    def mark_deleted_from_archive(self, filename: str, when) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET deleted_from_archive_at = %s WHERE filename = %s",
                (when, filename),
            )

    # -- health / service control --------------------------------------------------------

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
