-- Tracks further stages of a file's lifecycle beyond identification/stability.

ALTER TABLE ingested_files
    ADD COLUMN IF NOT EXISTS uncompressed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS deleted_from_processed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS deleted_from_archive_at TIMESTAMPTZ;
