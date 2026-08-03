import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    log_level: str

    source_archive_directory: str

    collector_data_root: str
    incoming_directory: str
    processing_directory: str
    processed_directory: str

    poll_interval_seconds: int
    stability_wait_seconds: int
    retention_hours: float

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
            self.incoming_directory,
            self.processing_directory,
            self.processed_directory,
        )

    def as_log_dict(self):
        return {
            "log_level": self.log_level,
            "source_archive_directory": self.source_archive_directory,
            "collector_data_root": self.collector_data_root,
            "incoming_directory": self.incoming_directory,
            "processing_directory": self.processing_directory,
            "processed_directory": self.processed_directory,
            "poll_interval_seconds": self.poll_interval_seconds,
            "stability_wait_seconds": self.stability_wait_seconds,
            "retention_hours": self.retention_hours,
            "control_port": self.control_port,
            "postgres_db": self.postgres_db,
            "postgres_user": self.postgres_user,
            "postgres_host": self.postgres_host,
            "postgres_port": self.postgres_port,
            "db_connect_retry_interval_seconds": self.db_connect_retry_interval_seconds,
        }


def from_env(env=None) -> Config:
    env = os.environ if env is None else env

    collector_data_root = env.get("COLLECTOR_DATA_ROOT", "/collector-data")

    return Config(
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
        source_archive_directory=env.get("SOURCE_ARCHIVE_DIRECTORY", "/data/archive"),
        collector_data_root=collector_data_root,
        incoming_directory=env.get(
            "COLLECTOR_INCOMING_DIRECTORY", os.path.join(collector_data_root, "incoming")
        ),
        processing_directory=env.get(
            "COLLECTOR_PROCESSING_DIRECTORY", os.path.join(collector_data_root, "processing")
        ),
        processed_directory=env.get(
            "COLLECTOR_PROCESSED_DIRECTORY", os.path.join(collector_data_root, "processed")
        ),
        poll_interval_seconds=int(env.get("COLLECTOR_POLL_INTERVAL_SECONDS", 5)),
        stability_wait_seconds=int(env.get("FILE_STABILITY_WAIT_SECONDS", 60)),
        retention_hours=float(env.get("PROCESSED_RETENTION_HOURS", 4)),
        control_port=int(env.get("COLLECTOR_CONTROL_PORT", 8082)),
        postgres_db=env.get("POSTGRES_DB", "event_processor"),
        postgres_user=env.get("POSTGRES_USER", "event_processor"),
        postgres_password=env.get("POSTGRES_PASSWORD", "change-me"),
        postgres_host=env.get("POSTGRES_HOST", "database"),
        postgres_port=int(env.get("POSTGRES_PORT", 5432)),
        db_connect_retry_interval_seconds=int(env.get("DB_CONNECT_RETRY_INTERVAL_SECONDS", 5)),
    )
