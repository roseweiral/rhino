import json
import threading
import urllib.error
import urllib.request

import pytest

from app import control_server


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
