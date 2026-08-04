import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    log_level: str

    data_store_root: str
    control_port: int

    parquet_query_path: str
    event_query_max_range_days: int
    event_query_default_page_size: int
    event_query_max_page_size: int
    event_query_timeout_seconds: float


ALLOWED_PAGE_SIZES = (50, 100, 250, 500)


def from_env(env=None) -> Config:
    env = os.environ if env is None else env

    return Config(
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
        data_store_root=env.get("DATA_STORE_ROOT", "/data-store"),
        control_port=int(env.get("DATA_STORE_CONTROL_PORT", 8084)),
        parquet_query_path=env.get("PARQUET_QUERY_PATH", "/data-store-query/parquet"),
        event_query_max_range_days=int(env.get("EVENT_QUERY_MAX_RANGE_DAYS", 31)),
        event_query_default_page_size=int(env.get("EVENT_QUERY_DEFAULT_PAGE_SIZE", 100)),
        event_query_max_page_size=int(env.get("EVENT_QUERY_MAX_PAGE_SIZE", 500)),
        event_query_timeout_seconds=float(env.get("EVENT_QUERY_TIMEOUT_SECONDS", 30)),
    )
