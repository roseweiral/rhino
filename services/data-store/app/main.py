import logging
import os
import signal
import sys
import time
import uuid

from app import config
from app import control_server

logger = logging.getLogger("data-store")

SERVICE_NAME = "data-store"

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


def setup_logging(log_level: str) -> None:
    logging.basicConfig(
        level=log_level,
        format="%(asctime)sZ %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True,
    )


def ensure_directories(root: str):
    working = os.path.join(root, "working")
    parquet = os.path.join(root, "parquet")
    failed = os.path.join(root, "failed")
    for directory in (working, parquet, failed):
        os.makedirs(directory, exist_ok=True)
    return working, parquet, failed


def validate_writable(directory: str) -> None:
    probe_path = os.path.join(directory, f".write-check-{uuid.uuid4().hex}")
    with open(probe_path, "w") as fh:
        fh.write("ok")
    os.remove(probe_path)


def is_writable(directory: str) -> bool:
    try:
        validate_writable(directory)
        return True
    except OSError:
        return False


def main() -> None:
    cfg = config.from_env()
    setup_logging(cfg.log_level)

    logger.info("Data Store Service starting...")
    working, parquet, failed = ensure_directories(cfg.data_store_root)
    logger.info("Working directory : %s", working)
    logger.info("Parquet directory : %s", parquet)
    logger.info("Failed directory  : %s", failed)

    for directory in (working, parquet, failed):
        validate_writable(directory)
    logger.info("data_store_ready root=%s", cfg.data_store_root)
    logger.info(
        "event_query_engine_ready parquet_query_path=%s max_range_days=%s "
        "default_page_size=%s max_page_size=%s timeout_seconds=%s",
        cfg.parquet_query_path,
        cfg.event_query_max_range_days,
        cfg.event_query_default_page_size,
        cfg.event_query_max_page_size,
        cfg.event_query_timeout_seconds,
    )

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    control_server.start_server(
        host="0.0.0.0",
        port=cfg.control_port,
        service_name=SERVICE_NAME,
        health_check_fn=lambda: {
            "process": True,
            "working_writable": is_writable(working),
            "parquet_writable": is_writable(parquet),
            "failed_writable": is_writable(failed),
        },
        event_query_config=cfg,
    )

    while _should_continue():
        _interruptible_sleep(5)

    logger.info("Data Store Service stopping...")


if __name__ == "__main__":
    main()
