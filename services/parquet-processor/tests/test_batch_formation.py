from dataclasses import dataclass

from app.batch_formation import form_batch
from app.models import (
    TRIGGER_MAX_FILES,
    TRIGGER_MAX_ROWS,
    TRIGGER_MAX_WAIT,
    TRIGGER_OVERSIZED_SOURCE,
)


@dataclass
class FakeConfig:
    max_csv_files_per_batch: int = 100
    max_rows_per_batch: int = 1_000_000
    max_batch_wait_seconds: int = 600


def make_candidate(name, row_count, waiting_since):
    from app.models import CsvCandidate

    return CsvCandidate(
        path=f"/tmp/{name}.csv",
        source_archive=f"{name}.tgz",
        source_filename=f"{name}.csv",
        stem=name,
        size_bytes=row_count * 100,
        row_count=row_count,
        waiting_since=waiting_since,
    )


def test_no_batch_when_no_candidates():
    assert form_batch([], FakeConfig(), now=1000) is None


def test_no_batch_when_no_threshold_met():
    candidates = [make_candidate("a", 10, waiting_since=990)]  # 10s old, tiny
    decision = form_batch(candidates, FakeConfig(), now=1000)
    assert decision is None


def test_batch_starts_when_max_files_reached():
    cfg = FakeConfig(max_csv_files_per_batch=3, max_rows_per_batch=1_000_000, max_batch_wait_seconds=600)
    candidates = [make_candidate(f"f{i}", 10, waiting_since=999) for i in range(5)]

    decision = form_batch(candidates, cfg, now=1000)

    assert decision is not None
    assert decision.trigger == TRIGGER_MAX_FILES
    assert len(decision.candidates) == 3


def test_batch_starts_when_row_limit_reached():
    cfg = FakeConfig(max_csv_files_per_batch=100, max_rows_per_batch=25, max_batch_wait_seconds=600)
    candidates = [
        make_candidate("a", 15, waiting_since=999),
        make_candidate("b", 10, waiting_since=999),  # 15 + 10 = 25, exactly reaches the cap
        make_candidate("c", 10, waiting_since=999),
    ]

    decision = form_batch(candidates, cfg, now=1000)

    assert decision is not None
    assert decision.trigger == TRIGGER_MAX_ROWS
    assert sum(c.row_count for c in decision.candidates) == 25
    assert sum(c.row_count for c in decision.candidates) <= cfg.max_rows_per_batch


def test_batch_starts_when_oldest_has_waited_long_enough():
    cfg = FakeConfig(max_csv_files_per_batch=100, max_rows_per_batch=1_000_000, max_batch_wait_seconds=600)
    candidates = [make_candidate("a", 5, waiting_since=1000 - 600)]

    decision = form_batch(candidates, cfg, now=1000)

    assert decision is not None
    assert decision.trigger == TRIGGER_MAX_WAIT
    assert len(decision.candidates) == 1


def test_batch_never_exceeds_max_files():
    cfg = FakeConfig(max_csv_files_per_batch=100, max_rows_per_batch=1_000_000, max_batch_wait_seconds=600)
    candidates = [make_candidate(f"f{i}", 1, waiting_since=1000 - 600) for i in range(250)]

    decision = form_batch(candidates, cfg, now=1000)

    assert len(decision.candidates) <= 100


def test_batch_never_deliberately_exceeds_max_rows():
    cfg = FakeConfig(max_csv_files_per_batch=100, max_rows_per_batch=1000, max_batch_wait_seconds=600)
    candidates = [make_candidate(f"f{i}", 300, waiting_since=1000 - 600) for i in range(10)]

    decision = form_batch(candidates, cfg, now=1000)

    assert sum(c.row_count for c in decision.candidates) <= 1000


def test_oversized_single_csv_becomes_its_own_batch():
    cfg = FakeConfig(max_csv_files_per_batch=100, max_rows_per_batch=1000, max_batch_wait_seconds=600)
    oversized = make_candidate("huge", 5000, waiting_since=999)
    candidates = [oversized]

    decision = form_batch(candidates, cfg, now=1000)

    assert decision is not None
    assert decision.trigger == TRIGGER_OVERSIZED_SOURCE
    assert decision.candidates == [oversized]


def test_oversized_csv_is_prioritized_when_oldest():
    cfg = FakeConfig(max_csv_files_per_batch=100, max_rows_per_batch=1000, max_batch_wait_seconds=600)
    oversized = make_candidate("huge", 5000, waiting_since=900)  # oldest
    normal = make_candidate("small", 10, waiting_since=990)
    candidates = [normal, oversized]

    decision = form_batch(candidates, cfg, now=1000)

    assert decision.trigger == TRIGGER_OVERSIZED_SOURCE
    assert decision.candidates == [oversized]


def test_oversized_csv_not_oldest_does_not_block_normal_batch():
    cfg = FakeConfig(max_csv_files_per_batch=100, max_rows_per_batch=1000, max_batch_wait_seconds=600)
    normal_old = make_candidate("small", 10, waiting_since=1000 - 600)
    oversized_newer = make_candidate("huge", 5000, waiting_since=995)
    candidates = [normal_old, oversized_newer]

    decision = form_batch(candidates, cfg, now=1000)

    assert decision.trigger == TRIGGER_MAX_WAIT
    assert decision.candidates == [normal_old]
