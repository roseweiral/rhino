import pyarrow as pa


def _dict_string():
    # Dictionary encoding pays off for columns with a small number of
    # distinct values repeated across many rows -- exactly server_type,
    # source_program, sql_verb, database_name, and service_name here.
    return pa.dictionary(pa.int32(), pa.string())


PARQUET_SCHEMA = pa.schema(
    [
        ("event_id", pa.string()),
        ("date_time", pa.timestamp("us", tz="UTC")),
        ("server_ip", pa.string()),
        ("server_host_name", pa.string()),
        ("ip_address", pa.string()),
        ("client_ip", pa.string()),
        ("client_host_name", pa.string()),
        ("server_type", _dict_string()),
        ("source_program", _dict_string()),
        ("database_name", _dict_string()),
        ("service_name", _dict_string()),
        ("db_user_name", pa.string()),
        ("os_user", pa.string()),
        ("uid_chain", pa.string()),
        ("sql_verb", _dict_string()),
        ("object_name", pa.string()),
        ("full_sql", pa.string()),
        ("source_archive", pa.string()),
        ("source_filename", pa.string()),
        ("source_record_number", pa.int64()),
        ("collector_identified_at", pa.timestamp("us", tz="UTC")),
        ("batch_id", pa.string()),
        ("processed_at", pa.timestamp("us", tz="UTC")),
        ("event_date", pa.date32()),
        ("event_hour", pa.int32()),
        ("is_read", pa.bool_()),
        ("is_write", pa.bool_()),
        ("is_ddl", pa.bool_()),
        ("is_privilege_change", pa.bool_()),
        ("sql_fingerprint", pa.string()),
        ("schema_version", pa.int32()),
    ]
)

# Row group size: rows per row group within a single Parquet file. 65,536
# balances two things -- too small and per-row-group metadata/compression
# overhead dominates; too large and predicate pushdown (e.g. filtering by
# date_time or server_host_name) can't skip much within a file. 64K rows is
# a widely-used middle ground for row-oriented event data at this column
# count, and comfortably below the point where a single row group would
# blow past TARGET_PARQUET_FILE_SIZE_MB before compression.
ROW_GROUP_SIZE = 65_536
