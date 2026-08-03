import logging
import os

import pyarrow as pa
import pyarrow.parquet as pq

from app.parquet_schema import PARQUET_SCHEMA, ROW_GROUP_SIZE

logger = logging.getLogger("parquet-processor.parquet_writer")


class PartitionOutput:
    def __init__(self, partition_key, filename, partial_path, row_count, size_bytes):
        self.partition_key = partition_key  # (year, month, day, hour)
        self.filename = filename
        self.partial_path = partial_path
        self.row_count = row_count
        self.size_bytes = size_bytes


class BatchWriter:
    """Buffers rows per event-hour partition and flushes each partition to a
    sequence-numbered `.parquet.partial` file under the batch's working
    directory once its estimated size approaches the target, or when
    finalize() is called at the end of the batch.

    Memory bound: at most one in-progress table per *active* partition is
    held in memory at a time, and each is flushed once it reaches roughly
    target_size_bytes (default 128MB uncompressed-estimate) -- rows are
    never buffered for the whole batch at once. Callers should invoke
    maybe_flush() periodically (e.g. after each bounded chunk of source rows
    read) rather than only at the end, so a single very active partition
    doesn't grow unbounded across an entire 1,000,000-row batch.

    Partitions are never mixed within one file: each PartitionOutput belongs
    to exactly one (year, month, day, hour) key.
    """

    def __init__(self, working_dir: str, batch_id: str, target_size_bytes: int, compression: str):
        self.working_dir = working_dir
        self.batch_id = batch_id
        self.target_size_bytes = target_size_bytes
        self.compression = compression
        self._buffers = {}  # partition_key -> list[dict]
        self._sequence_counters = {}  # partition_key -> int
        self.outputs = []  # list[PartitionOutput]

    def add_row(self, row: dict) -> None:
        partition_key = (row["event_date"].year, row["event_date"].month, row["event_date"].day, row["event_hour"])
        self._buffers.setdefault(partition_key, []).append(row)

    def maybe_flush(self, force: bool = False) -> None:
        for partition_key, rows in list(self._buffers.items()):
            if not rows:
                continue

            if force:
                self._flush_partition(partition_key, rows)
                self._buffers[partition_key] = []
                continue

            table = pa.Table.from_pylist(rows, schema=PARQUET_SCHEMA)
            if table.nbytes >= self.target_size_bytes:
                self._write_partition_table(partition_key, table)
                self._buffers[partition_key] = []

    def _flush_partition(self, partition_key, rows) -> None:
        table = pa.Table.from_pylist(rows, schema=PARQUET_SCHEMA)
        self._write_partition_table(partition_key, table)

    def _write_partition_table(self, partition_key, table: pa.Table) -> None:
        year, month, day, hour = partition_key
        sequence = self._sequence_counters.get(partition_key, 0) + 1
        self._sequence_counters[partition_key] = sequence

        partition_dir = os.path.join(
            self.working_dir,
            f"year={year:04d}",
            f"month={month:02d}",
            f"day={day:02d}",
            f"hour={hour:02d}",
        )
        os.makedirs(partition_dir, exist_ok=True)

        filename = f"part-{self.batch_id}-{sequence:04d}.parquet"
        partial_path = os.path.join(partition_dir, f"{filename}.partial")

        pq.write_table(table, partial_path, compression=self.compression, row_group_size=ROW_GROUP_SIZE)
        size_bytes = os.path.getsize(partial_path)

        logger.info(
            "temporary_parquet_file_created path=%s rows=%s size_bytes=%s partition=year=%04d/month=%02d/day=%02d/hour=%02d",
            partial_path,
            table.num_rows,
            size_bytes,
            year,
            month,
            day,
            hour,
        )

        self.outputs.append(
            PartitionOutput(
                partition_key=partition_key,
                filename=filename,
                partial_path=partial_path,
                row_count=table.num_rows,
                size_bytes=size_bytes,
            )
        )

    def finalize(self) -> list:
        """Flushes every remaining non-empty buffer, however small, and
        returns the full list of PartitionOutput produced by this writer."""
        self.maybe_flush(force=True)
        return self.outputs


def validate_parquet_file(path: str, expected_row_count: int) -> None:
    """Opens path and confirms its row count matches expected_row_count.
    Raises ValueError on any problem. Used before a temporary file is ever
    considered for atomic promotion into final storage."""
    parquet_file = pq.ParquetFile(path)
    actual_row_count = parquet_file.metadata.num_rows
    if actual_row_count != expected_row_count:
        raise ValueError(
            f"row count mismatch for {path}: expected {expected_row_count}, got {actual_row_count}"
        )
