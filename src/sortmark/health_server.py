"""HTTP health, readiness and metrics endpoints.

The CLI is local-first, but container orchestrators probe over HTTP.
This module serves exactly three read-only routes from the standard
library: ``/health`` (liveness plus database integrity), ``/ready``
(migrations applied and foreign keys clean) and ``/metrics``
(Prometheus text). Nothing here writes to the database, accepts a
request body, or exposes record data; unknown paths return 404 and
non-GET methods return 405.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from sortmark.observability import health, render_metrics
from sortmark.store import Store

ROUTES = ("/health", "/ready", "/metrics")


def readiness(store: Store) -> dict[str, object]:
    """Ready only when integrity is ok and no FK violations exist."""
    report = health(store)
    ready = report["status"] == "ok"
    return {
        "ready": ready,
        "integrity": report["integrity"],
        "foreign_key_violations": report["foreign_key_violations"],
        "migrations_applied": report["migrations_applied"],
    }


def route_response(store: Store, path: str) -> tuple[int, str, bytes]:
    """Map one request path to (status, content type, body)."""
    if path == "/health":
        report = health(store)
        status = 200 if report["status"] == "ok" else 503
        return status, "application/json", json.dumps(report, sort_keys=True).encode()
    if path == "/ready":
        report = readiness(store)
        status = 200 if report["ready"] else 503
        return status, "application/json", json.dumps(report, sort_keys=True).encode()
    if path == "/metrics":
        return 200, "text/plain; version=0.0.4", render_metrics().encode()
    body = json.dumps({"error": "not found", "path": path}, sort_keys=True).encode()
    return 404, "application/json", body


def make_handler(store: Store) -> type[BaseHTTPRequestHandler]:
    """Build a request handler class bound to one store."""

    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            # SQLite connections are thread-bound: each probe opens
            # its own store on the same database file and closes it.
            probe = Store(store.path)
            try:
                status, content_type, body = route_response(probe, path)
            finally:
                probe.close()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _method_not_allowed(self) -> None:
            body = json.dumps({"error": "method not allowed"}, sort_keys=True).encode()
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = _method_not_allowed
        do_PUT = _method_not_allowed
        do_DELETE = _method_not_allowed
        do_PATCH = _method_not_allowed

        def log_message(self, format: str, *args: Any) -> None:
            """Silence per-request stderr logging; probes are frequent."""

    return HealthHandler


def serve_health(store: Store, *, host: str = "127.0.0.1", port: int = 8080) -> dict[str, object]:
    """Serve health endpoints until interrupted; returns on shutdown."""
    server = ThreadingHTTPServer((host, port), make_handler(store))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return {"status": "stopped", "host": host, "port": port, "routes": list(ROUTES)}
