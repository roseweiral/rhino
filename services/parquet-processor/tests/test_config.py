from app import config as config_module


def test_defaults_match_spec():
    cfg = config_module.from_env(env={})

    assert cfg.max_csv_files_per_batch == 100
    assert cfg.max_rows_per_batch == 1_000_000
    assert cfg.max_batch_wait_seconds == 600
    assert cfg.target_parquet_file_size_mb == 128
    assert cfg.poll_interval_seconds == 5
    assert cfg.compression == "snappy"
    assert cfg.schema_version == 1
    assert cfg.stale_batch_minutes == 30
    assert cfg.control_port == 8083
    assert cfg.processing_directory == "/collector-data/processing"
    assert cfg.processed_directory == "/collector-data/processed"
    assert cfg.failed_directory == "/collector-data/failed"
    assert cfg.data_store_working_directory == "/data-store/working"
    assert cfg.data_store_parquet_directory == "/data-store/parquet"
    assert cfg.data_store_failed_directory == "/data-store/failed"


def test_env_vars_are_honoured():
    env = {
        "MAX_CSV_FILES_PER_BATCH": "10",
        "MAX_ROWS_PER_BATCH": "5000",
        "MAX_BATCH_WAIT_SECONDS": "30",
        "TARGET_PARQUET_FILE_SIZE_MB": "64",
        "PARQUET_PROCESSOR_POLL_INTERVAL_SECONDS": "2",
        "PARQUET_COMPRESSION": "gzip",
        "PARQUET_SCHEMA_VERSION": "2",
        "PARQUET_STALE_BATCH_MINUTES": "5",
        "PARQUET_PROCESSOR_CONTROL_PORT": "9090",
        "PROCESSING_DIRECTORY": "/tmp/processing",
        "PROCESSED_DIRECTORY": "/tmp/processed",
        "FAILED_DIRECTORY": "/tmp/failed",
        "DATA_STORE_ROOT": "/tmp/data-store",
    }

    cfg = config_module.from_env(env=env)

    assert cfg.max_csv_files_per_batch == 10
    assert cfg.max_rows_per_batch == 5000
    assert cfg.max_batch_wait_seconds == 30
    assert cfg.target_parquet_file_size_mb == 64
    assert cfg.poll_interval_seconds == 2
    assert cfg.compression == "gzip"
    assert cfg.schema_version == 2
    assert cfg.stale_batch_minutes == 5
    assert cfg.control_port == 9090
    assert cfg.processing_directory == "/tmp/processing"
    assert cfg.processed_directory == "/tmp/processed"
    assert cfg.failed_directory == "/tmp/failed"
    assert cfg.data_store_working_directory == "/tmp/data-store/working"
    assert cfg.data_store_parquet_directory == "/tmp/data-store/parquet"
    assert cfg.data_store_failed_directory == "/tmp/data-store/failed"
