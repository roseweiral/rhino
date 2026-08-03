import json
import urllib.error
import urllib.request

import pytest

from app import control_server


def _request(method, url, expect_status=None):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=2) as response:
            body = json.loads(response.read().decode("utf-8"))
            status = response.status
    except urllib.error.HTTPError as exc:
        body = json.loads(exc.read().decode("utf-8"))
        status = exc.code

    if expect_status is not None:
        assert status == expect_status, body
    return status, body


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
    _status, body = _request("GET", f"{health_only_server}/health", expect_status=200)
    assert body["status"] == "ok"
    assert body["service"] == "data-store"
    assert "running" not in body


def test_no_status_or_control_endpoints(health_only_server):
    _request("GET", f"{health_only_server}/status", expect_status=404)
    _request("POST", f"{health_only_server}/start", expect_status=404)
    _request("POST", f"{health_only_server}/stop", expect_status=404)
