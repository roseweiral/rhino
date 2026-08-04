-- Explicit lifecycle state for pipeline statistics. We deliberately do not
-- duplicate columns that already carry this information under a different
-- name: uncompressed_at (~ "extracted"), parquet_completed_at (~
-- "processed"), and deleted_from_processed_at (~ "retention_deleted") are
-- reused as-is. Only genuinely new state is added here:
--   lifecycle_status  -- explicit, not inferred from timestamps at query time
--   failure_message   -- collector-side and parquet-processor-side failures
--   csv_size_bytes    -- size of the extracted CSV; was never tracked before
--
-- retained_source_size_bytes (archive + csv) is intentionally NOT a stored
-- column -- it's cheap to compute at query time as size_bytes +
-- csv_size_bytes, and storing it separately would risk it drifting out of
-- sync with the two inputs it's derived from.

ALTER TABLE ingested_files
    ADD COLUMN IF NOT EXISTS lifecycle_status TEXT NOT NULL DEFAULT 'identified',
    ADD COLUMN IF NOT EXISTS failure_message TEXT,
    ADD COLUMN IF NOT EXISTS csv_size_bytes BIGINT;

ALTER TABLE ingested_files
    ADD CONSTRAINT ingested_files_lifecycle_status_check
        CHECK (
            lifecycle_status IN (
                'identified',
                'stability_check',
                'collected',
                'waiting_for_batch',
                'processing',
                'processed',
                'retention_deleted',
                'failed'
            )
        );

-- One-time backfill for any rows that existed before this migration ran,
-- inferring the best-known lifecycle_status from the existing timestamp
-- columns (most specific/latest state wins).
UPDATE ingested_files
SET lifecycle_status = CASE
    WHEN deleted_from_processed_at IS NOT NULL THEN 'retention_deleted'
    WHEN parquet_completed_at IS NOT NULL THEN 'processed'
    WHEN uncompressed_at IS NOT NULL THEN 'collected'
    WHEN confirmed_not_growing THEN 'stability_check'
    ELSE 'identified'
END
WHERE lifecycle_status = 'identified';
