import logging
import time

from app.models import (
    TRIGGER_MAX_FILES,
    TRIGGER_MAX_ROWS,
    TRIGGER_MAX_WAIT,
    TRIGGER_OVERSIZED_SOURCE,
    BatchDecision,
)

logger = logging.getLogger("parquet-processor.batch_formation")


def form_batch(candidates: list, config, now: float = None):
    """Decides whether a batch should start now, given the currently
    available (unclaimed, not-too-fresh) candidates. Returns a BatchDecision
    or None if no threshold has been met yet -- the caller should just keep
    polling in that case.

    Trigger priority, in order:
    1. oversized_source -- the single oldest candidate alone already exceeds
       max_rows_per_batch. Handled first and in isolation so an oversized
       file is never permanently blocked behind normal batch formation.
    2. max_files -- reached max_csv_files_per_batch while accumulating.
    3. max_rows -- reached max_rows_per_batch while accumulating.
    4. max_wait -- the oldest candidate has waited long enough, even though
       neither cap was reached; batch whatever was accumulated so far.

    The batch never deliberately exceeds either cap: a candidate that would
    push the running total over max_rows_per_batch is left for a later
    round rather than added.
    """
    if not candidates:
        return None

    now = time.time() if now is None else now
    ordered = sorted(candidates, key=lambda c: c.waiting_since)

    oldest_wait_seconds = now - ordered[0].waiting_since

    if ordered[0].row_count > config.max_rows_per_batch:
        logger.info(
            "oversized_source_detected filename=%s row_count=%s max_rows_per_batch=%s",
            ordered[0].source_filename,
            ordered[0].row_count,
            config.max_rows_per_batch,
        )
        return BatchDecision(candidates=[ordered[0]], trigger=TRIGGER_OVERSIZED_SOURCE)

    selected = []
    total_rows = 0
    for candidate in ordered:
        if len(selected) >= config.max_csv_files_per_batch:
            break
        if candidate.row_count > config.max_rows_per_batch:
            continue  # its own oversized batch in a later round; skip for now
        if total_rows + candidate.row_count > config.max_rows_per_batch:
            break

        selected.append(candidate)
        total_rows += candidate.row_count

        if len(selected) >= config.max_csv_files_per_batch:
            return BatchDecision(candidates=selected, trigger=TRIGGER_MAX_FILES)
        if total_rows >= config.max_rows_per_batch:
            return BatchDecision(candidates=selected, trigger=TRIGGER_MAX_ROWS)

    if selected and oldest_wait_seconds >= config.max_batch_wait_seconds:
        return BatchDecision(candidates=selected, trigger=TRIGGER_MAX_WAIT)

    return None
