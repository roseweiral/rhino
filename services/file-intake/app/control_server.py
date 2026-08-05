import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.generator import BurstAlreadyInProgress

logger = logging.getLogger("file-intake.control_server")


def _make_handler(service_name, health_check_fn, running_event, repository, burst_fn):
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
            else:
                self._write_json(404, {"error": "not found"})

        def do_POST(self):
            if self.path == "/burst":
                if burst_fn is None:
                    self._write_json(404, {"error": "not found"})
                    return
                self._handle_burst()
                return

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

        def _handle_burst(self):
            # A burst deliberately runs regardless of running_event -- it's
            # an explicit one-shot "inject data now" action, independent of
            # whether the automatic interval loop is currently enabled.
            logger.info("burst_requested")
            try:
                result = burst_fn()
            except BurstAlreadyInProgress:
                logger.info("burst_rejected_already_in_progress")
                self._write_json(409, {"error": "a burst is already in progress"})
                return
            except Exception:
                logger.exception("burst_failed")
                self._write_json(500, {"error": "burst failed"})
                return
            self._write_json(200, result)

        def log_message(self, format, *args):  # noqa: A002 - matches BaseHTTPRequestHandler signature
            logger.debug("http_request %s", format % args)

    return Handler


def start_server(host, port, service_name, health_check_fn, running_event=None, repository=None, burst_fn=None):
    """Starts a background HTTP server exposing:

    GET  /health -> {service, status, checks, running?}
    GET  /status -> {service, running}                 (only if running_event is given)
    POST /start  -> sets running_event and, if repository is given, persists desired_state
    POST /stop   -> clears running_event and, if repository is given, persists desired_state
    POST /burst  -> immediately generates a batch of files (only if burst_fn is given),
                    independent of running_event; returns {requested, succeeded, failed,
                    duration_ms} on success, 409 if a burst is already in progress

    Passing running_event=None disables /status, /start, and /stop entirely --
    there's no worker loop to report on or control, only /health.
    """
    handler_class = _make_handler(service_name, health_check_fn, running_event, repository, burst_fn)
    server = ThreadingHTTPServer((host, port), handler_class)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name=f"{service_name}-control-server")
    thread.start()
    logger.info("control_server_started service=%s host=%s port=%s", service_name, host, port)
    return server
