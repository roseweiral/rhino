import csv
import os
import tarfile

import pytest

from app import config as config_module
from app import fake_data
from app import generator


def make_config(tmp_path, **overrides):
    working = tmp_path / "generator-working"
    landing = tmp_path / "landing"
    archive = tmp_path / "archive"
    logs = tmp_path / "logs"
    for directory in (working, landing, archive, logs):
        directory.mkdir()

    defaults = dict(
        log_level="INFO",
        data_root=str(tmp_path),
        generator_working_directory=str(working),
        landing_directory=str(landing),
        archive_directory=str(archive),
        logs_directory=str(logs),
        generation_interval_seconds=60,
        min_files_per_interval=1,
        max_files_per_interval=1,
        min_rows_per_file=0,
        max_rows_per_file=10000,
        marker_event_percentage=0,
        marker_min_fields_per_event=1,
        marker_max_fields_per_event=2,
        burst_file_count=100,
        control_port=8081,
        postgres_db="db",
        postgres_user="user",
        postgres_password="pw",
        postgres_host="host",
        postgres_port=5432,
        db_connect_retry_interval_seconds=5,
    )
    defaults.update(overrides)
    return config_module.Config(**defaults)


def read_csv_rows(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def test_row_count_within_configured_range(tmp_path):
    cfg = make_config(tmp_path)
    for expected_rows in (0, 1, 37, 500):
        csv_path = tmp_path / f"rows_{expected_rows}.csv"
        generator.generate_csv(str(csv_path), expected_rows, cfg)
        rows = read_csv_rows(csv_path)
        assert rows[0] == fake_data.CSV_HEADER
        assert len(rows) - 1 == expected_rows


def test_zero_row_csv_contains_header(tmp_path):
    cfg = make_config(tmp_path)
    csv_path = tmp_path / "empty.csv"
    generator.generate_csv(str(csv_path), 0, cfg)
    rows = read_csv_rows(csv_path)
    assert rows == [fake_data.CSV_HEADER]


def test_csv_quotes_values_with_special_characters(tmp_path, monkeypatch):
    tricky_full_sql = 'SELECT * FROM public.customers WHERE name = "O, Brien" AND note = \'has, comma\''
    tricky_row = [
        "2026-08-03T13:42:18.123456Z",
        "10.0.0.1",
        "db-server-001",
        "10.0.0.1",
        "10.0.0.2",
        "app-server-001",
        "PostgreSQL",
        "psql",
        "customer_db",
        "customer-api",
        "app_customer",
        "svc_customer",
        "user123>svc_customer>app_customer",
        "SELECT",
        "public.customers",
        tricky_full_sql,
    ]
    monkeypatch.setattr(fake_data, "build_row", lambda base_time: tricky_row)

    cfg = make_config(tmp_path)
    csv_path = tmp_path / "quoting.csv"
    generator.generate_csv(str(csv_path), 1, cfg)

    rows = read_csv_rows(csv_path)
    assert rows[1] == tricky_row
    assert rows[1][-1] == tricky_full_sql


def test_tgz_can_be_opened_and_contains_one_expected_member(tmp_path):
    cfg = make_config(tmp_path)
    csv_path = tmp_path / "events_test.csv"
    tgz_path = tmp_path / "events_test.tgz"
    generator.generate_csv(str(csv_path), 5, cfg)
    generator.build_archive(str(csv_path), str(tgz_path))

    with tarfile.open(tgz_path, "r:gz") as tar:
        names = tar.getnames()

    assert names == ["events_test.csv"]
    assert generator.validate_archive(str(tgz_path), "events_test.csv") is True


def test_validate_archive_rejects_wrong_member_name(tmp_path):
    cfg = make_config(tmp_path)
    csv_path = tmp_path / "events_test.csv"
    tgz_path = tmp_path / "events_test.tgz"
    generator.generate_csv(str(csv_path), 1, cfg)
    generator.build_archive(str(csv_path), str(tgz_path))

    assert generator.validate_archive(str(tgz_path), "wrong_name.csv") is False


def test_files_created_in_working_directory_before_move(tmp_path, monkeypatch):
    cfg = make_config(tmp_path, min_rows_per_file=1, max_rows_per_file=1)

    seen_in_working_dir = {}
    real_atomic_move = generator.atomic_move

    def spy_atomic_move(src_path, dest_directory):
        seen_in_working_dir["existed_before_move"] = os.path.exists(src_path)
        seen_in_working_dir["working_dir_at_move_time"] = os.path.dirname(src_path)
        return real_atomic_move(src_path, dest_directory)

    monkeypatch.setattr(generator, "atomic_move", spy_atomic_move)

    generator.process_single_file(cfg, 1)

    assert seen_in_working_dir["existed_before_move"] is True
    assert seen_in_working_dir["working_dir_at_move_time"] == cfg.generator_working_directory


def test_completed_archive_appears_in_archive_not_landing(tmp_path):
    cfg = make_config(tmp_path, min_rows_per_file=1, max_rows_per_file=1)

    generator.process_single_file(cfg, 1)

    archive_files = os.listdir(cfg.archive_directory)
    landing_files = os.listdir(cfg.landing_directory)
    working_files = os.listdir(cfg.generator_working_directory)

    assert len(archive_files) == 1
    assert archive_files[0].endswith(".tgz")
    assert landing_files == []
    assert working_files == []


def test_failed_archive_does_not_appear_in_archive(tmp_path, monkeypatch):
    cfg = make_config(tmp_path, min_rows_per_file=1, max_rows_per_file=1)
    monkeypatch.setattr(generator, "validate_archive", lambda path, member: False)

    generator.process_single_file(cfg, 1)

    assert os.listdir(cfg.archive_directory) == []
    assert os.listdir(cfg.landing_directory) == []

    remaining = os.listdir(cfg.generator_working_directory)
    assert any(name.endswith(".tgz.failed") for name in remaining)


def test_run_interval_creates_between_configured_bounds(tmp_path):
    cfg = make_config(
        tmp_path,
        min_files_per_interval=2,
        max_files_per_interval=4,
        min_rows_per_file=0,
        max_rows_per_file=10,
    )

    generator.run_interval(cfg)

    archive_files = os.listdir(cfg.archive_directory)
    assert 2 <= len(archive_files) <= 4
    for name in archive_files:
        assert name.endswith(".tgz")

    stems = {name[: -len(".tgz")] for name in archive_files}
    assert len(stems) == len(archive_files)


def test_run_burst_generates_the_requested_file_count(tmp_path):
    cfg = make_config(tmp_path, min_rows_per_file=0, max_rows_per_file=5, burst_file_count=100)

    result = generator.run_burst(cfg, file_count=7)

    assert result == {"requested": 7, "succeeded": 7, "failed": 0, "duration_ms": result["duration_ms"]}
    archive_files = os.listdir(cfg.archive_directory)
    assert len(archive_files) == 7


def test_run_burst_uses_configured_default_when_file_count_omitted(tmp_path):
    cfg = make_config(tmp_path, min_rows_per_file=0, max_rows_per_file=1, burst_file_count=5)

    result = generator.run_burst(cfg)

    assert result["requested"] == 5
    assert len(os.listdir(cfg.archive_directory)) == 5


def test_run_burst_raises_when_a_burst_is_already_in_progress(tmp_path):
    cfg = make_config(tmp_path)

    assert generator._burst_lock.acquire(blocking=False) is True
    try:
        with pytest.raises(generator.BurstAlreadyInProgress):
            generator.run_burst(cfg, file_count=1)
    finally:
        generator._burst_lock.release()

    # And a burst can run normally again once the lock is released.
    result = generator.run_burst(cfg, file_count=1)
    assert result["requested"] == 1


def test_run_burst_reports_failed_files_without_stopping(tmp_path, monkeypatch):
    cfg = make_config(tmp_path, min_rows_per_file=0, max_rows_per_file=1)

    call_count = {"n": 0}
    real_validate = generator.validate_archive

    def flaky_validate(path, member):
        call_count["n"] += 1
        if call_count["n"] % 2 == 0:
            return False
        return real_validate(path, member)

    monkeypatch.setattr(generator, "validate_archive", flaky_validate)

    result = generator.run_burst(cfg, file_count=4)

    assert result["requested"] == 4
    assert result["succeeded"] == 2
    assert result["failed"] == 2
    assert len(os.listdir(cfg.archive_directory)) == 2


def test_run_burst_still_applies_marker_logic(tmp_path):
    from app import fake_data as fake_data_module
    from app import markers

    cfg = make_config(
        tmp_path,
        min_rows_per_file=50,
        max_rows_per_file=50,
        marker_event_percentage=100,
        marker_min_fields_per_event=1,
        marker_max_fields_per_event=1,
    )

    result = generator.run_burst(cfg, file_count=2)
    assert result["succeeded"] == 2

    found_a_marker = False
    for name in os.listdir(cfg.archive_directory):
        tgz_path = os.path.join(cfg.archive_directory, name)
        extract_dir = tmp_path / f"extract_{name}"
        extract_dir.mkdir()
        with tarfile.open(tgz_path, "r:gz") as tar:
            tar.extractall(extract_dir, filter="data")
        for csv_name in os.listdir(extract_dir):
            for row in read_csv_rows(extract_dir / csv_name)[1:]:
                record = dict(zip(fake_data_module.CSV_HEADER, row))
                if record["db_user_name"] in markers.FISH_USERS:
                    found_a_marker = True

    assert found_a_marker
