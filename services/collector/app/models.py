from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class IngestedFile:
    id: int
    date_time: datetime
    filename: str
    identified_on_file_intake: datetime
    size_bytes: int
    confirmed_not_growing: bool
    uncompressed_at: Optional[datetime] = None
    deleted_from_processed_at: Optional[datetime] = None
    deleted_from_archive_at: Optional[datetime] = None
    parquet_completed_at: Optional[datetime] = None
    lifecycle_status: str = "identified"
    failure_message: Optional[str] = None
    csv_size_bytes: Optional[int] = None


@dataclass(frozen=True)
class PipelineStageStats:
    file_count: int
    total_size_bytes: int = 0


@dataclass(frozen=True)
class ProcessingStageStats:
    file_count: int
    active_batch_count: int
    known_row_count: int


@dataclass(frozen=True)
class ProcessedStageStats:
    file_count: int
    total_size_bytes: int
    oldest_processed_at: Optional[datetime]


@dataclass(frozen=True)
class FailedStageStats:
    file_count: int
    batch_count: int


@dataclass(frozen=True)
class PipelineStatistics:
    generated_at: datetime
    awaiting_ingestion: PipelineStageStats
    collected: PipelineStageStats
    processing: ProcessingStageStats
    processed: ProcessedStageStats
    failed: FailedStageStats
    # Lifetime counters -- unlike the five stage buckets above, these never
    # shrink: total_files_seen counts every source archive collector has
    # ever identified regardless of its current lifecycle_status (including
    # ones now retention_deleted or failed), and total_events_stored sums
    # every row ever committed to the Parquet dataset (retention never
    # deletes Parquet output, only collector's own local copies, so this
    # figure is unaffected by retention).
    total_files_seen: int
    total_events_stored: int


@dataclass
class CandidateState:
    """In-memory stability timer for a file that has not yet been confirmed stable."""

    last_size: int
    last_checked_monotonic: float


@dataclass(frozen=True)
class ArchiveValidationResult:
    is_valid: bool
    reason: Optional[str]
    csv_members: list
