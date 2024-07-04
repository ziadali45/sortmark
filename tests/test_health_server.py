"""Exact-value tests for the HTTP health/readiness/metrics routes."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from sortmark.health_server import ROUTES, make_handler, readiness, route_response
from sortmark.store import Store


def test_routes_are_exactly_three() -> None:
    assert ROUTES == ("/health", "/ready", "/metrics")


def test_readiness_reports_ready_store(store: Store) -> None:
    report = readiness(store)
    assert report["ready"] is True
    assert report["integrity"] == "ok"
    assert report["foreign_key_violations"] == 0
    assert report["migrations_applied"] == store.applied_migrations()
    assert len(store.applied_migrations()) > 0


def test_health_route_returns_200_json(store: Store) -> None:
    status, content_type, body = route_response(store, "/health")
    assert status == 200
    assert content_type == "application/json"
    payload = json.loads(body)
    assert payload["status"] == "ok"
    assert payload["integrity"] == "ok"
    assert payload["foreign_key_violations"] == 0


def test_ready_route_returns_200_json(store: Store) -> None:
    status, content_type, body = route_response(store, "/ready")
    assert status == 200
    assert content_type == "application/json"
    assert json.loads(body)["ready"] is True


def test_metrics_route_returns_prometheus_text(store: Store) -> None:
    status, content_type, body = route_response(store, "/metrics")
    assert status == 200
    assert content_type == "text/plain; version=0.0.4"
    assert b"sortmark_commands_total" in body


def test_unknown_route_returns_404_json(store: Store) -> None:
    status, content_type, body = route_response(store, "/records")
    assert status == 404
    assert content_type == "application/json"
    assert json.loads(body) == {"error": "not found", "path": "/records"}


def test_live_server_serves_health_and_rejects_post(store: Store) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as response:
            assert response.status == 200
            assert json.loads(response.read())["status"] == "ok"
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/health", data=b"{}", method="POST"
        )
        try:
            urllib.request.urlopen(request, timeout=5)
            raise AssertionError("POST must be rejected")
        except urllib.error.HTTPError as error:
            assert error.code == 405
            assert json.loads(error.read()) == {"error": "method not allowed"}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
