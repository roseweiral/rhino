-- Tracks .tgz files identified by the collector service.
-- Additional numbered migration scripts can be added to this directory
-- later; postgres runs every *.sql file here, in filename order, on first
-- container start (when the data volume is empty).

CREATE TABLE IF NOT EXISTS ingested_files (
    id BIGSERIAL PRIMARY KEY,
    date_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    filename TEXT NOT NULL,
    identified_on_file_intake TIMESTAMPTZ NOT NULL,
    size_bytes BIGINT NOT NULL,
    confirmed_not_growing BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT ingested_files_filename_key UNIQUE (filename)
);
