import ipaddress
from datetime import datetime, timezone

from app import fake_data

EXPECTED_HEADER = [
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


def test_csv_header_order():
    assert fake_data.CSV_HEADER == EXPECTED_HEADER


def test_generated_ip_addresses_are_valid():
    for _ in range(200):
        row = fake_data.build_row(datetime.now(timezone.utc))
        server_ip = row[EXPECTED_HEADER.index("server_ip")]
        ip_address = row[EXPECTED_HEADER.index("ip_address")]
        client_ip = row[EXPECTED_HEADER.index("client_ip")]

        # Raises ValueError if invalid.
        ipaddress.ip_address(server_ip)
        ipaddress.ip_address(ip_address)
        ipaddress.ip_address(client_ip)

        assert server_ip == ip_address


def test_sql_verb_comes_from_configured_list():
    for _ in range(200):
        row = fake_data.build_row(datetime.now(timezone.utc))
        sql_verb = row[EXPECTED_HEADER.index("sql_verb")]
        assert sql_verb in fake_data.SQL_VERBS


def test_full_sql_is_consistent_with_verb():
    for _ in range(200):
        row = fake_data.build_row(datetime.now(timezone.utc))
        sql_verb = row[EXPECTED_HEADER.index("sql_verb")]
        full_sql = row[EXPECTED_HEADER.index("full_sql")]
        object_name = row[EXPECTED_HEADER.index("object_name")]

        assert full_sql.startswith(sql_verb)
        assert object_name in full_sql


def test_file_stems_are_unique():
    stems = {fake_data.build_file_stem() for _ in range(500)}
    assert len(stems) == 500
