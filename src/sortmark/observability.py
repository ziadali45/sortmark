"""Structured logging, health checks and Prometheus metrics.

Logging is JSON via structlog, configured once at CLI start. Health
checks the database integrity and migration state. Metrics are
counters/histograms the CLI updates per command; ``render_metrics``
returns the Prometheus text exposition.
"""

from __future__ import annotations

import logging
import sys

import structlog
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest

from sortmark.store import Store

REGISTRY = CollectorRegistry()
COMMANDS = Counter(
    "sortmark_commands_total", "CLI commands run", ["command", "outcome"], registry=REGISTRY
)
COMMAND_SECONDS = Histogram(
    "sortmark_command_seconds", "CLI command duration", ["command"], registry=REGISTRY
)
RECORDS_CREATED = Counter(
    "sortmark_records_created_total", "Records created", ["entity"], registry=REGISTRY
)

_configured = False


def configure_logging(level: str = "INFO") -> None:
    global _configured
    if _configured:
        return
    logging.basicConfig(format="%(message)s", stream=sys.stderr, level=level)
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        logger_factory=structlog.stdlib.LoggerFactory(),
    )
    _configured = True


def get_logger(name: str = "sortmark") -> structlog.stdlib.BoundLogger:
    configure_logging()
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger


def health(store: Store) -> dict[str, object]:
    integrity = store.integrity_check()
    violations = store.foreign_key_violations()
    migrations = store.applied_migrations()
    ok = integrity == "ok" and not violations
    return {
        "status": "ok" if ok else "degraded",
        "integrity": integrity,
        "foreign_key_violations": len(violations),
        "migrations_applied": migrations,
        "tables": store.table_names(),
    }


def render_metrics() -> str:
    return generate_latest(REGISTRY).decode("utf-8")
