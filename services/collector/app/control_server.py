import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

logger = logging.getLogger("collector.control_server")


def _isoformat(value):
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")


def _serialize_statistics(stats):
    return {
        "generated_at": _isoformat(stats.generated_at),
        "awaiting_ingestion": {
            "file_count": stats.awaiting_ingestion.file_count,
            "total_size_bytes": stats.awaiting_ingestion.total_size_bytes,
        },
        "collected": {
            "file_count": stats.collected.file_count,
            "total_size_bytes": stats.collected.total_size_bytes,
        },
        "processing": {
            "file_count": stats.processing.file_count,
            "active_batch_count": stats.processing.active_batch_count,
            "known_row_count": stats.processing.known_row_count,
        },
        "processed": {
            "file_count": stats.processed.file_count,
            "total_size_bytes": stats.processed.total_size_bytes,
            "oldest_processed_at": _isoformat(stats.processed.oldest_processed_at),
        },
        "failed": {
            "file_count": stats.failed.file_count,
            "batch_count": stats.failed.batch_count,
        },
        "total_files_seen": stats.total_files_seen,
        "total_events_stored": stats.total_events_stored,
    }


def _make_handler(service_name, health_check_fn, running_event, repository, stats_provider):
    class Handler(BaseHTTPRequestHandler):
        server_version = "RhinoControlServer/1.0"

        def _write_json(self, status_code, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            if self.path == "/health":
                checks = health_check_fn()
                ok = all(checks.values())
                payload = {"service": service_name, "status": "ok" if ok else "unhealthy", "checks": checks}
                if running_event is not None:
                    payload["running"] = running_event.is_set()
                self._write_json(200 if ok else 503, payload)
            elif self.path == "/status" and running_event is not None:
                self._write_json(200, {"service": service_name, "running": running_event.is_set()})
            elif self.path == "/api/pipeline/statistics" and stats_provider is not None:
                self._handle_pipeline_statistics()
            else:
                self._write_json(404, {"error": "not found"})

        def _handle_pipeline_statistics(self):
            # No database credentials ever appear in this response or in
            # these log lines -- only aggregate counts/sizes/timestamps.
            request_start = time.monotonic()
            logger.info("pipeline_statistics_requested")
            try:
                query_start = time.monotonic()
                stats = stats_provider()
                query_duration_ms = int((time.monotonic() - query_start) * 1000)
            except Exception:
                logger.exception("pipeline_statistics_query_failed")
                self._write_json(503, {"error": "database unavailable"})
                return

            response_duration_ms = int((time.monotonic() - request_start) * 1000)
            logger.info(
                "pipeline_statistics_returned awaiting_ingestion=%s collected=%s processing=%s processed=%s "
                "failed=%s total_files_seen=%s total_events_stored=%s query_duration_ms=%s response_duration_ms=%s",
                stats.awaiting_ingestion.file_count,
                stats.collected.file_count,
                stats.processing.file_count,
                stats.processed.file_count,
                stats.failed.file_count,
                stats.total_files_seen,
                stats.total_events_stored,
                query_duration_ms,
                response_duration_ms,
            )
            self._write_json(200, _serialize_statistics(stats))

        def do_POST(self):
            if running_event is None:
                self._write_json(404, {"error": "not found"})
                return

            if self.path == "/start":
                running_event.set()
                if repository is not None:
                    repository.set_desired_state(service_name, "running")
                logger.info("worker_started service=%s", service_name)
                self._write_json(200, {"service": service_name, "running": True})
            elif self.path == "/stop":
                running_event.clear()
                if repository is not None:
                    repository.set_desired_state(service_name, "stopped")
                logger.info("worker_stopped service=%s", service_name)
                self._write_json(200, {"service": service_name, "running": False})
            else:
                self._write_json(404, {"error": "not found"})

        def log_message(self, format, *args):  # noqa: A002 - matches BaseHTTPRequestHandler signature
            logger.debug("http_request %s", format % args)

    return Handler


def start_server(host, port, service_name, health_check_fn, running_event=None, repository=None, stats_provider=None):
    """Starts a background HTTP server exposing:

    GET  /health -> {service, status, checks, running?}
    GET  /status -> {service, running}                 (only if running_event is given)
    POST /start  -> sets running_event and, if repository is given, persists desired_state
    POST /stop   -> clears running_event and, if repository is given, persists desired_state
    GET  /api/pipeline/statistics -> a PipelineStatistics snapshot        (only if stats_provider is given)

    Passing running_event=None (as data-store does) disables /status, /start, and /stop
    entirely -- there's no worker loop to report on or control, only /health.
    Passing stats_provider=None (every service except collector) disables
    /api/pipeline/statistics entirely.
    """
    handler_class = _make_handler(service_name, health_check_fn, running_event, repository, stats_provider)
    server = ThreadingHTTPServer((host, port), handler_class)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name=f"{service_name}-control-server")
    thread.start()
    logger.info("control_server_started service=%s host=%s port=%s", service_name, host, port)
    return server
