import os
import time

from app.discovery import count_rows_excluding_header, discover_candidates
from tests.fakes import FakeParquetRepository


def _write_csv(path, data_rows, header="date_time,col\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(header)
        for row in data_rows:
            fh.write(row + "\n")


def test_count_rows_excludes_header(tmp_path):
    path = tmp_path / "events.csv"
    _write_csv(path, [f"2026-01-01,{i}" for i in range(10)])

    assert count_rows_excluding_header(str(path)) == 10


def test_count_rows_header_only_file_is_zero(tmp_path):
    path = tmp_path / "events.csv"
    _write_csv(path, [])

    assert count_rows_excluding_header(str(path)) == 0


def test_count_rows_handles_missing_trailing_newline(tmp_path):
    path = tmp_path / "events.csv"
    path.write_text("date_time,col\n2026-01-01,1\n2026-01-01,2")  # no trailing newline

    assert count_rows_excluding_header(str(path)) == 2


def test_discover_finds_csvs_under_stem_directories(tmp_path):
    processing_dir = tmp_path / "processing"
    _write_csv(processing_dir / "events_a" / "events_a.csv", ["r1"])
    _write_csv(processing_dir / "events_b" / "events_b.csv", ["r1", "r2"])

    # Age both files past the freshness guard.
    old_time = time.time() - 5
    for f in (processing_dir / "events_a" / "events_a.csv", processing_dir / "events_b" / "events_b.csv"):
        os.utime(f, (old_time, old_time))

    candidates = discover_candidates(str(processing_dir), FakeParquetRepository())

    names = {c.source_filename for c in candidates}
    assert names == {"events_a.csv", "events_b.csv"}
    by_name = {c.source_filename: c for c in candidates}
    assert by_name["events_a.csv"].source_archive == "events_a.tgz"
    assert by_name["events_a.csv"].row_count == 1
    assert by_name["events_b.csv"].row_count == 2


def test_discover_excludes_too_fresh_files(tmp_path):
    processing_dir = tmp_path / "processing"
    _write_csv(processing_dir / "events_c" / "events_c.csv", ["r1"])
    # File was just written -- mtime is "now", so it must be excluded.

    candidates = discover_candidates(str(processing_dir), FakeParquetRepository())

    assert candidates == []


def test_discover_excludes_already_claimed_files(tmp_path):
    processing_dir = tmp_path / "processing"
    path = processing_dir / "events_d" / "events_d.csv"
    _write_csv(path, ["r1"])
    old_time = time.time() - 5
    os.utime(path, (old_time, old_time))

    repo = FakeParquetRepository()
    repo.claim_source(1, None, "events_d.tgz", "events_d.csv", str(path), 100, 1)

    candidates = discover_candidates(str(processing_dir), repo)

    assert candidates == []


def test_discover_missing_processing_directory_returns_empty(tmp_path):
    candidates = discover_candidates(str(tmp_path / "does-not-exist"), FakeParquetRepository())
    assert candidates == []
