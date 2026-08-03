-- Tracks batched CSV-to-Parquet processing. PostgreSQL stores processing
-- metadata only -- individual event rows live in Parquet, never here.

CREATE TABLE IF NOT EXISTS parquet_batches (
    id BIGSERIAL PRIMARY KEY,
    batch_id TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processing_started_at TIMESTAMPTZ,
    processing_completed_at TIMESTAMPTZ,
    batch_status TEXT NOT NULL,
    trigger TEXT,
    source_file_count INTEGER NOT NULL DEFAULT 0,
    source_row_count BIGINT NOT NULL DEFAULT 0,
    parquet_row_count BIGINT NOT NULL DEFAULT 0,
    parquet_file_count INTEGER NOT NULL DEFAULT 0,
    schema_version INTEGER NOT NULL,
    error_message TEXT,
    CONSTRAINT parquet_batch_status_check
        CHECK (
            batch_status IN (
                'forming',
                'ready',
                'processing',
                'completed',
                'failed'
            )
        )
);

CREATE TABLE IF NOT EXISTS parquet_batch_sources (
    id BIGSERIAL PRIMARY KEY,
    parquet_batch_id BIGINT NOT NULL
        REFERENCES parquet_batches(id),
    ingested_file_id BIGINT
        REFERENCES ingested_files(id),
    source_archive TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    source_path TEXT NOT NULL,
    source_size_bytes BIGINT,
    source_row_count BIGINT,
    processing_status TEXT NOT NULL,
    error_row_number BIGINT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    UNIQUE (source_archive, source_filename),
    CONSTRAINT parquet_source_status_check
        CHECK (
            processing_status IN (
                'claimed',
                'processing',
                'completed',
                'failed'
            )
        )
);

CREATE TABLE IF NOT EXISTS parquet_batch_outputs (
    id BIGSERIAL PRIMARY KEY,
    parquet_batch_id BIGINT NOT NULL
        REFERENCES parquet_batches(id),
    partition_year INTEGER NOT NULL,
    partition_month INTEGER NOT NULL,
    partition_day INTEGER NOT NULL,
    partition_hour INTEGER NOT NULL,
    parquet_path TEXT NOT NULL UNIQUE,
    row_count BIGINT NOT NULL,
    size_bytes BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_parquet_batch_sources_batch_id
    ON parquet_batch_sources (parquet_batch_id);

CREATE INDEX IF NOT EXISTS idx_parquet_batch_outputs_batch_id
    ON parquet_batch_outputs (parquet_batch_id);
