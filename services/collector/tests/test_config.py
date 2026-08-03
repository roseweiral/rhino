from app import config as config_module


def test_defaults_match_spec():
    cfg = config_module.from_env(env={})

    assert cfg.source_archive_directory == "/data/archive"
    assert cfg.collector_data_root == "/collector-data"
    assert cfg.incoming_directory == "/collector-data/incoming"
    assert cfg.processing_directory == "/collector-data/processing"
    assert cfg.processed_directory == "/collector-data/processed"
    assert cfg.poll_interval_seconds == 5
    assert cfg.stability_wait_seconds == 60
    assert cfg.retention_hours == 4
    assert cfg.postgres_db == "event_processor"
    assert cfg.postgres_user == "event_processor"
    assert cfg.postgres_host == "database"
    assert cfg.postgres_port == 5432


def test_env_vars_are_honoured():
    env = {
        "SOURCE_ARCHIVE_DIRECTORY": "/tmp/src",
        "COLLECTOR_DATA_ROOT": "/tmp/collector",
        "COLLECTOR_POLL_INTERVAL_SECONDS": "1",
        "FILE_STABILITY_WAIT_SECONDS": "2",
        "PROCESSED_RETENTION_HOURS": "0.5",
        "POSTGRES_DB": "custom_db",
        "POSTGRES_USER": "custom_user",
        "POSTGRES_PASSWORD": "secret",
        "POSTGRES_HOST": "custom-host",
        "POSTGRES_PORT": "6543",
        "DB_CONNECT_RETRY_INTERVAL_SECONDS": "3",
    }

    cfg = config_module.from_env(env=env)

    assert cfg.source_archive_directory == "/tmp/src"
    assert cfg.incoming_directory == "/tmp/collector/incoming"
    assert cfg.processing_directory == "/tmp/collector/processing"
    assert cfg.processed_directory == "/tmp/collector/processed"
    assert cfg.poll_interval_seconds == 1
    assert cfg.stability_wait_seconds == 2
    assert cfg.retention_hours == 0.5
    assert cfg.postgres_db == "custom_db"
    assert cfg.postgres_user == "custom_user"
    assert cfg.postgres_password == "secret"
    assert cfg.postgres_host == "custom-host"
    assert cfg.postgres_port == 6543
    assert cfg.db_connect_retry_interval_seconds == 3
