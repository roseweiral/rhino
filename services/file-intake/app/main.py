import logging
import os
import signal
import sys
import threading
import time

from app import config as config_module
from app import control_server
from app import database
from app import generator

logger = logging.getLogger("file-intake")

SERVICE_NAME = "file-intake"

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
    handlers = [logging.StreamHandler(sys.stdout)]

    try:
        os.makedirs(cfg.logs_directory, exist_ok=True)
        handlers.append(logging.FileHandler(os.path.join(cfg.logs_directory, "file-intake.log")))
    except OSError:
        pass

    logging.basicConfig(
        level=cfg.log_level,
        format="%(asctime)sZ %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        handlers=handlers,
        force=True,
    )


def ensure_directories(cfg: config_module.Config) -> None:
    for directory in cfg.required_directories:
        os.makedirs(directory, exist_ok=True)


def main() -> None:
    cfg = config_module.from_env()
    setup_logging(cfg)

    logger.info("File Intake Service starting...")
    ensure_directories(cfg)
    logger.info("Landing directory : %s", cfg.landing_directory)
    logger.info("Archive directory : %s", cfg.archive_directory)
    logger.info("Logs directory    : %s", cfg.logs_directory)
    logger.info("Generator working directory : %s", cfg.generator_working_directory)
    logger.info("configuration %s", cfg.as_log_dict())

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        connection = database.connect_with_retry(cfg, should_continue=_should_continue)
    except RuntimeError:
        logger.info("Shutdown requested during database connection retry. Exiting.")
        return

    repository = database.ControlRepository(connection)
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
        burst_fn=lambda: generator.run_burst(cfg),
    )

    logger.info("File Intake Service ready. Starting generator loop.")

    while _should_continue():
        interval_start = time.monotonic()
        if running_event.is_set():
            generator.run_interval(cfg)
        elapsed = time.monotonic() - interval_start
        sleep_for = max(0.0, cfg.generation_interval_seconds - elapsed)
        _interruptible_sleep(sleep_for)

    logger.info("File Intake Service stopping...")
    connection.close()


if __name__ == "__main__":
    main()
