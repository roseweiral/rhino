import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone

import pytest

from app import control_server
from tests.fakes import FakeFileRepository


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
    repository = FakeFileRepository()
    running_event = threading.Event()
    running_event.set()

    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="collector",
        health_check_fn=lambda: {"process": True, "database": repository.ping()},
        running_event=running_event,
        repository=repository,
    )
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield base_url, running_event, repository
    server.shutdown()


@pytest.fixture
def stats_server():
    repository = FakeFileRepository()
    running_event = threading.Event()
    running_event.set()

    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="collector",
        health_check_fn=lambda: {"process": True, "database": repository.ping()},
        running_event=running_event,
        repository=repository,
        stats_provider=repository.get_pipeline_statistics,
    )
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield base_url, repository
    server.shutdown()


@pytest.fixture
def health_only_server():
    server = control_server.start_server(
        host="127.0.0.1",
        port=0,
        service_name="data-store",
        health_check_fn=lambda: {"process": True},
    )
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield base_url
    server.shutdown()


def test_health_returns_ok_when_all_checks_pass(running_server):
    base_url, _running_event, _repository = running_server
    status, body = _request("GET", f"{base_url}/health", expect_status=200)
    assert body["status"] == "ok"
    assert body["service"] == "collector"
    assert body["checks"] == {"process": True, "database": True}
    assert body["running"] is True


def test_health_returns_503_when_a_check_fails(running_server):
    base_url, _running_event, repository = running_server
    repository.ping_result = False
    status, body = _request("GET", f"{base_url}/health", expect_status=503)
    assert body["status"] == "unhealthy"


def test_status_reflects_running_event(running_server):
    base_url, running_event, _repository = running_server
    _status, body = _request("GET", f"{base_url}/status", expect_status=200)
    assert body["running"] is True

    running_event.clear()
    _status, body = _request("GET", f"{base_url}/status", expect_status=200)
    assert body["running"] is False


def test_post_stop_clears_running_event_and_persists_state(running_server):
    base_url, running_event, repository = running_server
    _status, body = _request("POST", f"{base_url}/stop", expect_status=200)
    assert body["running"] is False
    assert running_event.is_set() is False
    assert repository.get_desired_state("collector") == "stopped"


def test_post_start_sets_running_event_and_persists_state(running_server):
    base_url, running_event, repository = running_server
    running_event.clear()
    repository.set_desired_state("collector", "stopped")

    _status, body = _request("POST", f"{base_url}/start", expect_status=200)
    assert body["running"] is True
    assert running_event.is_set() is True
    assert repository.get_desired_state("collector") == "running"


def test_cors_header_present_on_health(running_server):
    base_url, _running_event, _repository = running_server
    req = urllib.request.Request(f"{base_url}/health", method="GET")
    with urllib.request.urlopen(req, timeout=2) as response:
        assert response.headers.get("Access-Control-Allow-Origin") == "*"


def test_unknown_path_returns_404(running_server):
    base_url, _running_event, _repository = running_server
    _request("GET", f"{base_url}/nope", expect_status=404)


def test_health_only_server_has_no_status_or_control_endpoints(health_only_server):
    base_url = health_only_server
    _request("GET", f"{base_url}/health", expect_status=200)
    _request("GET", f"{base_url}/status", expect_status=404)
    _request("POST", f"{base_url}/start", expect_status=404)
    _request("POST", f"{base_url}/stop", expect_status=404)


def test_server_without_stats_provider_returns_404(running_server):
    """The other three services never pass stats_provider -- confirms the
    endpoint stays fully opt-in and doesn't leak onto every control server."""
    base_url, _running_event, _repository = running_server
    _request("GET", f"{base_url}/api/pipeline/statistics", expect_status=404)


def test_pipeline_statistics_returns_200_with_documented_contract(stats_server):
    base_url, repository = stats_server
    repository.insert_identified_file("events_a.tgz", size_bytes=500, identified_on=datetime.now(timezone.utc))

    _status, body = _request("GET", f"{base_url}/api/pipeline/statistics", expect_status=200)

    assert set(body.keys()) == {
        "generated_at",
        "awaiting_ingestion",
        "collected",
        "processing",
        "processed",
        "failed",
        "total_files_seen",
        "total_events_stored",
    }
    assert set(body["awaiting_ingestion"].keys()) == {"file_count", "total_size_bytes"}
    assert set(body["collected"].keys()) == {"file_count", "total_size_bytes"}
    assert set(body["processing"].keys()) == {"file_count", "active_batch_count", "known_row_count"}
    assert set(body["processed"].keys()) == {"file_count", "total_size_bytes", "oldest_processed_at"}
    assert set(body["failed"].keys()) == {"file_count", "batch_count"}


def test_pipeline_statistics_counts_and_sizes_are_integers(stats_server):
    base_url, repository = stats_server
    repository.insert_identified_file("events_b.tgz", size_bytes=500, identified_on=datetime.now(timezone.utc))

    _status, body = _request("GET", f"{base_url}/api/pipeline/statistics", expect_status=200)

    assert isinstance(body["awaiting_ingestion"]["file_count"], int)
    assert isinstance(body["awaiting_ingestion"]["total_size_bytes"], int)
    assert isinstance(body["processing"]["known_row_count"], int)
    assert isinstance(body["total_files_seen"], int)
    assert isinstance(body["total_events_stored"], int)


def test_pipeline_statistics_timestamps_are_utc_iso8601(stats_server):
    base_url, _repository = stats_server
    _status, body = _request("GET", f"{base_url}/api/pipeline/statistics", expect_status=200)

    assert body["generated_at"].endswith("Z")
    # Round-trips through fromisoformat once the trailing Z is normalised.
    datetime.fromisoformat(body["generated_at"].replace("Z", "+00:00"))


def test_pipeline_statistics_empty_pipeline_is_zero(stats_server):
    base_url, _repository = stats_server
    _status, body = _request("GET", f"{base_url}/api/pipeline/statistics", expect_status=200)

    assert body["awaiting_ingestion"] == {"file_count": 0, "total_size_bytes": 0}
    assert body["collected"] == {"file_count": 0, "total_size_bytes": 0}
    assert body["processed"]["file_count"] == 0
    assert body["failed"] == {"file_count": 0, "batch_count": 0}


def test_pipeline_statistics_returns_503_on_database_failure(stats_server):
    base_url, repository = stats_server
    repository.pipeline_statistics_error = RuntimeError("connection to database lost")

    _status, body = _request("GET", f"{base_url}/api/pipeline/statistics", expect_status=503)
    assert "error" in body


def test_pipeline_statistics_response_never_contains_credentials(stats_server):
    base_url, repository = stats_server
    repository.insert_identified_file("events_c.tgz", size_bytes=500, identified_on=datetime.now(timezone.utc))

    _status, body = _request("GET", f"{base_url}/api/pipeline/statistics", expect_status=200)

    serialized = json.dumps(body).lower()
    for forbidden in ("password", "postgres_password", "change-me", "secret"):
        assert forbidden not in serialized
