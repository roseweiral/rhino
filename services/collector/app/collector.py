import logging
import os
import time
from datetime import datetime, timezone

from app import archive
from app import retention
from app.models import CandidateState

logger = logging.getLogger("collector")


def _stem(filename: str) -> str:
    return filename[: -len(".tgz")] if filename.endswith(".tgz") else filename


class Collector:
    def __init__(self, config, repository, monotonic=time.monotonic):
        self.config = config
        self.repository = repository
        self._monotonic = monotonic
        # filename -> CandidateState, only for files not yet confirmed_not_growing.
        # Lost on restart by design: a fresh full stability period is required
        # after any restart before a file can be (re)confirmed stable.
        self.candidates = {}

    # -- source directory scanning -------------------------------------------------

    def scan_source_files(self):
        try:
            names = os.listdir(self.config.source_archive_directory)
        except OSError:
            logger.exception("source_directory_unreadable path=%s", self.config.source_archive_directory)
            return []

        return sorted(
            name
            for name in names
            if name.endswith(".tgz")
            and os.path.isfile(os.path.join(self.config.source_archive_directory, name))
        )

    # -- stage 1: identification -----------------------------------------------------

    def identify_new_file(self, filename: str) -> None:
        source_path = os.path.join(self.config.source_archive_directory, filename)
        try:
            size_bytes = os.path.getsize(source_path)
        except OSError:
            logger.exception("file_stat_failed filename=%s", filename)
            return

        identified_on = datetime.now(timezone.utc)
        inserted = self.repository.insert_identified_file(
            filename=filename, size_bytes=size_bytes, identified_on=identified_on
        )
        if not inserted:
            # Another poll cycle (or process) already recorded it; nothing to do.
            return

        self.candidates[filename] = CandidateState(last_size=size_bytes, last_checked_monotonic=self._monotonic())
        # The stability clock starts immediately (see candidates[] above),
        # so "the stability check begins" happens right here, not on some
        # later poll -- there is no in-between "identified but not yet
        # being watched" window in this implementation.
        self.repository.mark_stability_check_started(filename)
        logger.info(
            "file_identified filename=%s size_bytes=%s source=%s",
            filename,
            size_bytes,
            source_path,
        )

    # -- stage 2: stability check -----------------------------------------------------

    def check_stability(self, filename: str, record) -> None:
        source_path = os.path.join(self.config.source_archive_directory, filename)
        try:
            current_size = os.path.getsize(source_path)
        except OSError:
            logger.warning("stability_check_source_missing filename=%s", filename)
            self.candidates.pop(filename, None)
            return

        candidate = self.candidates.get(filename)
        if candidate is None:
            # First observation this run (fresh start or restart). Start the
            # stability clock now rather than trusting a size recorded before
            # a possible restart.
            self.candidates[filename] = CandidateState(
                last_size=current_size, last_checked_monotonic=self._monotonic()
            )
            if current_size != record.size_bytes:
                self.repository.update_size(filename, current_size)
            logger.info("stability_check_started filename=%s size_bytes=%s", filename, current_size)
            return

        elapsed = self._monotonic() - candidate.last_checked_monotonic
        if elapsed < self.config.stability_wait_seconds:
            return

        if current_size == candidate.last_size:
            self.repository.mark_stable(filename, current_size)
            self.candidates.pop(filename, None)
            logger.info("file_confirmed_stable filename=%s size_bytes=%s", filename, current_size)
        else:
            logger.info(
                "file_size_changed filename=%s previous_size_bytes=%s new_size_bytes=%s",
                filename,
                candidate.last_size,
                current_size,
            )
            self.repository.update_size(filename, current_size)
            self.candidates[filename] = CandidateState(
                last_size=current_size, last_checked_monotonic=self._monotonic()
            )

    # -- stage 3: copy to incoming -----------------------------------------------------

    def copy_to_incoming(self, filename: str):
        source_path = os.path.join(self.config.source_archive_directory, filename)
        incoming_path = os.path.join(self.config.incoming_directory, filename)
        processed_path = self._processed_path(filename)

        if os.path.exists(processed_path):
            return processed_path
        if os.path.exists(incoming_path):
            return incoming_path

        partial_path = incoming_path + ".partial"
        logger.info("copy_started filename=%s source=%s destination=%s", filename, source_path, incoming_path)

        try:
            source_size = os.path.getsize(source_path)
            with open(source_path, "rb") as src, open(partial_path, "wb") as dst:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                dst.flush()
                os.fsync(dst.fileno())

            copied_size = os.path.getsize(partial_path)
            if copied_size != source_size:
                raise IOError(f"copied size {copied_size} does not match source size {source_size}")

            os.replace(partial_path, incoming_path)
            logger.info(
                "copy_completed filename=%s size_bytes=%s destination=%s", filename, copied_size, incoming_path
            )
            return incoming_path
        except Exception:
            logger.exception("copy_failed filename=%s", filename)
            if os.path.exists(partial_path):
                try:
                    os.remove(partial_path)
                except OSError:
                    logger.exception("copy_cleanup_failed filename=%s", filename)
            return None

    # -- stage 4 & 5: validate, extract, move to processed ------------------------------

    def validate_extract_and_move(self, filename: str) -> None:
        incoming_path = os.path.join(self.config.incoming_directory, filename)
        processed_path = self._processed_path(filename)

        if os.path.exists(processed_path):
            return
        if not os.path.exists(incoming_path):
            return

        processing_dir = os.path.join(self.config.processing_directory, _stem(filename))
        already_extracted = os.path.isdir(processing_dir) and len(os.listdir(processing_dir)) > 0

        if not already_extracted:
            result = archive.validate_tgz(incoming_path, dest_dir=processing_dir)
            logger.info(
                "archive_validation_result filename=%s valid=%s reason=%s",
                filename,
                result.is_valid,
                result.reason,
            )
            if not result.is_valid:
                # Deterministic, content-based failure: the same bytes will
                # fail the same check again on every future poll, so this is
                # terminal rather than something worth retrying forever. The
                # file is left exactly where it is (incoming/) for manual
                # investigation -- process_file() will skip it from now on.
                logger.error("archive_validation_failed filename=%s reason=%s", filename, result.reason)
                self.repository.mark_collection_failed(filename, result.reason)
                return

            logger.info("extraction_started filename=%s destination=%s", filename, processing_dir)
            start = self._monotonic()
            try:
                extracted = archive.safe_extract(incoming_path, processing_dir)
            except Exception as exc:
                logger.exception("extraction_failed filename=%s", filename)
                self.repository.mark_collection_failed(filename, str(exc))
                return
            duration_ms = int((self._monotonic() - start) * 1000)
            logger.info(
                "extraction_completed filename=%s extracted_files=%s count=%s duration_ms=%s",
                filename,
                extracted,
                len(extracted),
                duration_ms,
            )
            csv_size_bytes = sum(
                os.path.getsize(os.path.join(processing_dir, name)) for name in extracted
            )
            self.repository.mark_collected(filename, csv_size_bytes, datetime.now(timezone.utc))

        os.makedirs(os.path.dirname(processed_path), exist_ok=True)
        os.replace(incoming_path, processed_path)
        logger.info("archive_moved_to_processed filename=%s destination=%s", filename, processed_path)

    # -- orchestration -----------------------------------------------------------------

    def process_file(self, filename: str) -> None:
        record = self.repository.get_file_record(filename)

        if record is None:
            self.identify_new_file(filename)
            return

        if record.lifecycle_status == "failed":
            # Terminal state -- collection permanently failed for this file
            # (see validate_extract_and_move). Never retried automatically;
            # left in place for manual investigation.
            return

        if not record.confirmed_not_growing:
            self.check_stability(filename, record)
            return

        if self._already_fully_handled(filename):
            # Extraction already happened at some point in the past. Its
            # processed/ copy may since have been removed by retention, and
            # its archive/ original may since have been removed by archive
            # retention too, but that's a completed lifecycle, not a reason
            # to copy/extract the source again.
            return

        incoming_path = self.copy_to_incoming(filename)
        if incoming_path is None:
            return

        self.validate_extract_and_move(filename)

    def _already_fully_handled(self, filename: str) -> bool:
        processing_dir = os.path.join(self.config.processing_directory, _stem(filename))
        return os.path.isdir(processing_dir) and len(os.listdir(processing_dir)) > 0

    def _processed_path(self, filename: str) -> str:
        # events_X.tgz -> processed/events_X/events_X.tgz, so a later stage
        # (the parquet processor) can place events_X.csv beside it.
        return os.path.join(self.config.processed_directory, _stem(filename), filename)

    def run_retention(self) -> None:
        retention.delete_old_processed_files(
            self.config.processed_directory, self.config.retention_hours, self.repository
        )
        retention.delete_old_archive_files(
            self.config.source_archive_directory, self.config.retention_hours, self.repository
        )

    def poll_once(self) -> None:
        for filename in self.scan_source_files():
            try:
                self.process_file(filename)
            except Exception:
                logger.exception("file_processing_error filename=%s", filename)

        self.run_retention()
