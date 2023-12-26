"""Structured logging, health checks, metrics and error tracking.

Logging is JSON via structlog, configured once at CLI start. Health
checks the database integrity and migration state. Metrics are
counters/histograms the CLI updates per command; ``render_metrics``
returns the Prometheus text exposition. Error tracking is opt-in:
when ``SENTRY_DSN`` is set, unhandled exceptions are reported to
Sentry; without it nothing leaves the machine and typed domain
errors are never reported either way — they are expected outcomes,
already logged with their stable code.
"""

from __future__ import annotations

import logging
import os
import sys

import sentry_sdk
import structlog
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest

from sortmark.errors import ValidationError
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


_error_tracking_enabled = False


def parse_sample_rate(raw: str | None) -> float:
    """Traces sample rate from the environment, exactly validated."""
    if raw is None or raw == "":
        return 0.0
    try:
        rate = float(raw)
    except ValueError:
        raise ValidationError(f"SORTMARK_TRACES_SAMPLE_RATE is not a number: {raw!r}") from None
    if not 0.0 <= rate <= 1.0:
        raise ValidationError(f"SORTMARK_TRACES_SAMPLE_RATE must be within [0, 1]: {raw!r}")
    return rate


def init_error_tracking(dsn: str | None = None) -> bool:
    """Start Sentry error tracking when a DSN is configured.

    Returns whether tracking is on. The DSN comes from the
    argument or ``SENTRY_DSN``; the environment name from
    ``SORTMARK_ENV`` (default ``production``). No DSN means no
    network traffic and no behaviour change.
    """
    global _error_tracking_enabled
    resolved = dsn if dsn is not None else os.environ.get("SENTRY_DSN", "")
    if not resolved:
        _error_tracking_enabled = False
        return False
    sentry_sdk.init(
        dsn=resolved,
        environment=os.environ.get("SORTMARK_ENV", "production"),
        traces_sample_rate=parse_sample_rate(os.environ.get("SORTMARK_TRACES_SAMPLE_RATE")),
    )
    _error_tracking_enabled = True
    return True


def capture_error(exc: BaseException) -> bool:
    """Report an unhandled exception; a no-op when tracking is off."""
    if not _error_tracking_enabled:
        return False
    sentry_sdk.capture_exception(exc)
    return True
