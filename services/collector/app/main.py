import logging
import os
import signal
import sys
import threading
import time

from app import config as config_module
from app import control_server
from app import database
from app.collector import Collector

logger = logging.getLogger("collector")

SERVICE_NAME = "collector"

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


def main() -> None:
    cfg = config_module.from_env()
    setup_logging(cfg)

    logger.info("Collector Service starting...")
    ensure_directories(cfg)
    logger.info("Monitored source directory : %s", cfg.source_archive_directory)
    logger.info("Incoming directory         : %s", cfg.incoming_directory)
    logger.info("Processing directory       : %s", cfg.processing_directory)
    logger.info("Processed directory        : %s", cfg.processed_directory)
    logger.info("configuration %s", cfg.as_log_dict())

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        connection = database.connect_with_retry(cfg, should_continue=_should_continue)
    except RuntimeError:
        logger.info("Shutdown requested during database connection retry. Exiting.")
        return

    repository = database.PostgresFileRepository(connection)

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
        stats_provider=repository.get_pipeline_statistics,
    )

    collector = Collector(cfg, repository)

    logger.info("Collector Service ready. Starting poll loop.")

    while _should_continue():
        if running_event.is_set():
            collector.poll_once()
        _interruptible_sleep(cfg.poll_interval_seconds)

    logger.info("Collector Service stopping...")
    connection.close()


if __name__ == "__main__":
    main()
