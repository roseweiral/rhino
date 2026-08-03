import random
import uuid
from datetime import datetime, timedelta, timezone

CSV_HEADER = [
    "date_time",
    "server_ip",
    "server_host_name",
    "ip_address",
    "client_ip",
    "client_host_name",
    "server_type",
    "source_program",
    "database_name",
    "service_name",
    "db_user_name",
    "os_user",
    "uid_chain",
    "sql_verb",
    "object_name",
    "full_sql",
]

SERVER_TYPES = [
    "PostgreSQL",
    "Oracle",
    "SQL Server",
    "MySQL",
    "MariaDB",
    "DB2",
]

SOURCE_PROGRAMS = [
    "psql",
    "JDBC",
    "ODBC",
    "SQLPlus",
    "DBeaver",
    "PowerBI",
    "Python",
    "Java Application",
    ".NET Application",
]

SQL_VERBS = [
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "CREATE",
    "ALTER",
    "DROP",
    "GRANT",
    "REVOKE",
    "TRUNCATE",
    "MERGE",
    "CALL",
]

# Each domain maps to a plausible schema.table used as the object_name, along
# with a handful of column names used to build realistic-looking SQL.
DOMAINS = {
    "customer": {"schema": "public", "table": "customers", "columns": ["customer_id", "customer_name", "email", "region"]},
    "sales": {"schema": "sales", "table": "orders", "columns": ["order_id", "order_status", "order_total", "customer_id"]},
    "finance": {"schema": "finance", "table": "transactions", "columns": ["transaction_id", "amount", "currency", "posted_at"]},
    "audit": {"schema": "audit", "table": "event_log", "columns": ["event_id", "created_at", "actor", "action"]},
    "inventory": {"schema": "inventory", "table": "stock_levels", "columns": ["sku", "warehouse_id", "quantity", "updated_at"]},
    "billing": {"schema": "billing", "table": "invoices", "columns": ["invoice_id", "invoice_status", "amount_due", "due_date"]},
    "hr": {"schema": "hr", "table": "employees", "columns": ["employee_id", "full_name", "department", "hire_date"]},
    "marketing": {"schema": "marketing", "table": "campaigns", "columns": ["campaign_id", "campaign_name", "channel", "budget"]},
}


def random_ip(first_octet: int) -> str:
    return f"{first_octet}.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"


def random_date_time(base_time: datetime, spread_seconds: int) -> str:
    offset = random.randint(0, spread_seconds)
    ts = base_time - timedelta(seconds=offset, microseconds=random.randint(0, 999999))
    return ts.strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def _random_value(column: str):
    if column.endswith("_id") or column == "sku":
        return str(random.randint(1000, 999999))
    if column in ("amount", "order_total", "amount_due", "budget", "quantity"):
        return f"{random.uniform(10, 10000):.2f}"
    if column in ("created_at", "updated_at", "posted_at", "due_date", "hire_date"):
        return (datetime.now(timezone.utc) - timedelta(days=random.randint(0, 400))).strftime("%Y-%m-%d")
    if column == "order_status":
        return random.choice(["PENDING", "COMPLETE", "CANCELLED", "SHIPPED"])
    if column == "invoice_status":
        return random.choice(["OPEN", "PAID", "OVERDUE"])
    if column == "currency":
        return random.choice(["USD", "EUR", "GBP"])
    if column == "region":
        return random.choice(["EMEA", "AMER", "APAC"])
    return f"{column}_{random.randint(1, 9999)}"


def build_full_sql(sql_verb: str, object_name: str, columns: list) -> str:
    pk = columns[0]
    non_pk = columns[1:] if len(columns) > 1 else columns

    if sql_verb == "SELECT":
        select_cols = ", ".join(random.sample(columns, k=min(len(columns), random.randint(2, len(columns)))))
        return f"SELECT {select_cols} FROM {object_name} WHERE {pk} = {random.randint(1, 999999)}"
    if sql_verb == "INSERT":
        col_list = ", ".join(columns)
        values = ", ".join(f"'{_random_value(c)}'" for c in columns)
        return f"INSERT INTO {object_name} ({col_list}) VALUES ({values})"
    if sql_verb == "UPDATE":
        col = random.choice(non_pk)
        return f"UPDATE {object_name} SET {col} = '{_random_value(col)}' WHERE {pk} = {random.randint(1, 999999)}"
    if sql_verb == "DELETE":
        cutoff = (datetime.now(timezone.utc) - timedelta(days=random.randint(30, 400))).strftime("%Y-%m-%d")
        return f"DELETE FROM {object_name} WHERE {pk} < '{cutoff}'"
    if sql_verb == "CREATE":
        return f"CREATE TABLE {object_name} ({pk} BIGINT PRIMARY KEY, {non_pk[0]} VARCHAR(255))"
    if sql_verb == "ALTER":
        return f"ALTER TABLE {object_name} ADD COLUMN {random.choice(non_pk)}_new VARCHAR(255)"
    if sql_verb == "DROP":
        return f"DROP TABLE {object_name}"
    if sql_verb == "GRANT":
        return f"GRANT SELECT, INSERT ON {object_name} TO app_role"
    if sql_verb == "REVOKE":
        return f"REVOKE SELECT, INSERT ON {object_name} FROM app_role"
    if sql_verb == "TRUNCATE":
        return f"TRUNCATE TABLE {object_name}"
    if sql_verb == "MERGE":
        return (
            f"MERGE INTO {object_name} t USING staging_{object_name.split('.')[-1]} s "
            f"ON t.{pk} = s.{pk} WHEN MATCHED THEN UPDATE SET {non_pk[0]} = s.{non_pk[0]} "
            f"WHEN NOT MATCHED THEN INSERT ({pk}) VALUES (s.{pk})"
        )
    if sql_verb == "CALL":
        schema = object_name.split(".")[0]
        table = object_name.split(".")[-1]
        return f"CALL {schema}.refresh_{table}('{object_name}', {random.randint(1, 9999)})"
    raise ValueError(f"Unhandled sql_verb: {sql_verb}")


def build_row(base_time: datetime) -> list:
    domain_key = random.choice(list(DOMAINS.keys()))
    domain = DOMAINS[domain_key]
    object_name = f"{domain['schema']}.{domain['table']}"

    server_ip = random_ip(10)
    client_ip = random_ip(10) if random.random() < 0.3 else random_ip(random.choice([10, 172, 192]))

    server_suffix = random.randint(1, 999)
    client_suffix = random.randint(1, 999)

    database_name = f"{domain_key}_db"
    service_name = f"{domain_key}-api"
    db_user_name = f"app_{domain_key}"
    os_user = f"svc_{domain_key}"
    uid_chain = f"user{random.randint(100, 999)}>{os_user}>{db_user_name}"

    sql_verb = random.choice(SQL_VERBS)
    full_sql = build_full_sql(sql_verb, object_name, domain["columns"])

    return [
        random_date_time(base_time, spread_seconds=300),
        server_ip,
        f"db-server-{server_suffix:03d}",
        server_ip,
        client_ip,
        f"app-server-{client_suffix:03d}",
        random.choice(SERVER_TYPES),
        random.choice(SOURCE_PROGRAMS),
        database_name,
        service_name,
        db_user_name,
        os_user,
        uid_chain,
        sql_verb,
        object_name,
        full_sql,
    ]


def build_file_stem(prefix: str = "events") -> str:
    now = datetime.now(timezone.utc)
    timestamp = now.strftime("%Y%m%dT%H%M%S")
    microseconds = f"{now.microsecond:06d}"
    unique = uuid.uuid4().hex[:8]
    return f"{prefix}_{timestamp}_{microseconds}_{unique}"
