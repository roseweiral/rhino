import logging

logger = logging.getLogger("parquet-processor.classification")

READ_VERBS = {"SELECT", "SHOW", "DESCRIBE", "EXPLAIN"}
WRITE_VERBS = {"INSERT", "UPDATE", "DELETE", "MERGE", "TRUNCATE", "CALL"}
DDL_VERBS = {"CREATE", "ALTER", "DROP", "RENAME", "COMMENT"}
PRIVILEGE_VERBS = {"GRANT", "REVOKE"}


def classify(sql_verb: str) -> dict:
    """Classifies a sql_verb into is_read/is_write/is_ddl/is_privilege_change.

    The sql_verb value itself is never modified here -- callers pass it
    through to Parquet unchanged regardless of classification. An unknown
    verb gets all-false classification flags and a logged warning; it never
    raises, since an unrecognised verb must not fail the batch.
    """
    verb = (sql_verb or "").strip().upper()

    is_read = verb in READ_VERBS
    is_write = verb in WRITE_VERBS
    is_ddl = verb in DDL_VERBS
    is_privilege_change = verb in PRIVILEGE_VERBS

    if not (is_read or is_write or is_ddl or is_privilege_change):
        logger.warning("unknown_sql_verb verb=%s", sql_verb)

    return {
        "is_read": is_read,
        "is_write": is_write,
        "is_ddl": is_ddl,
        "is_privilege_change": is_privilege_change,
    }
