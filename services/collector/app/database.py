import logging
import time
from datetime import datetime, timezone

import psycopg2
import psycopg2.extras

from app.models import (
    FailedStageStats,
    IngestedFile,
    PipelineStageStats,
    PipelineStatistics,
    ProcessedStageStats,
    ProcessingStageStats,
)

logger = logging.getLogger("collector.database")

# One statement, one round trip: under Postgres's MVCC a single SELECT
# always sees one consistent snapshot, even though the connection runs in
# autocommit mode -- this is what "one logically consistent snapshot"
# actually requires here, not an explicit transaction wrapper.
_PIPELINE_STATISTICS_QUERY = """
WITH lifecycle_counts AS (
    SELECT
        lifecycle_status,
        COUNT(*) AS file_count,
        COALESCE(SUM(size_bytes), 0) AS archive_size_bytes,
        COALESCE(SUM(csv_size_bytes), 0) AS csv_size_bytes,
        MIN(parquet_completed_at) AS oldest_processed_at
    FROM ingested_files
    GROUP BY lifecycle_status
),
processing_agg AS (
    SELECT
        COUNT(DISTINCT pbs.id) AS file_count,
        COUNT(DISTINCT pb.id) AS active_batch_count,
        COALESCE(SUM(pbs.source_row_count), 0) AS known_row_count
    FROM parquet_batch_sources pbs
    JOIN parquet_batches pb ON pb.id = pbs.parquet_batch_id
    WHERE pb.batch_status IN ('forming', 'ready', 'processing')
),
failed_batches AS (
    SELECT COUNT(*) AS batch_count FROM parquet_batches WHERE batch_status = 'failed'
),
total_files AS (
    -- Lifetime count of every source archive collector has ever
    -- identified, regardless of its current lifecycle_status.
    SELECT COUNT(*) AS file_count FROM ingested_files
),
total_events AS (
    -- Lifetime sum of rows committed to the Parquet dataset.
    -- parquet_batch_outputs rows are only ever inserted after a batch's
    -- output has been validated and committed (see
    -- parquet-processor's batch_processor.py) -- a failed or rolled-back
    -- batch never reaches record_output(), so this can't overcount, and
    -- retention never deletes these rows or the Parquet files they
    -- describe, so it can't undercount either.
    SELECT COALESCE(SUM(row_count), 0) AS row_count FROM parquet_batch_outputs
)
SELECT
    COALESCE((SELECT SUM(file_count) FROM lifecycle_counts
              WHERE lifecycle_status IN ('identified', 'stability_check')), 0) AS awaiting_ingestion_file_count,
    COALESCE((SELECT SUM(archive_size_bytes) FROM lifecycle_counts
              WHERE lifecycle_status IN ('identified', 'stability_check')), 0) AS awaiting_ingestion_size_bytes,
    COALESCE((SELECT SUM(file_count) FROM lifecycle_counts
              WHERE lifecycle_status IN ('collected', 'waiting_for_batch')), 0) AS collected_file_count,
    COALESCE((SELECT SUM(archive_size_bytes + csv_size_bytes) FROM lifecycle_counts
              WHERE lifecycle_status IN ('collected', 'waiting_for_batch')), 0) AS collected_size_bytes,
    COALESCE((SELECT file_count FROM processing_agg), 0) AS processing_file_count,
    COALESCE((SELECT active_batch_count FROM processing_agg), 0) AS processing_active_batch_count,
    COALESCE((SELECT known_row_count FROM processing_agg), 0) AS processing_known_row_count,
    COALESCE((SELECT SUM(file_count) FROM lifecycle_counts
              WHERE lifecycle_status = 'processed'), 0) AS processed_file_count,
    COALESCE((SELECT SUM(archive_size_bytes + csv_size_bytes) FROM lifecycle_counts
              WHERE lifecycle_status = 'processed'), 0) AS processed_size_bytes,
    (SELECT MIN(oldest_processed_at) FROM lifecycle_counts WHERE lifecycle_status = 'processed') AS processed_oldest_at,
    COALESCE((SELECT SUM(file_count) FROM lifecycle_counts
              WHERE lifecycle_status = 'failed'), 0) AS failed_file_count,
    COALESCE((SELECT batch_count FROM failed_batches), 0) AS failed_batch_count,
    (SELECT file_count FROM total_files) AS total_files_seen,
    (SELECT row_count FROM total_events) AS total_events_stored
"""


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
        """Returns True if a new row was inserted, False if filename already existed.

        lifecycle_status defaults to 'identified' via the column default --
        no need to set it explicitly here.
        """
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
                       deleted_from_archive_at, parquet_completed_at, lifecycle_status,
                       failure_message, csv_size_bytes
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

    def mark_stability_check_started(self, filename: str) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET lifecycle_status = 'stability_check' WHERE filename = %s",
                (filename,),
            )

    def mark_stable(self, filename: str, size_bytes: int) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET size_bytes = %s, confirmed_not_growing = TRUE WHERE filename = %s",
                (size_bytes, filename),
            )

    def mark_collected(self, filename: str, csv_size_bytes: int, when) -> None:
        """The file has been successfully copied and extracted -- its CSV is
        now sitting in processing/, ready to be claimed by a batch."""
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE ingested_files
                SET uncompressed_at = %s, csv_size_bytes = %s, lifecycle_status = 'collected'
                WHERE filename = %s
                """,
                (when, csv_size_bytes, filename),
            )

    def mark_collection_failed(self, filename: str, failure_message: str) -> None:
        """Terminal state: the collector will not retry this file again.
        Used for deterministic, content-based failures (invalid/unsafe
        archive, extraction failure) where retrying the exact same bytes
        would just fail the same way forever."""
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET lifecycle_status = 'failed', failure_message = %s WHERE filename = %s",
                (failure_message, filename),
            )

    def mark_deleted_from_processed(self, filename: str, when) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE ingested_files
                SET deleted_from_processed_at = %s, lifecycle_status = 'retention_deleted'
                WHERE filename = %s
                """,
                (when, filename),
            )

    def mark_deleted_from_archive(self, filename: str, when) -> None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ingested_files SET deleted_from_archive_at = %s WHERE filename = %s",
                (when, filename),
            )

    # -- pipeline statistics --------------------------------------------------------------

    def get_pipeline_statistics(self) -> PipelineStatistics:
        with self._connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(_PIPELINE_STATISTICS_QUERY)
            row = cursor.fetchone()

        return PipelineStatistics(
            generated_at=datetime.now(timezone.utc),
            awaiting_ingestion=PipelineStageStats(
                file_count=int(row["awaiting_ingestion_file_count"]),
                total_size_bytes=int(row["awaiting_ingestion_size_bytes"]),
            ),
            collected=PipelineStageStats(
                file_count=int(row["collected_file_count"]),
                total_size_bytes=int(row["collected_size_bytes"]),
            ),
            processing=ProcessingStageStats(
                file_count=int(row["processing_file_count"]),
                active_batch_count=int(row["processing_active_batch_count"]),
                known_row_count=int(row["processing_known_row_count"]),
            ),
            processed=ProcessedStageStats(
                file_count=int(row["processed_file_count"]),
                total_size_bytes=int(row["processed_size_bytes"]),
                oldest_processed_at=row["processed_oldest_at"],
            ),
            failed=FailedStageStats(
                file_count=int(row["failed_file_count"]),
                batch_count=int(row["failed_batch_count"]),
            ),
            total_files_seen=int(row["total_files_seen"]),
            total_events_stored=int(row["total_events_stored"]),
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
