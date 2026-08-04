import dataclasses
from datetime import datetime, timezone

from app.models import (
    FailedStageStats,
    IngestedFile,
    PipelineStageStats,
    PipelineStatistics,
    ProcessedStageStats,
    ProcessingStageStats,
)


class FakeFileRepository:
    """In-memory stand-in for PostgresFileRepository, implementing the same
    method signatures so collector.py logic can be tested without a live
    Postgres instance."""

    def __init__(self):
        self._rows = {}
        self._next_id = 1
        self._service_control = {}
        self.ping_result = True
        # Collector's own tables (ingested_files) drive most stages, but
        # "processing" and "failed.batch_count" come from parquet_batches /
        # parquet_batch_sources, which this fake doesn't simulate (that's
        # parquet-processor's domain) -- tests set these directly instead.
        self._processing_stats = {"file_count": 0, "active_batch_count": 0, "known_row_count": 0}
        self._failed_batch_count = 0
        # total_events_stored comes from parquet_batch_outputs, which this
        # fake doesn't simulate either (same reasoning as processing_stats
        # above) -- tests set it directly via set_total_events_stored().
        self._total_events_stored = 0
        # Settable by tests to simulate a database failure. Checked inside
        # get_pipeline_statistics() itself (not by reassigning the bound
        # method) so it still takes effect even when a caller captured a
        # reference to the method before the test set this.
        self.pipeline_statistics_error = None

    def insert_identified_file(self, filename, size_bytes, identified_on) -> bool:
        if filename in self._rows:
            return False
        self._rows[filename] = IngestedFile(
            id=self._next_id,
            date_time=datetime.now(timezone.utc),
            filename=filename,
            identified_on_file_intake=identified_on,
            size_bytes=size_bytes,
            confirmed_not_growing=False,
        )
        self._next_id += 1
        return True

    def get_file_record(self, filename):
        return self._rows.get(filename)

    def _update(self, filename, **changes):
        existing = self._rows.get(filename)
        if existing is None:
            return  # matches Postgres UPDATE ... WHERE filename = X matching zero rows
        self._rows[filename] = dataclasses.replace(existing, **changes)

    def update_size(self, filename, size_bytes):
        self._update(filename, size_bytes=size_bytes)

    def mark_stability_check_started(self, filename):
        self._update(filename, lifecycle_status="stability_check")

    def mark_stable(self, filename, size_bytes):
        self._update(filename, size_bytes=size_bytes, confirmed_not_growing=True)

    def mark_collected(self, filename, csv_size_bytes, when):
        self._update(filename, uncompressed_at=when, csv_size_bytes=csv_size_bytes, lifecycle_status="collected")

    def mark_collection_failed(self, filename, failure_message):
        self._update(filename, lifecycle_status="failed", failure_message=failure_message)

    def mark_deleted_from_processed(self, filename, when):
        self._update(filename, deleted_from_processed_at=when, lifecycle_status="retention_deleted")

    def mark_deleted_from_archive(self, filename, when):
        self._update(filename, deleted_from_archive_at=when)

    def mark_parquet_completed(self, filename, when):
        """Test helper only -- in production this flag is set by parquet-processor,
        not by collector's own repository."""
        self._update(filename, parquet_completed_at=when, lifecycle_status="processed")

    @property
    def rows(self):
        return dict(self._rows)

    # -- pipeline statistics ----------------------------------------------------------------

    def set_processing_stats(self, file_count, active_batch_count, known_row_count):
        self._processing_stats = {
            "file_count": file_count,
            "active_batch_count": active_batch_count,
            "known_row_count": known_row_count,
        }

    def set_failed_batch_count(self, count):
        self._failed_batch_count = count

    def set_total_events_stored(self, count):
        self._total_events_stored = count

    def get_pipeline_statistics(self) -> PipelineStatistics:
        if self.pipeline_statistics_error is not None:
            raise self.pipeline_statistics_error

        def rows_in(*statuses):
            return [r for r in self._rows.values() if r.lifecycle_status in statuses]

        def archive_size(rows):
            return sum(r.size_bytes or 0 for r in rows)

        def archive_and_csv_size(rows):
            return sum((r.size_bytes or 0) + (r.csv_size_bytes or 0) for r in rows)

        awaiting = rows_in("identified", "stability_check")
        collected = rows_in("collected", "waiting_for_batch")
        processed = rows_in("processed")
        failed = rows_in("failed")

        oldest_processed_at = min(
            (r.parquet_completed_at for r in processed if r.parquet_completed_at is not None),
            default=None,
        )

        return PipelineStatistics(
            generated_at=datetime.now(timezone.utc),
            awaiting_ingestion=PipelineStageStats(file_count=len(awaiting), total_size_bytes=archive_size(awaiting)),
            collected=PipelineStageStats(file_count=len(collected), total_size_bytes=archive_and_csv_size(collected)),
            processing=ProcessingStageStats(**self._processing_stats),
            processed=ProcessedStageStats(
                file_count=len(processed),
                total_size_bytes=archive_and_csv_size(processed),
                oldest_processed_at=oldest_processed_at,
            ),
            failed=FailedStageStats(file_count=len(failed), batch_count=self._failed_batch_count),
            total_files_seen=len(self._rows),
            total_events_stored=self._total_events_stored,
        )

    # -- health / service control --------------------------------------------------------

    def ping(self) -> bool:
        return self.ping_result

    def ensure_service_control_row(self, service_name, default_state="running"):
        self._service_control.setdefault(service_name, default_state)

    def get_desired_state(self, service_name) -> str:
        return self._service_control.get(service_name, "running")

    def set_desired_state(self, service_name, desired_state) -> None:
        self._service_control[service_name] = desired_state
