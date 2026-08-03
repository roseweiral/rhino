from dataclasses import dataclass
from datetime import datetime
from typing import Optional

# Batch trigger reasons.
TRIGGER_MAX_FILES = "max_files"
TRIGGER_MAX_ROWS = "max_rows"
TRIGGER_MAX_WAIT = "max_wait"
TRIGGER_OVERSIZED_SOURCE = "oversized_source"

# parquet_batches.batch_status values.
STATUS_FORMING = "forming"
STATUS_READY = "ready"
STATUS_PROCESSING = "processing"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"

# parquet_batch_sources.processing_status values.
SOURCE_CLAIMED = "claimed"
SOURCE_PROCESSING = "processing"
SOURCE_COMPLETED = "completed"
SOURCE_FAILED = "failed"


@dataclass(frozen=True)
class CsvCandidate:
    """A CSV file sitting under /collector-data/processing, not yet claimed
    by any batch."""

    path: str
    source_archive: str  # e.g. events_X.tgz
    source_filename: str  # e.g. events_X.csv
    stem: str  # e.g. events_X
    size_bytes: int
    row_count: int  # exact count from a cheap line-count pass, excluding header
    waiting_since: float  # unix timestamp, from the CSV's own mtime


@dataclass(frozen=True)
class BatchDecision:
    candidates: list  # list[CsvCandidate]
    trigger: str


@dataclass(frozen=True)
class ParquetBatch:
    id: int
    batch_id: str
    created_at: datetime
    processing_started_at: Optional[datetime]
    processing_completed_at: Optional[datetime]
    batch_status: str
    trigger: Optional[str]
    source_file_count: int
    source_row_count: int
    parquet_row_count: int
    parquet_file_count: int
    schema_version: int
    error_message: Optional[str]


@dataclass(frozen=True)
class ParquetBatchSource:
    id: int
    parquet_batch_id: int
    ingested_file_id: Optional[int]
    source_archive: str
    source_filename: str
    source_path: str
    source_size_bytes: Optional[int]
    source_row_count: Optional[int]
    processing_status: str
    error_row_number: Optional[int]
    error_message: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]


@dataclass(frozen=True)
class ParquetBatchOutput:
    id: int
    parquet_batch_id: int
    partition_year: int
    partition_month: int
    partition_day: int
    partition_hour: int
    parquet_path: str
    row_count: int
    size_bytes: int
    created_at: datetime


class SourceValidationError(Exception):
    """A source CSV failed header or row validation. Carries the row number
    (1-based, counting only data rows, None for header-level failures) so
    the caller can record it against the source and fail the batch."""

    def __init__(self, message: str, row_number: Optional[int] = None):
        super().__init__(message)
        self.row_number = row_number
