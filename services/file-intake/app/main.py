import logging
import os
import signal
import sys
import time

from app import config as config_module
from app import generator

logger = logging.getLogger("file-intake")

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

    logger.info("File Intake Service ready. Starting generator loop.")

    while _should_continue():
        interval_start = time.monotonic()
        generator.run_interval(cfg)
        elapsed = time.monotonic() - interval_start
        sleep_for = max(0.0, cfg.generation_interval_seconds - elapsed)
        _interruptible_sleep(sleep_for)

    logger.info("File Intake Service stopping...")


if __name__ == "__main__":
    main()
