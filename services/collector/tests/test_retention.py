import os
import time
from datetime import datetime, timezone

from app import retention
from tests.fakes import FakeFileRepository


def _touch(path, age_seconds, now):
    path.write_text("data")
    old_time = now - age_seconds
    os.utime(path, (old_time, old_time))


# -- processed/ retention: per-source directory, gated on parquet_completed_at -------


def _touch_dir(path, age_seconds, now):
    path.mkdir()
    (path / f"{path.name}.tgz").write_text("tgz-bytes")
    old_time = now - age_seconds
    os.utime(path, (old_time, old_time))


def test_processed_directory_not_deleted_if_parquet_not_completed(tmp_path):
    """Safety gate: age alone must never delete a processed/<stem>/ directory --
    only once the parquet-processor has confirmed the whole batch committed."""
    now = time.time()
    repo = FakeFileRepository()
    repo.insert_identified_file("events_a.tgz", size_bytes=10, identified_on=datetime.now(timezone.utc))
    old_dir = tmp_path / "events_a"
    _touch_dir(old_dir, age_seconds=5 * 3600, now=now)

    deleted = retention.delete_old_processed_files(str(tmp_path), retention_hours=4, repository=repo, now=now)

    assert deleted == 0
    assert old_dir.exists()


def test_processed_directory_not_deleted_if_unknown_to_database(tmp_path):
    now = time.time()
    old_dir = tmp_path / "events_unknown"
    _touch_dir(old_dir, age_seconds=10 * 3600, now=now)

    deleted = retention.delete_old_processed_files(str(tmp_path), retention_hours=4, repository=FakeFileRepository(), now=now)

    assert deleted == 0
    assert old_dir.exists()


def test_processed_directory_deleted_once_old_and_parquet_completed(tmp_path):
    now = time.time()
    repo = FakeFileRepository()
    repo.insert_identified_file("events_b.tgz", size_bytes=10, identified_on=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_b.tgz", datetime.now(timezone.utc))
    old_dir = tmp_path / "events_b"
    _touch_dir(old_dir, age_seconds=5 * 3600, now=now)

    deleted = retention.delete_old_processed_files(str(tmp_path), retention_hours=4, repository=repo, now=now)

    assert deleted == 1
    assert not old_dir.exists()
    assert repo.get_file_record("events_b.tgz").deleted_from_processed_at is not None


def test_processed_directory_retained_if_parquet_completed_but_recent(tmp_path):
    now = time.time()
    repo = FakeFileRepository()
    repo.insert_identified_file("events_c.tgz", size_bytes=10, identified_on=datetime.now(timezone.utc))
    repo.mark_parquet_completed("events_c.tgz", datetime.now(timezone.utc))
    recent_dir = tmp_path / "events_c"
    _touch_dir(recent_dir, age_seconds=30 * 60, now=now)

    deleted = retention.delete_old_processed_files(str(tmp_path), retention_hours=4, repository=repo, now=now)

    assert deleted == 0
    assert recent_dir.exists()


def test_processed_stray_top_level_file_is_ignored(tmp_path):
    """The current layout is always a directory per source; a stray file at
    the top level (shouldn't normally happen) must not crash or be deleted."""
    now = time.time()
    stray_file = tmp_path / "stray.txt"
    _touch(stray_file, age_seconds=10 * 3600, now=now)

    deleted = retention.delete_old_processed_files(str(tmp_path), retention_hours=4, repository=FakeFileRepository(), now=now)

    assert deleted == 0
    assert stray_file.exists()


# -- archive/ retention: only after the collector has extracted the file -------------


def test_archive_file_not_deleted_if_not_yet_uncompressed(tmp_path):
    """Safety gate: a source file must never be deleted just because it's old --
    only once the collector has confirmed it already extracted it."""
    now = time.time()
    repo = FakeFileRepository()
    repo.insert_identified_file("events_b.tgz", size_bytes=10, identified_on=datetime.now(timezone.utc))
    old_file = tmp_path / "events_b.tgz"
    _touch(old_file, age_seconds=10 * 3600, now=now)

    deleted = retention.delete_old_archive_files(str(tmp_path), retention_hours=4, repository=repo, now=now)

    assert deleted == 0
    assert old_file.exists()


def test_archive_file_not_deleted_if_unknown_to_database(tmp_path):
    now = time.time()
    old_file = tmp_path / "events_unknown.tgz"
    _touch(old_file, age_seconds=10 * 3600, now=now)

    deleted = retention.delete_old_archive_files(str(tmp_path), retention_hours=4, repository=FakeFileRepository(), now=now)

    assert deleted == 0
    assert old_file.exists()


def test_archive_file_deleted_once_old_and_uncompressed(tmp_path):
    now = time.time()
    repo = FakeFileRepository()
    repo.insert_identified_file("events_c.tgz", size_bytes=10, identified_on=datetime.now(timezone.utc))
    repo.mark_collected("events_c.tgz", csv_size_bytes=20, when=datetime.now(timezone.utc))
    old_file = tmp_path / "events_c.tgz"
    _touch(old_file, age_seconds=10 * 3600, now=now)

    deleted = retention.delete_old_archive_files(str(tmp_path), retention_hours=4, repository=repo, now=now)

    assert deleted == 1
    assert not old_file.exists()
    assert repo.get_file_record("events_c.tgz").deleted_from_archive_at is not None


def test_archive_file_retained_if_uncompressed_but_recent(tmp_path):
    now = time.time()
    repo = FakeFileRepository()
    repo.insert_identified_file("events_d.tgz", size_bytes=10, identified_on=datetime.now(timezone.utc))
    repo.mark_collected("events_d.tgz", csv_size_bytes=20, when=datetime.now(timezone.utc))
    recent_file = tmp_path / "events_d.tgz"
    _touch(recent_file, age_seconds=30 * 60, now=now)

    deleted = retention.delete_old_archive_files(str(tmp_path), retention_hours=4, repository=repo, now=now)

    assert deleted == 0
    assert recent_file.exists()
