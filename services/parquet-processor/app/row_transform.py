from app import classification
from app.fingerprint import sql_fingerprint
from app.lineage import compute_event_id


def build_output_row(
    record: dict,
    source_archive: str,
    source_filename: str,
    source_record_number: int,
    collector_identified_at,
    batch_id: str,
    processed_at,
    schema_version: int,
) -> dict:
    """Turns one validated input row (as returned by input_schema.validate_row)
    into a full Parquet output row: passthrough fields, lineage, derived
    classification/fingerprint/event_id fields, and the event-time partition
    key (event_date/event_hour), which is always derived from the row's own
    date_time -- never from any processing-time timestamp.
    """
    date_time = record["date_time"]

    flags = classification.classify(record["sql_verb"])

    return {
        "event_id": compute_event_id(
            source_archive=source_archive,
            source_filename=source_filename,
            source_record_number=source_record_number,
            date_time=date_time,
            server_host_name=record["server_host_name"],
            db_user_name=record["db_user_name"],
            full_sql=record["full_sql"],
        ),
        "date_time": date_time,
        "server_ip": record["server_ip"],
        "server_host_name": record["server_host_name"],
        "ip_address": record["ip_address"],
        "client_ip": record["client_ip"],
        "client_host_name": record["client_host_name"],
        "server_type": record["server_type"],
        "source_program": record["source_program"],
        "database_name": record["database_name"],
        "service_name": record["service_name"],
        "db_user_name": record["db_user_name"],
        "os_user": record["os_user"],
        "uid_chain": record["uid_chain"],
        "sql_verb": record["sql_verb"],
        "object_name": record["object_name"],
        "full_sql": record["full_sql"],
        "source_archive": source_archive,
        "source_filename": source_filename,
        "source_record_number": source_record_number,
        "collector_identified_at": collector_identified_at,
        "batch_id": batch_id,
        "processed_at": processed_at,
        "event_date": date_time.date(),
        "event_hour": date_time.hour,
        "is_read": flags["is_read"],
        "is_write": flags["is_write"],
        "is_ddl": flags["is_ddl"],
        "is_privilege_change": flags["is_privilege_change"],
        "sql_fingerprint": sql_fingerprint(record["full_sql"]),
        "schema_version": schema_version,
    }
