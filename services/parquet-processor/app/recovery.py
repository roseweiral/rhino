import logging
import os
import shutil
from datetime import datetime, timezone

from app.models import STATUS_FORMING, STATUS_PROCESSING, STATUS_READY

logger = logging.getLogger("parquet-processor.recovery")

STALE_STATUSES = (STATUS_FORMING, STATUS_READY, STATUS_PROCESSING)


def recover_stale_batches(config, repository, now=None) -> int:
    """Recovery policy, run once at startup: any batch not already
    'completed' is rolled back -- marked 'failed', all its claimed sources
    released (deleted from parquet_batch_sources, making them immediately
    reclaimable), and its working directory discarded.

    Why always roll back rather than attempt to resume: process_batch()
    never writes to final storage (data_store_parquet_directory) or marks
    anything 'completed' in the database until the *entire* batch -- every
    claimed source, every partition output -- has been fully validated. So
    a batch found in 'forming'/'ready'/'processing' at startup was
    interrupted (crash, restart, kill) before that single commit point,
    meaning nothing of its output can have been trusted as final yet in the
    overwhelming majority of cases. Rolling back is therefore safe and
    simple: the working directory only ever holds temporary artifacts, so
    deleting it never touches anything already promoted to final storage.

    Known edge case, accepted deliberately: on a crash that lands in the
    narrow window *during* the final commit loop (after some partition
    files were already atomically moved into final storage and recorded in
    parquet_batch_outputs, but before the whole batch reached 'completed'),
    those already-committed files are left exactly where they are -- they
    are valid, self-contained Parquet data and are never deleted or
    silently overwritten by recovery, even though the batch's own row ends
    up marked 'failed'. Recovery still releases that batch's sources, so a
    later batch will reprocess them. Because event_id is a deterministic
    hash of stable source fields (not batch_id), any resulting duplicate
    rows carry an identical event_id to the ones already committed and are
    trivially de-duplicable by a downstream consumer. This trade-off keeps
    recovery simple and never risks corrupting or losing already-committed
    data, at the cost of a small, detectable chance of duplicate rows after
    a crash that happens in that narrow mid-commit window.

    A batch only counts as "stale" once it has sat in a non-completed
    status for longer than PARQUET_STALE_BATCH_MINUTES. This is a single-
    instance service today, so recovery running once at startup (before the
    poll loop begins) means nothing else could genuinely still be working
    on a batch found here -- but honoring the configured threshold keeps
    the policy correct if this were ever run with more than one instance,
    and gives the value in config.stale_batch_minutes real meaning rather
    than being accepted-but-ignored.
    """
    now = now or datetime.now(timezone.utc)
    threshold_seconds = config.stale_batch_minutes * 60

    batches = [
        batch
        for batch in repository.list_batches_in_status(STALE_STATUSES)
        if (now - (batch.processing_started_at or batch.created_at)).total_seconds() >= threshold_seconds
    ]

    for batch in batches:
        logger.warning("stale_batch_found batch_id=%s status=%s", batch.batch_id, batch.batch_status)

        for source in repository.list_sources_for_batch(batch.id):
            repository.release_source(source.id)
            logger.info(
                "recovery_source_released batch_id=%s filename=%s", batch.batch_id, source.source_filename
            )

        working_dir = os.path.join(config.data_store_working_directory, batch.batch_id)
        if os.path.isdir(working_dir):
            shutil.rmtree(working_dir, ignore_errors=True)
            logger.info("recovery_working_dir_removed batch_id=%s path=%s", batch.batch_id, working_dir)

        repository.mark_batch_failed(batch.id, "recovered as failed on restart (stale batch)", now)
        logger.warning("recovery_batch_marked_failed batch_id=%s", batch.batch_id)

    return len(batches)
