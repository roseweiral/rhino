import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    log_level: str

    processing_directory: str
    processed_directory: str
    failed_directory: str

    data_store_root: str
    data_store_working_directory: str
    data_store_parquet_directory: str
    data_store_failed_directory: str

    max_csv_files_per_batch: int
    max_rows_per_batch: int
    max_batch_wait_seconds: int
    target_parquet_file_size_mb: int

    poll_interval_seconds: int
    compression: str
    schema_version: int
    stale_batch_minutes: int

    control_port: int

    postgres_db: str
    postgres_user: str
    postgres_password: str
    postgres_host: str
    postgres_port: int
    db_connect_retry_interval_seconds: int

    @property
    def required_directories(self):
        return (
            self.failed_directory,
            self.data_store_working_directory,
            self.data_store_parquet_directory,
            self.data_store_failed_directory,
        )

    def as_log_dict(self):
        return {
            "log_level": self.log_level,
            "processing_directory": self.processing_directory,
            "processed_directory": self.processed_directory,
            "failed_directory": self.failed_directory,
            "data_store_working_directory": self.data_store_working_directory,
            "data_store_parquet_directory": self.data_store_parquet_directory,
            "data_store_failed_directory": self.data_store_failed_directory,
            "max_csv_files_per_batch": self.max_csv_files_per_batch,
            "max_rows_per_batch": self.max_rows_per_batch,
            "max_batch_wait_seconds": self.max_batch_wait_seconds,
            "target_parquet_file_size_mb": self.target_parquet_file_size_mb,
            "poll_interval_seconds": self.poll_interval_seconds,
            "compression": self.compression,
            "schema_version": self.schema_version,
            "stale_batch_minutes": self.stale_batch_minutes,
            "control_port": self.control_port,
            "postgres_db": self.postgres_db,
            "postgres_user": self.postgres_user,
            "postgres_host": self.postgres_host,
            "postgres_port": self.postgres_port,
        }


def from_env(env=None) -> Config:
    env = os.environ if env is None else env

    data_store_root = env.get("DATA_STORE_ROOT", "/data-store")

    return Config(
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
        processing_directory=env.get("PROCESSING_DIRECTORY", "/collector-data/processing"),
        processed_directory=env.get("PROCESSED_DIRECTORY", "/collector-data/processed"),
        failed_directory=env.get("FAILED_DIRECTORY", "/collector-data/failed"),
        data_store_root=data_store_root,
        data_store_working_directory=env.get(
            "DATA_STORE_WORKING_DIRECTORY", os.path.join(data_store_root, "working")
        ),
        data_store_parquet_directory=env.get(
            "DATA_STORE_PARQUET_DIRECTORY", os.path.join(data_store_root, "parquet")
        ),
        data_store_failed_directory=env.get(
            "DATA_STORE_FAILED_DIRECTORY", os.path.join(data_store_root, "failed")
        ),
        max_csv_files_per_batch=int(env.get("MAX_CSV_FILES_PER_BATCH", 100)),
        max_rows_per_batch=int(env.get("MAX_ROWS_PER_BATCH", 1_000_000)),
        max_batch_wait_seconds=int(env.get("MAX_BATCH_WAIT_SECONDS", 600)),
        target_parquet_file_size_mb=int(env.get("TARGET_PARQUET_FILE_SIZE_MB", 128)),
        poll_interval_seconds=int(env.get("PARQUET_PROCESSOR_POLL_INTERVAL_SECONDS", 5)),
        compression=env.get("PARQUET_COMPRESSION", "snappy"),
        schema_version=int(env.get("PARQUET_SCHEMA_VERSION", 1)),
        stale_batch_minutes=int(env.get("PARQUET_STALE_BATCH_MINUTES", 30)),
        control_port=int(env.get("PARQUET_PROCESSOR_CONTROL_PORT", 8083)),
        postgres_db=env.get("POSTGRES_DB", "event_processor"),
        postgres_user=env.get("POSTGRES_USER", "event_processor"),
        postgres_password=env.get("POSTGRES_PASSWORD", "change-me"),
        postgres_host=env.get("POSTGRES_HOST", "database"),
        postgres_port=int(env.get("POSTGRES_PORT", 5432)),
        db_connect_retry_interval_seconds=int(env.get("DB_CONNECT_RETRY_INTERVAL_SECONDS", 5)),
    )
