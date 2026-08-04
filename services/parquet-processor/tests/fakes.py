import dataclasses
from datetime import datetime, timezone

from app.models import ParquetBatch, ParquetBatchOutput, ParquetBatchSource


class FakeParquetRepository:
    """In-memory stand-in for database.ParquetRepository, implementing the
    same method signatures (including ON CONFLICT-style claim semantics) so
    batch_processor.py logic can be tested without a live Postgres
    instance."""

    def __init__(self):
        self._ingested_files = {}  # filename -> dict(id, identified_on_file_intake)
        self._batches = {}  # batch_id -> ParquetBatch
        self._batches_by_pk = {}  # pk -> batch_id
        self._sources = {}  # pk -> ParquetBatchSource
        self._source_key_to_pk = {}  # (source_archive, source_filename) -> pk
        self._outputs = {}  # pk -> ParquetBatchOutput
        self._parquet_completed = {}  # filename -> datetime
        self._next_batch_pk = 1
        self._next_source_pk = 1
        self._next_output_pk = 1
        self._service_control = {}
        self.ping_result = True
        self._lifecycle_status = {}  # filename -> str, mirrors ingested_files.lifecycle_status
        self._failure_messages = {}  # filename -> str

    # -- test setup helpers ---------------------------------------------------------------

    def seed_ingested_file(self, filename, file_id, identified_on_file_intake):
        self._ingested_files[filename] = {"id": file_id, "identified_on_file_intake": identified_on_file_intake}
        self._lifecycle_status.setdefault(filename, "collected")

    def parquet_completed_at(self, filename):
        return self._parquet_completed.get(filename)

    def get_lifecycle_status(self, filename):
        return self._lifecycle_status.get(filename)

    def get_failure_message(self, filename):
        return self._failure_messages.get(filename)

    # -- ingested_files lookups -------------------------------------------------------------

    def get_ingested_file(self, filename):
        return self._ingested_files.get(filename)

    def mark_parquet_completed(self, filename, when):
        self._parquet_completed[filename] = when
        self._lifecycle_status[filename] = "processed"

    def mark_source_claimed_in_ingested_files(self, filename):
        self._lifecycle_status[filename] = "processing"

    def mark_source_failed_in_ingested_files(self, filename, failure_message):
        self._lifecycle_status[filename] = "failed"
        self._failure_messages[filename] = failure_message

    # -- availability -------------------------------------------------------------------------

    def is_source_claimed(self, source_archive, source_filename):
        return (source_archive, source_filename) in self._source_key_to_pk

    # -- batch lifecycle ------------------------------------------------------------------------

    def create_batch(self, batch_id, schema_version):
        pk = self._next_batch_pk
        self._next_batch_pk += 1
        batch = ParquetBatch(
            id=pk,
            batch_id=batch_id,
            created_at=datetime.now(timezone.utc),
            processing_started_at=None,
            processing_completed_at=None,
            batch_status="forming",
            trigger=None,
            source_file_count=0,
            source_row_count=0,
            parquet_row_count=0,
            parquet_file_count=0,
            schema_version=schema_version,
            error_message=None,
        )
        self._batches_by_pk[pk] = batch
        self._batches[batch_id] = batch
        return pk

    def _update_batch(self, batch_db_id, **changes):
        existing = self._batches_by_pk[batch_db_id]
        updated = dataclasses.replace(existing, **changes)
        self._batches_by_pk[batch_db_id] = updated
        self._batches[updated.batch_id] = updated

    def mark_batch_ready(self, batch_db_id, trigger, source_file_count, source_row_count):
        self._update_batch(
            batch_db_id,
            batch_status="ready",
            trigger=trigger,
            source_file_count=source_file_count,
            source_row_count=source_row_count,
        )

    def mark_batch_processing(self, batch_db_id, started_at):
        self._update_batch(batch_db_id, batch_status="processing", processing_started_at=started_at)

    def mark_batch_completed(self, batch_db_id, completed_at, parquet_row_count, parquet_file_count):
        self._update_batch(
            batch_db_id,
            batch_status="completed",
            processing_completed_at=completed_at,
            parquet_row_count=parquet_row_count,
            parquet_file_count=parquet_file_count,
        )

    def mark_batch_failed(self, batch_db_id, error_message, completed_at):
        self._update_batch(
            batch_db_id, batch_status="failed", processing_completed_at=completed_at, error_message=error_message
        )

    def get_batch(self, batch_id):
        return self._batches.get(batch_id)

    def list_batches_in_status(self, statuses):
        statuses = set(statuses)
        return sorted(
            (b for b in self._batches_by_pk.values() if b.batch_status in statuses),
            key=lambda b: b.created_at,
        )

    # -- sources ----------------------------------------------------------------------------

    def claim_source(
        self, batch_db_id, ingested_file_id, source_archive, source_filename, source_path, source_size_bytes, source_row_count
    ):
        key = (source_archive, source_filename)
        if key in self._source_key_to_pk:
            return None  # matches ON CONFLICT (source_archive, source_filename) DO NOTHING

        pk = self._next_source_pk
        self._next_source_pk += 1
        source = ParquetBatchSource(
            id=pk,
            parquet_batch_id=batch_db_id,
            ingested_file_id=ingested_file_id,
            source_archive=source_archive,
            source_filename=source_filename,
            source_path=source_path,
            source_size_bytes=source_size_bytes,
            source_row_count=source_row_count,
            processing_status="claimed",
            error_row_number=None,
            error_message=None,
            created_at=datetime.now(timezone.utc),
            completed_at=None,
        )
        self._sources[pk] = source
        self._source_key_to_pk[key] = pk
        return pk

    def _update_source(self, source_id, **changes):
        existing = self._sources[source_id]
        self._sources[source_id] = dataclasses.replace(existing, **changes)

    def mark_source_processing(self, source_id):
        self._update_source(source_id, processing_status="processing")

    def mark_source_completed(self, source_id, completed_at, source_row_count):
        self._update_source(
            source_id, processing_status="completed", completed_at=completed_at, source_row_count=source_row_count
        )

    def mark_source_failed(self, source_id, error_row_number, error_message, completed_at):
        self._update_source(
            source_id,
            processing_status="failed",
            error_row_number=error_row_number,
            error_message=error_message,
            completed_at=completed_at,
        )

    def release_source(self, source_id):
        source = self._sources.pop(source_id, None)
        if source is not None:
            self._source_key_to_pk.pop((source.source_archive, source.source_filename), None)
            if self._lifecycle_status.get(source.source_archive) == "processing":
                self._lifecycle_status[source.source_archive] = "collected"

    def list_sources_for_batch(self, batch_db_id):
        return sorted((s for s in self._sources.values() if s.parquet_batch_id == batch_db_id), key=lambda s: s.id)

    def get_source_by_key(self, source_archive, source_filename):
        pk = self._source_key_to_pk.get((source_archive, source_filename))
        return self._sources.get(pk) if pk is not None else None

    # -- outputs ----------------------------------------------------------------------------

    def record_output(self, batch_db_id, partition_year, partition_month, partition_day, partition_hour, parquet_path, row_count, size_bytes):
        pk = self._next_output_pk
        self._next_output_pk += 1
        self._outputs[pk] = ParquetBatchOutput(
            id=pk,
            parquet_batch_id=batch_db_id,
            partition_year=partition_year,
            partition_month=partition_month,
            partition_day=partition_day,
            partition_hour=partition_hour,
            parquet_path=parquet_path,
            row_count=row_count,
            size_bytes=size_bytes,
            created_at=datetime.now(timezone.utc),
        )

    def list_outputs_for_batch(self, batch_db_id):
        return sorted((o for o in self._outputs.values() if o.parquet_batch_id == batch_db_id), key=lambda o: o.id)

    # -- health / service control --------------------------------------------------------

    def ping(self) -> bool:
        return self.ping_result

    def ensure_service_control_row(self, service_name, default_state="running"):
        self._service_control.setdefault(service_name, default_state)

    def get_desired_state(self, service_name) -> str:
        return self._service_control.get(service_name, "running")

    def set_desired_state(self, service_name, desired_state) -> None:
        self._service_control[service_name] = desired_state
