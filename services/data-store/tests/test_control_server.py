import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app import config as config_module
from app import control_server
from app.query_engine import SELECT_COLUMNS


def _request(method, url, expect_status=None, body=None, raw_body=None):
    data = raw_body
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            response_body = json.loads(response.read().decode("utf-8"))
            status = response.status
            resp_headers = dict(response.headers)
    except urllib.error.HTTPError as exc:
        response_body = json.loads(exc.read().decode("utf-8"))
        status = exc.code
        resp_headers = dict(exc.headers)

    if expect_status is not None:
        assert status == expect_status, response_body
    return status, response_body, resp_headers


def _row(**overrides):
    base = {
        "date_time": datetime(2026, 8, 4, 15, 45, 0, tzinfo=timezone.utc),
        "server_ip": "10.0.0.1",
        "server_host_name": "db-server-018",
        "ip_address": "10.0.0.2",
        "client_ip": "10.0.0.3",
        "client_host_name": "app-01",
        "server_type": "postgres",
        "source_program": "psql",
        "database_name": "orders",
        "service_name": "orders-svc",
        "db_user_name": "engineer123",
        "os_user": "root",
        "uid_chain": "root->engineer123",
        "sql_verb": "SELECT",
        "object_name": "orders.customers",
        "full_sql": "SELECT * FROM customers",
        "event_id": "evt-1",
        "source_archive": "events_20260804.tgz",
        "source_filename": "events_20260804.csv",
        "source_record_number": 1,
        "batch_id": "batch-1",
        "sql_fingerprint": "fp-1",
    }
    base.update(overrides)
    return base


def _write_partition(root, bucket, rows):
    partition_dir = os.path.join(
        root,
        f"year={bucket.year:04d}",
        f"month={bucket.month:02d}",
        f"day={bucket.day:02d}",
        f"hour={bucket.hour:02d}",
    )
    os.makedirs(partition_dir, exist_ok=True)
    arrays = {}
    for name in SELECT_COLUMNS:
        values = [row[name] for row in rows]
        if name == "date_time":
            arrays[name] = pa.array(values, type=pa.timestamp("us", tz="UTC"))
        elif name == "source_record_number":
            arrays[name] = pa.array(values, type=pa.int64())
        else:
            arrays[name] = pa.array(values, type=pa.string())
    pq.write_table(pa.table(arrays), os.path.join(partition_dir, "part0.parquet"))


@pytest.fixture
def health_only_server():
    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="data-store",
        health_check_fn=lambda: {"process": True, "working_writable": True},
    )
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield base_url
    server.shutdown()


def test_health_returns_ok(health_only_server):
    _status, body, _headers = _request("GET", f"{health_only_server}/health", expect_status=200)
    assert body["status"] == "ok"
    assert body["service"] == "data-store"
    assert "running" not in body


def test_no_status_or_control_endpoints(health_only_server):
    _request("GET", f"{health_only_server}/status", expect_status=404)
    _request("POST", f"{health_only_server}/start", expect_status=404)
    _request("POST", f"{health_only_server}/stop", expect_status=404)


def test_query_endpoint_not_found_when_engine_not_configured(health_only_server):
    _request(
        "POST",
        f"{health_only_server}/api/events/query",
        expect_status=404,
        body={"start_time": "2026-08-04T15:40:00Z", "end_time": "2026-08-04T15:50:00Z"},
    )


@pytest.fixture
def query_server(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=bucket + timedelta(minutes=5))])

    cfg = config_module.Config(
        log_level="INFO",
        data_store_root="/data-store",
        control_port=8084,
        parquet_query_path=str(tmp_path),
        event_query_max_range_days=31,
        event_query_default_page_size=100,
        event_query_max_page_size=500,
        event_query_timeout_seconds=30,
    )
    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="data-store",
        health_check_fn=lambda: {"process": True},
        event_query_config=cfg,
    )
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield base_url, bucket
    server.shutdown()


def test_query_endpoint_returns_matching_rows(query_server):
    base_url, bucket = query_server
    _status, body, headers = _request(
        "POST",
        f"{base_url}/api/events/query",
        expect_status=200,
        body={
            "start_time": bucket.isoformat().replace("+00:00", "Z"),
            "end_time": (bucket + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        },
    )
    assert body["total_matching_rows"] == 1
    assert body["page"] == 1
    assert body["page_size"] == 100
    assert body["sort"] == {"field": "date_time", "direction": "desc"}
    assert len(body["rows"]) == 1
    assert body["rows"][0]["db_user_name"] == "engineer123"
    assert headers.get("Access-Control-Allow-Origin") == "*"


def test_query_endpoint_returns_400_for_missing_start_time(query_server):
    base_url, bucket = query_server
    _status, body, _headers = _request(
        "POST",
        f"{base_url}/api/events/query",
        expect_status=400,
        body={"end_time": (bucket + timedelta(hours=1)).isoformat().replace("+00:00", "Z")},
    )
    assert "start_time" in body["error"]


def test_query_endpoint_returns_400_for_start_after_end(query_server):
    base_url, bucket = query_server
    _status, body, _headers = _request(
        "POST",
        f"{base_url}/api/events/query",
        expect_status=400,
        body={
            "start_time": (bucket + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "end_time": bucket.isoformat().replace("+00:00", "Z"),
        },
    )
    assert "earlier than" in body["error"]


def test_query_endpoint_returns_400_for_range_over_31_days(query_server):
    base_url, bucket = query_server
    _status, body, _headers = _request(
        "POST",
        f"{base_url}/api/events/query",
        expect_status=400,
        body={
            "start_time": (bucket - timedelta(days=40)).isoformat().replace("+00:00", "Z"),
            "end_time": bucket.isoformat().replace("+00:00", "Z"),
        },
    )
    assert "31 days" in body["error"]


def test_query_endpoint_rejects_malformed_json_body(query_server):
    base_url, _bucket = query_server
    _status, body, _headers = _request(
        "POST",
        f"{base_url}/api/events/query",
        expect_status=400,
        raw_body=b"{not valid json",
    )
    assert "JSON" in body["error"]


def test_query_endpoint_error_response_has_no_stack_trace_or_sql(query_server):
    base_url, bucket = query_server
    _status, body, _headers = _request(
        "POST",
        f"{base_url}/api/events/query",
        expect_status=400,
        body={
            "start_time": "not-a-timestamp",
            "end_time": (bucket + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        },
    )
    assert "Traceback" not in body["error"]
    assert "SELECT" not in body["error"]


def test_query_endpoint_returns_504_on_timeout(tmp_path):
    bucket = datetime(2026, 8, 4, 15, tzinfo=timezone.utc)
    _write_partition(str(tmp_path), bucket, [_row(date_time=bucket + timedelta(minutes=5))])

    cfg = config_module.Config(
        log_level="INFO",
        data_store_root="/data-store",
        control_port=8084,
        parquet_query_path=str(tmp_path),
        event_query_max_range_days=31,
        event_query_default_page_size=100,
        event_query_max_page_size=500,
        event_query_timeout_seconds=0,
    )
    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="data-store",
        health_check_fn=lambda: {"process": True},
        event_query_config=cfg,
    )
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}"
        _status, body, _headers = _request(
            "POST",
            f"{base_url}/api/events/query",
            expect_status=504,
            body={
                "start_time": bucket.isoformat().replace("+00:00", "Z"),
                "end_time": (bucket + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            },
        )
        assert "timed out" in body["error"]
    finally:
        server.shutdown()
