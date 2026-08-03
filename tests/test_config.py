from app import config as config_module


def test_defaults_match_spec():
    cfg = config_module.from_env(env={})

    assert cfg.data_root == "/data"
    assert cfg.generator_working_directory == "/data/generator-working"
    assert cfg.landing_directory == "/data/landing"
    assert cfg.archive_directory == "/data/archive"
    assert cfg.logs_directory == "/data/logs"
    assert cfg.generation_interval_seconds == 60
    assert cfg.min_files_per_interval == 1
    assert cfg.max_files_per_interval == 10
    assert cfg.min_rows_per_file == 0
    assert cfg.max_rows_per_file == 10000
    assert cfg.control_port == 8081
    assert cfg.postgres_db == "event_processor"
    assert cfg.postgres_user == "event_processor"
    assert cfg.postgres_host == "database"
    assert cfg.postgres_port == 5432


def test_env_vars_are_honoured():
    env = {
        "DATA_ROOT": "/tmp/custom-data",
        "GENERATOR_WORKING_DIRECTORY": "/tmp/custom-data/work",
        "LANDING_DIRECTORY": "/tmp/custom-data/land",
        "ARCHIVE_DIRECTORY": "/tmp/custom-data/arch",
        "LOGS_DIRECTORY": "/tmp/custom-data/logs",
        "GENERATION_INTERVAL_SECONDS": "5",
        "MIN_FILES_PER_INTERVAL": "2",
        "MAX_FILES_PER_INTERVAL": "3",
        "MIN_ROWS_PER_FILE": "10",
        "MAX_ROWS_PER_FILE": "20",
        "LOG_LEVEL": "debug",
        "FILE_INTAKE_CONTROL_PORT": "9091",
        "POSTGRES_HOST": "custom-db-host",
    }

    cfg = config_module.from_env(env=env)

    assert cfg.data_root == "/tmp/custom-data"
    assert cfg.generator_working_directory == "/tmp/custom-data/work"
    assert cfg.landing_directory == "/tmp/custom-data/land"
    assert cfg.archive_directory == "/tmp/custom-data/arch"
    assert cfg.logs_directory == "/tmp/custom-data/logs"
    assert cfg.generation_interval_seconds == 5
    assert cfg.min_files_per_interval == 2
    assert cfg.max_files_per_interval == 3
    assert cfg.min_rows_per_file == 10
    assert cfg.max_rows_per_file == 20
    assert cfg.log_level == "DEBUG"
    assert cfg.control_port == 9091
    assert cfg.postgres_host == "custom-db-host"
