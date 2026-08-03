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
