-- Signal column set by parquet-processor once a source file's batch has
-- been fully committed (Parquet outputs written+validated, DB updated, and
-- the CSV moved beside its .tgz). Collector's retention reads this column
-- so it never needs to know about the parquet_* tables.

ALTER TABLE ingested_files
    ADD COLUMN IF NOT EXISTS parquet_completed_at TIMESTAMPTZ;
