import csv
import logging
import os
import random
import tarfile
import time
from datetime import datetime, timezone

from app import fake_data

logger = logging.getLogger("file-intake.generator")


class GenerationError(Exception):
    pass


def generate_csv(csv_path: str, row_count: int) -> None:
    base_time = datetime.now(timezone.utc)
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(fake_data.CSV_HEADER)
        for _ in range(row_count):
            writer.writerow(fake_data.build_row(base_time))
        fh.flush()
        os.fsync(fh.fileno())


def build_archive(csv_path: str, tgz_path: str) -> None:
    arcname = os.path.basename(csv_path)
    with tarfile.open(tgz_path, "w:gz") as tar:
        tar.add(csv_path, arcname=arcname)


def validate_archive(tgz_path: str, expected_member: str) -> bool:
    try:
        with tarfile.open(tgz_path, "r:gz") as tar:
            names = tar.getnames()
    except tarfile.TarError:
        return False
    return names == [expected_member]


def atomic_move(src_path: str, dest_directory: str) -> str:
    dest_path = os.path.join(dest_directory, os.path.basename(src_path))
    os.replace(src_path, dest_path)
    return dest_path


def _quarantine(path: str) -> None:
    if not os.path.exists(path):
        return
    failed_path = f"{path}.failed"
    try:
        os.replace(path, failed_path)
        logger.error("retained_failed_file path=%s", failed_path)
    except OSError:
        logger.exception("failed_to_retain_failed_file path=%s", path)


def process_single_file(config, index: int) -> None:
    start = time.monotonic()
    stem = fake_data.build_file_stem()
    csv_filename = f"{stem}.csv"
    tgz_filename = f"{stem}.tgz"
    csv_path = os.path.join(config.generator_working_directory, csv_filename)
    tgz_path = os.path.join(config.generator_working_directory, tgz_filename)

    logger.info("file_generation_started index=%s filename=%s", index, csv_filename)

    try:
        row_count = random.randint(config.min_rows_per_file, config.max_rows_per_file)

        generate_csv(csv_path, row_count)
        logger.info("csv_completed path=%s rows=%s", csv_path, row_count)

        build_archive(csv_path, tgz_path)
        logger.info("archive_completed path=%s", tgz_path)

        if not validate_archive(tgz_path, csv_filename):
            raise GenerationError(f"archive validation failed for {tgz_path}")

        size_bytes = os.path.getsize(tgz_path)
        dest_path = atomic_move(tgz_path, config.archive_directory)
        os.remove(csv_path)

        duration_ms = int((time.monotonic() - start) * 1000)
        logger.info(
            "event_file_created filename=%s rows=%s size_bytes=%s archive_path=%s duration_ms=%s",
            tgz_filename,
            row_count,
            size_bytes,
            dest_path,
            duration_ms,
        )
    except Exception:
        logger.exception("file_generation_failed filename=%s", csv_filename)
        _quarantine(tgz_path)
        _quarantine(csv_path)


def run_interval(config) -> None:
    logger.info("generation_interval_started")
    file_count = random.randint(config.min_files_per_interval, config.max_files_per_interval)
    logger.info("files_selected_for_interval count=%s", file_count)
    for index in range(1, file_count + 1):
        process_single_file(config, index)
    logger.info("generation_interval_completed files=%s", file_count)
