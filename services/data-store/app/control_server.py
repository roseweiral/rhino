import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import query_engine
from app import query_validation

logger = logging.getLogger("data-store.control_server")

QUERY_PATH = "/api/events/query"


def _make_handler(service_name, health_check_fn, running_event, repository, event_query_config):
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
            if self.path == QUERY_PATH:
                if event_query_config is None:
                    self._write_json(404, {"error": "not found"})
                    return
                self._handle_event_query()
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

        def _read_json_body(self):
            try:
                content_length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                content_length = 0
            raw_body = self.rfile.read(content_length) if content_length > 0 else b""
            if not raw_body:
                return {}
            try:
                return json.loads(raw_body.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise query_validation.QueryValidationError("request body must be valid JSON") from exc

        def _handle_event_query(self):
            try:
                body = self._read_json_body()
                parsed = query_validation.parse_query_request(body, event_query_config)
            except query_validation.QueryValidationError as exc:
                logger.info("event_query_validation_failed reason=%s", exc.message)
                self._write_json(400, {"error": exc.message})
                return

            filter_names = ",".join(sorted(parsed.filters)) or "none"
            logger.info(
                "event_query_received start_time=%s end_time=%s filters=%s page=%s page_size=%s "
                "sort_field=%s sort_direction=%s",
                parsed.start_time.isoformat(),
                parsed.end_time.isoformat(),
                filter_names,
                parsed.page,
                parsed.page_size,
                parsed.sort_field,
                parsed.sort_direction,
            )

            try:
                result = query_engine.run_event_query(event_query_config, parsed)
            except query_engine.QueryTimeoutError:
                logger.warning(
                    "event_query_timeout start_time=%s end_time=%s filters=%s",
                    parsed.start_time.isoformat(),
                    parsed.end_time.isoformat(),
                    filter_names,
                )
                self._write_json(504, {"error": "query timed out, please narrow the date range or filters"})
                return
            except query_engine.QueryEngineError:
                self._write_json(500, {"error": "event query failed"})
                return

            logger.info(
                "event_query_completed start_time=%s end_time=%s filters=%s page=%s page_size=%s "
                "matches=%s returned=%s duration_ms=%s",
                parsed.start_time.isoformat(),
                parsed.end_time.isoformat(),
                filter_names,
                parsed.page,
                parsed.page_size,
                result.total_matching_rows,
                len(result.rows),
                result.query_duration_ms,
            )
            self._write_json(200, result.to_dict())

        def log_message(self, format, *args):  # noqa: A002 - matches BaseHTTPRequestHandler signature
            logger.debug("http_request %s", format % args)

    return Handler


def start_server(
    host,
    port,
    service_name,
    health_check_fn,
    running_event=None,
    repository=None,
    event_query_config=None,
):
    """Starts a background HTTP server exposing:

    GET  /health              -> {service, status, checks, running?}
    GET  /status               -> {service, running}                 (only if running_event is given)
    POST /start / /stop        -> toggles running_event, persists desired_state (only if running_event is given)
    POST /api/events/query     -> DuckDB-backed Parquet event search (only if event_query_config is given)

    data-store always passes running_event=None: it has no worker loop to
    report on or control.
    """
    handler_class = _make_handler(service_name, health_check_fn, running_event, repository, event_query_config)
    server = ThreadingHTTPServer((host, port), handler_class)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name=f"{service_name}-control-server")
    thread.start()
    logger.info("control_server_started service=%s host=%s port=%s", service_name, host, port)
    return server
