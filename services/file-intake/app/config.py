import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    log_level: str
    data_root: str
    generator_working_directory: str
    landing_directory: str
    archive_directory: str
    logs_directory: str
    generation_interval_seconds: int
    min_files_per_interval: int
    max_files_per_interval: int
    min_rows_per_file: int
    max_rows_per_file: int

    @property
    def required_directories(self):
        return (
            self.generator_working_directory,
            self.landing_directory,
            self.archive_directory,
            self.logs_directory,
        )

    def as_log_dict(self):
        return {
            "log_level": self.log_level,
            "data_root": self.data_root,
            "generator_working_directory": self.generator_working_directory,
            "landing_directory": self.landing_directory,
            "archive_directory": self.archive_directory,
            "logs_directory": self.logs_directory,
            "generation_interval_seconds": self.generation_interval_seconds,
            "min_files_per_interval": self.min_files_per_interval,
            "max_files_per_interval": self.max_files_per_interval,
            "min_rows_per_file": self.min_rows_per_file,
            "max_rows_per_file": self.max_rows_per_file,
        }


def from_env(env=None) -> Config:
    env = os.environ if env is None else env

    data_root = env.get("DATA_ROOT", "/data")

    return Config(
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
        data_root=data_root,
        generator_working_directory=env.get(
            "GENERATOR_WORKING_DIRECTORY", os.path.join(data_root, "generator-working")
        ),
        landing_directory=env.get("LANDING_DIRECTORY", os.path.join(data_root, "landing")),
        archive_directory=env.get("ARCHIVE_DIRECTORY", os.path.join(data_root, "archive")),
        logs_directory=env.get("LOGS_DIRECTORY", os.path.join(data_root, "logs")),
        generation_interval_seconds=int(env.get("GENERATION_INTERVAL_SECONDS", 60)),
        min_files_per_interval=int(env.get("MIN_FILES_PER_INTERVAL", 1)),
        max_files_per_interval=int(env.get("MAX_FILES_PER_INTERVAL", 10)),
        min_rows_per_file=int(env.get("MIN_ROWS_PER_FILE", 0)),
        max_rows_per_file=int(env.get("MAX_ROWS_PER_FILE", 10000)),
    )
