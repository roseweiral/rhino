import logging
import time

import psycopg2
import psycopg2.extras

from app.models import ParquetBatch, ParquetBatchOutput, ParquetBatchSource

logger = logging.getLogger("parquet-processor.database")


def connect_with_retry(config, should_continue=lambda: True, sleep_func=time.sleep, connect_func=None):
    """Connect to Postgres, retrying indefinitely until it becomes available.

    Same pattern as collector.database.connect_with_retry -- duplicated
    rather than shared, since each service owns its own code end to end.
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


class ParquetRepository:
    """Persistence for parquet_batches / parquet_batch_sources /
    parquet_batch_outputs, plus the handful of ingested_files interactions
    the processor needs (lineage lookups, setting parquet_completed_at).

    Concurrency: a source CSV is claimed via claim_source(), which does
    `INSERT ... ON CONFLICT (source_archive, source_filename) DO NOTHING
    RETURNING id`. This is the same atomic insert-if-absent idiom already
    used for ingested_files in the collector service, and it fully satisfies
    "a source CSV must belong to no more than one active batch": concurrent
    claim attempts for the same file race on the UNIQUE (source_archive,
    source_filename) constraint at the database level, and only one can
    ever win, regardless of how many processor instances are running. We
    chose this over SELECT ... FOR UPDATE SKIP LOCKED because there is no
    pre-populated queue table of "available" rows to lock here -- a file's
    availability is defined by the *absence* of a parquet_batch_sources row,
    which SKIP LOCKED has nothing to skip over. ON CONFLICT DO NOTHING is
    the standard, documented PostgreSQL-safe mechanism for exactly this
    "claim by inserting" shape of problem.
    """

    def __init__(self, connection):
        self._connection = connection

    # -- lineage lookups against collector's ingested_files -----------------------------

    def get_ingested_file(self, filename: str):
        """Returns a dict with id/identified_on_file_intake for the given
        source archive filename, or None if collector hasn't recorded it."""
        with self._connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(
                "SELECT id, identified_on_file_intake FROM ingested_files WHERE filename = %s",
                (filename,),
            )
            return cursor.fetchone()

    def mark_parquet_completed(self, filename: str, when) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET parquet_completed_at = %s, lifecycle_status = 'processed' WHERE filename = %s",
                (when, filename),
            )

    def mark_source_claimed_in_ingested_files(self, filename: str) -> None:
        """Mirrors the claim into ingested_files.lifecycle_status so a
        single-table scan of ingested_files can answer 'what stage is this
        source in' without joining parquet_batch_sources. The authoritative
        record of the claim itself is still parquet_batch_sources."""
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET lifecycle_status = 'processing' WHERE filename = %s",
                (filename,),
            )

    def mark_source_failed_in_ingested_files(self, filename: str, failure_message: str) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET lifecycle_status = 'failed', failure_message = %s WHERE filename = %s",
                (failure_message, filename),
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

    # -- availability -------------------------------------------------------------------

    def is_source_claimed(self, source_archive: str, source_filename: str) -> bool:
        """Optimistic pre-check used during discovery, before attempting the
        atomic claim. A True result here is authoritative; a False result
        might still lose the race to claim_source(), which is fine -- the
        caller just moves on to the next candidate."""
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM parquet_batch_sources WHERE source_archive = %s AND source_filename = %s",
                (source_archive, source_filename),
            )
            return cursor.fetchone() is not None

    # -- batch lifecycle ------------------------------------------------------------------

    def create_batch(self, batch_id: str, schema_version: int) -> int:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO parquet_batches (batch_id, batch_status, schema_version)
                VALUES (%s, 'forming', %s)
                RETURNING id
                """,
                (batch_id, schema_version),
            )
            return cursor.fetchone()[0]

    def mark_batch_ready(self, batch_db_id: int, trigger: str, source_file_count: int, source_row_count: int) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE parquet_batches
                SET batch_status = 'ready', trigger = %s, source_file_count = %s, source_row_count = %s
                WHERE id = %s
                """,
                (trigger, source_file_count, source_row_count, batch_db_id),
            )

    def mark_batch_processing(self, batch_db_id: int, started_at) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE parquet_batches SET batch_status = 'processing', processing_started_at = %s WHERE id = %s",
                (started_at, batch_db_id),
            )

    def mark_batch_completed(
        self, batch_db_id: int, completed_at, parquet_row_count: int, parquet_file_count: int
    ) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE parquet_batches
                SET batch_status = 'completed', processing_completed_at = %s,
                    parquet_row_count = %s, parquet_file_count = %s
                WHERE id = %s
                """,
                (completed_at, parquet_row_count, parquet_file_count, batch_db_id),
            )

    def mark_batch_failed(self, batch_db_id: int, error_message: str, completed_at) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE parquet_batches
                SET batch_status = 'failed', processing_completed_at = %s, error_message = %s
                WHERE id = %s
                """,
                (completed_at, error_message, batch_db_id),
            )

    def get_batch(self, batch_id: str):
        with self._connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, batch_id, created_at, processing_started_at, processing_completed_at,
                       batch_status, trigger, source_file_count, source_row_count,
                       parquet_row_count, parquet_file_count, schema_version, error_message
                FROM parquet_batches WHERE batch_id = %s
                """,
                (batch_id,),
            )
            row = cursor.fetchone()
            return ParquetBatch(**row) if row else None

    def list_batches_in_status(self, statuses):
        with self._connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, batch_id, created_at, processing_started_at, processing_completed_at,
                       batch_status, trigger, source_file_count, source_row_count,
                       parquet_row_count, parquet_file_count, schema_version, error_message
                FROM parquet_batches WHERE batch_status = ANY(%s)
                ORDER BY created_at
                """,
                (list(statuses),),
            )
            return [ParquetBatch(**row) for row in cursor.fetchall()]

    # -- sources ----------------------------------------------------------------------------

    def claim_source(
        self,
        batch_db_id: int,
        ingested_file_id,
        source_archive: str,
        source_filename: str,
        source_path: str,
        source_size_bytes: int,
        source_row_count: int,
    ):
        """Returns the new parquet_batch_sources.id if this call won the
        claim, or None if another claim already exists for this file."""
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO parquet_batch_sources (
                    parquet_batch_id, ingested_file_id, source_archive, source_filename,
                    source_path, source_size_bytes, source_row_count, processing_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'claimed')
                ON CONFLICT (source_archive, source_filename) DO NOTHING
                RETURNING id
                """,
                (
                    batch_db_id,
                    ingested_file_id,
                    source_archive,
                    source_filename,
                    source_path,
                    source_size_bytes,
                    source_row_count,
                ),
            )
            row = cursor.fetchone()
            return row[0] if row else None

    def mark_source_processing(self, source_id: int) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE parquet_batch_sources SET processing_status = 'processing' WHERE id = %s",
                (source_id,),
            )

    def mark_source_completed(self, source_id: int, completed_at, source_row_count) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE parquet_batch_sources
                SET processing_status = 'completed', completed_at = %s, source_row_count = %s
                WHERE id = %s
                """,
                (completed_at, source_row_count, source_id),
            )

    def mark_source_failed(self, source_id: int, error_row_number, error_message: str, completed_at) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE parquet_batch_sources
                SET processing_status = 'failed', error_row_number = %s, error_message = %s, completed_at = %s
                WHERE id = %s
                """,
                (error_row_number, error_message, completed_at, source_id),
            )

    def release_source(self, source_id: int) -> None:
        """Un-claims a source (used on batch rollback for sources not
        responsible for the failure, and on startup recovery of a stale
        batch) by deleting its claim row entirely, so it is immediately
        eligible to be claimed again by a future batch.

        Also reverts ingested_files.lifecycle_status back to 'collected'
        for that filename -- bundled in here, rather than left to every
        caller to remember, so both the live-rollback path (batch_processor)
        and the startup-recovery path (recovery.py) get this for free.
        Guarded on the source still being 'processing' so we never
        clobber some other, unrelated state transition.
        """
        with self._connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM parquet_batch_sources WHERE id = %s RETURNING source_archive", (source_id,)
            )
            row = cursor.fetchone()
            if row is not None:
                cursor.execute(
                    "UPDATE ingested_files SET lifecycle_status = 'collected' "
                    "WHERE filename = %s AND lifecycle_status = 'processing'",
                    (row[0],),
                )

    def list_sources_for_batch(self, batch_db_id: int):
        with self._connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, parquet_batch_id, ingested_file_id, source_archive, source_filename,
                       source_path, source_size_bytes, source_row_count, processing_status,
                       error_row_number, error_message, created_at, completed_at
                FROM parquet_batch_sources WHERE parquet_batch_id = %s
                ORDER BY id
                """,
                (batch_db_id,),
            )
            return [ParquetBatchSource(**row) for row in cursor.fetchall()]

    # -- outputs ----------------------------------------------------------------------------

    def record_output(
        self,
        batch_db_id: int,
        partition_year: int,
        partition_month: int,
        partition_day: int,
        partition_hour: int,
        parquet_path: str,
        row_count: int,
        size_bytes: int,
    ) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO parquet_batch_outputs (
                    parquet_batch_id, partition_year, partition_month, partition_day,
                    partition_hour, parquet_path, row_count, size_bytes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (batch_db_id, partition_year, partition_month, partition_day, partition_hour, parquet_path, row_count, size_bytes),
            )

    def list_outputs_for_batch(self, batch_db_id: int):
        with self._connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, parquet_batch_id, partition_year, partition_month, partition_day,
                       partition_hour, parquet_path, row_count, size_bytes, created_at
                FROM parquet_batch_outputs WHERE parquet_batch_id = %s
                ORDER BY id
                """,
                (batch_db_id,),
            )
            return [ParquetBatchOutput(**row) for row in cursor.fetchall()]
