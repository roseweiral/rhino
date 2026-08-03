import dataclasses
from datetime import datetime, timezone

from app.models import IngestedFile


class FakeFileRepository:
    """In-memory stand-in for PostgresFileRepository, implementing the same
    method signatures so collector.py logic can be tested without a live
    Postgres instance."""

    def __init__(self):
        self._rows = {}
        self._next_id = 1
        self._service_control = {}
        self.ping_result = True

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

    def mark_stable(self, filename, size_bytes):
        self._update(filename, size_bytes=size_bytes, confirmed_not_growing=True)

    def mark_uncompressed(self, filename, when):
        self._update(filename, uncompressed_at=when)

    def mark_deleted_from_processed(self, filename, when):
        self._update(filename, deleted_from_processed_at=when)

    def mark_deleted_from_archive(self, filename, when):
        self._update(filename, deleted_from_archive_at=when)

    def mark_parquet_completed(self, filename, when):
        """Test helper only -- in production this flag is set by parquet-processor,
        not by collector's own repository."""
        self._update(filename, parquet_completed_at=when)

    @property
    def rows(self):
        return dict(self._rows)

    # -- health / service control --------------------------------------------------------

    def ping(self) -> bool:
        return self.ping_result

    def ensure_service_control_row(self, service_name, default_state="running"):
        self._service_control.setdefault(service_name, default_state)

    def get_desired_state(self, service_name) -> str:
        return self._service_control.get(service_name, "running")

    def set_desired_state(self, service_name, desired_state) -> None:
        self._service_control[service_name] = desired_state
