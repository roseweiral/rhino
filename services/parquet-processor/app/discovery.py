import logging
import os
import time

from app.models import CsvCandidate

logger = logging.getLogger("parquet-processor.discovery")

# A CSV must be at least this old before being treated as a candidate. The
# collector writes each CSV with a single synchronous write() call while
# extracting, so in practice a listed file is already complete -- this is a
# small, cheap safety margin against claiming a file mid-write, without the
# cost of a second stat pass across every candidate on every poll.
MIN_FILE_AGE_SECONDS = 1


def count_rows_excluding_header(path: str) -> int:
    """Exact data-row count via a fast byte-level newline scan (no CSV
    parsing). Chosen over sampling/estimation so the hard 1,000,000 row cap
    can be enforced precisely."""
    line_count = 0
    last_char = b""
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            line_count += chunk.count(b"\n")
            last_char = chunk[-1:]
    if last_char and last_char != b"\n":
        line_count += 1  # final line with no trailing newline
    return max(0, line_count - 1)  # exclude the header line


def discover_candidates(processing_directory: str, repository, now: float = None) -> list:
    """Recursively finds CSVs under processing_directory that are eligible
    to be claimed: not too fresh, and not already claimed/processing/
    completed/failed according to the database."""
    now = time.time() if now is None else now
    candidates = []

    if not os.path.isdir(processing_directory):
        return candidates

    for stem in sorted(os.listdir(processing_directory)):
        stem_dir = os.path.join(processing_directory, stem)
        if not os.path.isdir(stem_dir):
            continue

        source_archive = f"{stem}.tgz"
        for filename in sorted(os.listdir(stem_dir)):
            if not filename.endswith(".csv"):
                continue
            path = os.path.join(stem_dir, filename)
            if not os.path.isfile(path):
                continue

            try:
                mtime = os.path.getmtime(path)
                size_bytes = os.path.getsize(path)
            except OSError:
                logger.exception("candidate_stat_failed path=%s", path)
                continue

            if now - mtime < MIN_FILE_AGE_SECONDS:
                continue

            if repository.is_source_claimed(source_archive, filename):
                continue

            candidates.append(
                CsvCandidate(
                    path=path,
                    source_archive=source_archive,
                    source_filename=filename,
                    stem=stem,
                    size_bytes=size_bytes,
                    row_count=count_rows_excluding_header(path),
                    waiting_since=mtime,
                )
            )

    return candidates
