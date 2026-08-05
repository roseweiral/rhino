import json
import threading
import urllib.error
import urllib.request

import pytest

from app import control_server
from app.generator import BurstAlreadyInProgress


class FakeControlRepository:
    def __init__(self):
        self._service_control = {}
        self.ping_result = True

    def ping(self) -> bool:
        return self.ping_result

    def ensure_service_control_row(self, service_name, default_state="running"):
        self._service_control.setdefault(service_name, default_state)

    def get_desired_state(self, service_name) -> str:
        return self._service_control.get(service_name, "running")

    def set_desired_state(self, service_name, desired_state) -> None:
        self._service_control[service_name] = desired_state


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
def running_server():
    repository = FakeControlRepository()
    running_event = threading.Event()
    running_event.set()

    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="file-intake",
        health_check_fn=lambda: {"process": True, "database": repository.ping()},
        running_event=running_event,
        repository=repository,
    )
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield base_url, running_event, repository
    server.shutdown()


def test_health_returns_ok_when_all_checks_pass(running_server):
    base_url, _running_event, _repository = running_server
    _status, body = _request("GET", f"{base_url}/health", expect_status=200)
    assert body["status"] == "ok"
    assert body["service"] == "file-intake"
    assert body["running"] is True


def test_health_returns_503_when_database_unreachable(running_server):
    base_url, _running_event, repository = running_server
    repository.ping_result = False
    _status, body = _request("GET", f"{base_url}/health", expect_status=503)
    assert body["checks"] == {"process": True, "database": False}


def test_post_stop_then_start_round_trips_state(running_server):
    base_url, running_event, repository = running_server

    _request("POST", f"{base_url}/stop", expect_status=200)
    assert running_event.is_set() is False
    assert repository.get_desired_state("file-intake") == "stopped"

    _request("POST", f"{base_url}/start", expect_status=200)
    assert running_event.is_set() is True
    assert repository.get_desired_state("file-intake") == "running"


def test_burst_endpoint_returns_404_when_not_configured(running_server):
    base_url, _running_event, _repository = running_server
    _request("POST", f"{base_url}/burst", expect_status=404)


@pytest.fixture
def burst_server():
    repository = FakeControlRepository()
    running_event = threading.Event()
    # Deliberately starts stopped -- a burst must still work even though
    # the automatic interval loop is disabled (see the module docstring's
    # rationale in app/generator.py).
    calls = {"count": 0}
    burst_result = {"requested": 5, "succeeded": 5, "failed": 0, "duration_ms": 42}
    burst_error = {"exception": None}

    def burst_fn():
        calls["count"] += 1
        if burst_error["exception"] is not None:
            raise burst_error["exception"]
        return burst_result

    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="file-intake",
        health_check_fn=lambda: {"process": True, "database": repository.ping()},
        running_event=running_event,
        repository=repository,
        burst_fn=burst_fn,
    )
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield base_url, running_event, calls, burst_error
    server.shutdown()


def test_burst_endpoint_returns_200_with_the_result_shape(burst_server):
    base_url, _running_event, calls, _burst_error = burst_server
    _status, body = _request("POST", f"{base_url}/burst", expect_status=200)
    assert body == {"requested": 5, "succeeded": 5, "failed": 0, "duration_ms": 42}
    assert calls["count"] == 1


def test_burst_endpoint_works_even_when_the_worker_is_stopped(burst_server):
    base_url, running_event, _calls, _burst_error = burst_server
    assert running_event.is_set() is False  # fixture starts stopped
    _request("POST", f"{base_url}/burst", expect_status=200)


def test_burst_endpoint_returns_409_when_already_in_progress(burst_server):
    base_url, _running_event, _calls, burst_error = burst_server
    burst_error["exception"] = BurstAlreadyInProgress("a burst is already running")
    _status, body = _request("POST", f"{base_url}/burst", expect_status=409)
    assert "already" in body["error"]


def test_burst_endpoint_returns_500_on_unexpected_error(burst_server):
    base_url, _running_event, _calls, burst_error = burst_server
    burst_error["exception"] = RuntimeError("disk full")
    _status, body = _request("POST", f"{base_url}/burst", expect_status=500)
    assert body["error"] == "burst failed"
    assert "disk full" not in body["error"]  # no internal detail leaked to the client
