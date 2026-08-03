import logging
import os
import signal
import sys
import threading
import time

from app import batch_formation, batch_processor, control_server, database, discovery, recovery
from app import config as config_module

logger = logging.getLogger("parquet-processor")

SERVICE_NAME = "parquet-processor"

_shutdown_requested = False


def _handle_signal(signum, frame):
    global _shutdown_requested
    _shutdown_requested = True


def _should_continue() -> bool:
    return not _shutdown_requested


def _interruptible_sleep(seconds: float) -> None:
    remaining = seconds
    step = 1.0
    while remaining > 0 and _should_continue():
        time.sleep(min(step, remaining))
        remaining -= step


def setup_logging(cfg: config_module.Config) -> None:
    logging.basicConfig(
        level=cfg.log_level,
        format="%(asctime)sZ %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True,
    )


def ensure_directories(cfg: config_module.Config) -> None:
    for directory in cfg.required_directories:
        os.makedirs(directory, exist_ok=True)


def poll_once(cfg: config_module.Config, repository) -> None:
    # Checked every cycle, not just at startup: a batch only becomes "stale"
    # once it's sat unfinished for longer than PARQUET_STALE_BATCH_MINUTES,
    # which can happen at any point while this service keeps running, not
    # only right after a restart. This is safe to call every cycle even
    # though it's a synchronous, single-instance loop: recovery only ever
    # runs between poll cycles, never while a batch is actively being
    # processed, so it can never interrupt live work.
    recovered_count = recovery.recover_stale_batches(cfg, repository)
    if recovered_count:
        logger.warning("recovery_completed batches_recovered=%s", recovered_count)

    candidates = discovery.discover_candidates(cfg.processing_directory, repository)

    if candidates:
        oldest_wait_seconds = int(time.time() - min(c.waiting_since for c in candidates))
        logger.info(
            "waiting_files_observed count=%s oldest_wait_seconds=%s", len(candidates), oldest_wait_seconds
        )

    decision = batch_formation.form_batch(candidates, cfg)
    if decision is None:
        return

    logger.info(
        "batch_trigger_met trigger=%s candidate_files=%s",
        decision.trigger,
        len(decision.candidates),
    )
    batch_processor.process_batch(cfg, repository, decision)


def main() -> None:
    cfg = config_module.from_env()
    setup_logging(cfg)

    logger.info("Parquet Processor Service starting...")
    ensure_directories(cfg)
    logger.info("Processing directory (source)   : %s", cfg.processing_directory)
    logger.info("Processed directory (collector)  : %s", cfg.processed_directory)
    logger.info("Failed directory                 : %s", cfg.failed_directory)
    logger.info("Data store working directory     : %s", cfg.data_store_working_directory)
    logger.info("Data store parquet directory     : %s", cfg.data_store_parquet_directory)
    logger.info("configuration %s", cfg.as_log_dict())

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        connection = database.connect_with_retry(cfg, should_continue=_should_continue)
    except RuntimeError:
        logger.info("Shutdown requested during database connection retry. Exiting.")
        return

    repository = database.ParquetRepository(connection)
    logger.info("database_connection_established")

    repository.ensure_service_control_row(SERVICE_NAME)
    running_event = threading.Event()
    if repository.get_desired_state(SERVICE_NAME) == "running":
        running_event.set()
    logger.info("worker_initial_state service=%s running=%s", SERVICE_NAME, running_event.is_set())

    control_server.start_server(
        host="0.0.0.0",
        port=cfg.control_port,
        service_name=SERVICE_NAME,
        health_check_fn=lambda: {"process": True, "database": repository.ping()},
        running_event=running_event,
        repository=repository,
    )

    logger.info("Parquet Processor Service ready. Starting poll loop.")

    while _should_continue():
        try:
            if running_event.is_set():
                poll_once(cfg, repository)
        except Exception:
            logger.exception("poll_cycle_error")
        _interruptible_sleep(cfg.poll_interval_seconds)

    logger.info("Parquet Processor Service stopping...")
    connection.close()


if __name__ == "__main__":
    main()
