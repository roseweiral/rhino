import logging
import os
import shutil
import time
from datetime import datetime, timezone

logger = logging.getLogger("collector.retention")


def delete_old_processed_files(processed_directory: str, retention_hours: float, repository, now: float = None) -> int:
    """Delete a processed/<stem>/ source directory once retention has been
    satisfied for it.

    Each entry under processed_directory is a per-source directory (e.g.
    processed/events_X/ holding events_X.tgz and, once the parquet-processor
    has claimed it, events_X.csv too). Since Task 4, deletion age alone is
    not a safe signal any more: a directory could still be mid-batch, or its
    batch could have failed, or its CSV might not have arrived yet. The
    ingested_files.parquet_completed_at flag is the durable, cross-service
    signal that the parquet-processor sets only after that source's batch
    has been fully committed (Parquet outputs written+validated, DB updated,
    and the CSV moved beside its .tgz) -- so it doubles as proof that
    nothing in the directory is still being written. A directory is only
    ever deleted once that flag is set AND it's older than retention_hours;
    age by itself, or an unknown/incomplete source, never triggers deletion.

    Only ever touches processed_directory. Returns the number of directories deleted.
    """
    now = time.time() if now is None else now
    threshold_seconds = retention_hours * 3600
    deleted = 0

    for entry in os.scandir(processed_directory):
        if not entry.is_dir():
            continue  # unexpected top-level file; the current layout is always a directory per source

        filename = f"{entry.name}.tgz"
        record = repository.get_file_record(filename)
        if record is None or record.parquet_completed_at is None:
            continue

        age_seconds = now - entry.stat().st_mtime
        if age_seconds <= threshold_seconds:
            continue

        shutil.rmtree(entry.path)
        deleted += 1

        logger.info(
            "processed_file_deleted filename=%s age_seconds=%s retention_hours=%s",
            filename,
            int(age_seconds),
            retention_hours,
        )
        repository.mark_deleted_from_processed(filename, datetime.fromtimestamp(now, tz=timezone.utc))

    return deleted


def delete_old_archive_files(archive_directory: str, retention_hours: float, repository, now: float = None) -> int:
    """Delete .tgz files from archive_directory once they are older than
    retention_hours AND the collector has already extracted them
    (uncompressed_at is set).

    The uncompressed_at gate is a safety check: it prevents ever deleting a
    source file the collector hasn't finished with yet, regardless of how
    old the file is. Only ever touches archive_directory. Returns the number
    of files deleted.
    """
    now = time.time() if now is None else now
    threshold_seconds = retention_hours * 3600
    deleted = 0

    for name in os.listdir(archive_directory):
        if not name.endswith(".tgz"):
            continue
        path = os.path.join(archive_directory, name)
        if not os.path.isfile(path):
            continue

        record = repository.get_file_record(name)
        if record is None or record.uncompressed_at is None:
            continue

        age_seconds = now - os.path.getmtime(path)
        if age_seconds <= threshold_seconds:
            continue

        os.remove(path)
        deleted += 1

        logger.info(
            "archive_file_deleted filename=%s age_seconds=%s retention_hours=%s",
            name,
            int(age_seconds),
            retention_hours,
        )
        repository.mark_deleted_from_archive(name, datetime.fromtimestamp(now, tz=timezone.utc))

    return deleted
