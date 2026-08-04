import io
import os
import shutil
import tarfile
import time

import pytest

from app import config as config_module
from app.collector import Collector
from tests.fakes import FakeFileRepository


class FakeClock:
    def __init__(self, start=0.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make_config(tmp_path, **overrides):
    source = tmp_path / "archive"
    collector_root = tmp_path / "collector-data"
    incoming = collector_root / "incoming"
    processing = collector_root / "processing"
    processed = collector_root / "processed"
    for directory in (source, incoming, processing, processed):
        directory.mkdir(parents=True)

    defaults = dict(
        log_level="INFO",
        source_archive_directory=str(source),
        collector_data_root=str(collector_root),
        incoming_directory=str(incoming),
        processing_directory=str(processing),
        processed_directory=str(processed),
        poll_interval_seconds=5,
        stability_wait_seconds=60,
        retention_hours=4,
        postgres_db="db",
        postgres_user="user",
        postgres_password="pw",
        postgres_host="host",
        postgres_port=5432,
        db_connect_retry_interval_seconds=5,
        control_port=8082,
    )
    defaults.update(overrides)
    return config_module.Config(**defaults)


def write_tgz(path, csv_name, csv_content=b"date_time,server_ip\n2026-01-01T00:00:00Z,10.0.0.1\n"):
    with tarfile.open(path, "w:gz") as tar:
        info = tarfile.TarInfo(name=csv_name)
        info.size = len(csv_content)
        tar.addfile(info, io.BytesIO(csv_content))


@pytest.fixture
def env(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)
    return cfg, repo, clock, collector


def _source_path(cfg, filename):
    return os.path.join(cfg.source_archive_directory, filename)


def _processed_path(cfg, filename):
    stem = filename[: -len(".tgz")] if filename.endswith(".tgz") else filename
    return os.path.join(cfg.processed_directory, stem, filename)


def test_new_file_is_inserted_into_database(env):
    cfg, repo, clock, collector = env
    filename = "events_a.tgz"
    write_tgz(_source_path(cfg, filename), "events_a.csv")

    collector.process_file(filename)

    record = repo.get_file_record(filename)
    assert record is not None
    assert record.filename == filename
    assert record.confirmed_not_growing is False


def test_same_filename_is_not_inserted_twice(env):
    cfg, repo, clock, collector = env
    filename = "events_b.tgz"
    write_tgz(_source_path(cfg, filename), "events_b.csv")

    collector.process_file(filename)
    first_id = repo.get_file_record(filename).id

    collector.process_file(filename)  # second poll cycle, file already known
    second_record = repo.get_file_record(filename)

    assert second_record.id == first_id
    assert len(repo.rows) == 1


def test_file_not_confirmed_before_wait_period(env):
    cfg, repo, clock, collector = env
    filename = "events_c.tgz"
    write_tgz(_source_path(cfg, filename), "events_c.csv")

    collector.process_file(filename)  # identify
    clock.advance(10)  # well under the 60s default wait
    collector.process_file(filename)  # stability check, too soon

    assert repo.get_file_record(filename).confirmed_not_growing is False


def test_file_with_changing_size_remains_unconfirmed(env):
    cfg, repo, clock, collector = env
    filename = "events_d.tgz"
    path = _source_path(cfg, filename)
    write_tgz(path, "events_d.csv")

    collector.process_file(filename)  # identify
    clock.advance(60)

    with open(path, "ab") as fh:
        fh.write(b"extra bytes to grow the file")

    collector.process_file(filename)  # size changed -> stays unconfirmed, timer resets
    record = repo.get_file_record(filename)
    assert record.confirmed_not_growing is False
    assert record.size_bytes == os.path.getsize(path)

    clock.advance(10)
    collector.process_file(filename)  # still too soon since the reset
    assert repo.get_file_record(filename).confirmed_not_growing is False


def test_file_confirmed_stable_after_unchanged_wait_period(env):
    cfg, repo, clock, collector = env
    filename = "events_e.tgz"
    write_tgz(_source_path(cfg, filename), "events_e.csv")

    collector.process_file(filename)  # identify
    clock.advance(60)
    collector.process_file(filename)  # size unchanged for a full period -> stable

    assert repo.get_file_record(filename).confirmed_not_growing is True


def test_stable_file_is_copied_to_incoming(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_f.tgz"
    write_tgz(_source_path(cfg, filename), "events_f.csv")
    collector.process_file(filename)
    clock.advance(60)
    collector.process_file(filename)  # now confirmed stable
    collector.process_file(filename)  # next cycle: performs the copy

    assert os.path.exists(os.path.join(cfg.incoming_directory, filename)) or os.path.exists(
        _processed_path(cfg, filename)
    )


def test_copy_uses_partial_filename_before_final_rename(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    collector = Collector(cfg, repo, monotonic=FakeClock())

    filename = "events_g.tgz"
    write_tgz(_source_path(cfg, filename), "events_g.csv")

    import app.collector as collector_module

    seen = {}
    real_replace = os.replace

    def spy_replace(src, dst):
        seen["src"] = src
        seen["dst"] = dst
        return real_replace(src, dst)

    monkeypatch.setattr(collector_module.os, "replace", spy_replace)

    result = collector.copy_to_incoming(filename)

    assert seen["src"].endswith(".partial")
    assert not seen["dst"].endswith(".partial")
    assert result == os.path.join(cfg.incoming_directory, filename)


def test_copy_verifies_size_and_rejects_mismatch(tmp_path, monkeypatch):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    collector = Collector(cfg, repo, monotonic=FakeClock())

    filename = "events_h.tgz"
    write_tgz(_source_path(cfg, filename), "events_h.csv")

    import app.collector as collector_module

    real_getsize = os.path.getsize

    def fake_getsize(path):
        if path.endswith(".partial"):
            return real_getsize(path) + 1
        return real_getsize(path)

    monkeypatch.setattr(collector_module.os.path, "getsize", fake_getsize)

    result = collector.copy_to_incoming(filename)

    assert result is None
    assert not os.path.exists(os.path.join(cfg.incoming_directory, filename))
    assert not os.path.exists(os.path.join(cfg.incoming_directory, filename + ".partial"))


def test_valid_archive_is_extracted_and_moved_to_processed(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_i.tgz"
    write_tgz(_source_path(cfg, filename), "events_i.csv")
    collector.process_file(filename)
    clock.advance(60)
    collector.process_file(filename)  # confirmed stable
    collector.process_file(filename)  # copy
    collector.process_file(filename)  # validate + extract + move

    processed_path = _processed_path(cfg, filename)
    stem = filename[: -len(".tgz")]
    extracted_csv = os.path.join(cfg.processing_directory, stem, "events_i.csv")

    assert os.path.exists(processed_path)
    assert os.path.exists(extracted_csv)
    assert not os.path.exists(os.path.join(cfg.incoming_directory, filename))
    assert repo.get_file_record(filename).uncompressed_at is not None


def test_invalid_archive_is_not_moved_to_processed(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_j.tgz"
    # Archive with no CSV member at all -> fails validation.
    with tarfile.open(_source_path(cfg, filename), "w:gz") as tar:
        data = b"not a csv"
        info = tarfile.TarInfo(name="readme.txt")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))

    collector.process_file(filename)
    clock.advance(60)
    collector.process_file(filename)  # confirmed stable
    collector.process_file(filename)  # copy
    collector.process_file(filename)  # validation fails, stays in incoming

    assert os.path.exists(os.path.join(cfg.incoming_directory, filename))
    assert not os.path.exists(_processed_path(cfg, filename))


def test_invalid_archive_marks_lifecycle_failed_and_stops_retrying(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_bad_archive.tgz"
    with tarfile.open(_source_path(cfg, filename), "w:gz") as tar:
        data = b"not a csv"
        info = tarfile.TarInfo(name="readme.txt")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))

    collector.process_file(filename)
    clock.advance(60)
    collector.process_file(filename)  # confirmed stable
    collector.process_file(filename)  # copy
    collector.process_file(filename)  # validation fails -> lifecycle_status='failed'

    record = repo.get_file_record(filename)
    assert record.lifecycle_status == "failed"
    assert record.failure_message

    # A later poll must not retry it: the incoming/ copy is left exactly as
    # it was, not re-validated, re-copied, or removed.
    incoming_snapshot = os.path.getmtime(os.path.join(cfg.incoming_directory, filename))
    clock.advance(1000)
    collector.process_file(filename)
    assert os.path.getmtime(os.path.join(cfg.incoming_directory, filename)) == incoming_snapshot
    assert repo.get_file_record(filename).lifecycle_status == "failed"


def test_stability_check_transition_is_recorded(tmp_path):
    """The stability clock starts immediately upon identification (see
    identify_new_file), so 'the stability check begins' happens on the very
    same poll cycle as identification, not on some later observation."""
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_m2.tgz"
    write_tgz(_source_path(cfg, filename), "events_m2.csv")

    collector.process_file(filename)  # identify
    assert repo.get_file_record(filename).lifecycle_status == "stability_check"


def test_collected_records_csv_size_bytes(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_n2.tgz"
    write_tgz(_source_path(cfg, filename), "events_n2.csv")
    collector.process_file(filename)
    clock.advance(60)
    collector.process_file(filename)  # confirmed stable
    collector.process_file(filename)  # copy
    collector.process_file(filename)  # validate + extract + move

    record = repo.get_file_record(filename)
    assert record.lifecycle_status == "collected"
    assert record.csv_size_bytes is not None
    assert record.csv_size_bytes > 0

    extracted_csv = os.path.join(cfg.processing_directory, "events_n2", "events_n2.csv")
    assert record.csv_size_bytes == os.path.getsize(extracted_csv)


def test_source_file_is_never_deleted(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_k.tgz"
    write_tgz(_source_path(cfg, filename), "events_k.csv")

    for _ in range(6):
        collector.process_file(filename)
        clock.advance(60)

    assert os.path.exists(_source_path(cfg, filename))


def test_file_deleted_by_retention_is_not_reprocessed(tmp_path):
    """A source file never leaves /data/archive. Once its processed/ copy has
    aged out via retention, the collector must not treat that as 'not yet
    copied' and start the lifecycle over."""
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_l.tgz"
    write_tgz(_source_path(cfg, filename), "events_l.csv")
    collector.process_file(filename)  # identify
    clock.advance(60)
    collector.process_file(filename)  # confirm stable
    collector.process_file(filename)  # copy + validate + extract + move

    processed_path = _processed_path(cfg, filename)
    assert os.path.exists(processed_path)

    # Simulate retention.delete_old_processed_files() having removed it.
    shutil.rmtree(os.path.dirname(processed_path))

    collector.process_file(filename)  # a later poll cycle, source still present

    assert not os.path.exists(os.path.join(cfg.incoming_directory, filename))
    assert not os.path.exists(processed_path)


def test_poll_once_processes_multiple_independent_candidates(tmp_path):
    cfg = make_config(tmp_path)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    write_tgz(_source_path(cfg, "events_x.tgz"), "events_x.csv")
    write_tgz(_source_path(cfg, "events_y.tgz"), "events_y.csv")

    collector.poll_once()  # both identified

    assert repo.get_file_record("events_x.tgz") is not None
    assert repo.get_file_record("events_y.tgz") is not None

    # Grow only events_y between polls.
    with open(_source_path(cfg, "events_y.tgz"), "ab") as fh:
        fh.write(b"more")

    clock.advance(60)
    collector.poll_once()

    assert repo.get_file_record("events_x.tgz").confirmed_not_growing is True
    assert repo.get_file_record("events_y.tgz").confirmed_not_growing is False


def test_run_retention_deletes_old_archive_source_after_full_lifecycle(tmp_path):
    cfg = make_config(tmp_path, retention_hours=4)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_m.tgz"
    source_path = _source_path(cfg, filename)
    write_tgz(source_path, "events_m.csv")
    collector.process_file(filename)  # identify
    clock.advance(60)
    collector.process_file(filename)  # confirm stable
    collector.process_file(filename)  # copy + validate + extract + move

    assert repo.get_file_record(filename).uncompressed_at is not None

    # Backdate the source file past the retention window.
    old_time = time.time() - 5 * 3600
    os.utime(source_path, (old_time, old_time))

    collector.run_retention()

    assert not os.path.exists(source_path)
    assert repo.get_file_record(filename).deleted_from_archive_at is not None


def test_run_retention_never_deletes_archive_source_that_is_not_yet_processed(tmp_path):
    cfg = make_config(tmp_path, retention_hours=4)
    repo = FakeFileRepository()
    clock = FakeClock()
    collector = Collector(cfg, repo, monotonic=clock)

    filename = "events_n.tgz"
    source_path = _source_path(cfg, filename)
    write_tgz(source_path, "events_n.csv")
    collector.process_file(filename)  # identify only -- never confirmed/copied/extracted

    old_time = time.time() - 10 * 3600
    os.utime(source_path, (old_time, old_time))

    collector.run_retention()

    assert os.path.exists(source_path)
