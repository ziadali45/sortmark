"""Visitor sign-in/out and dwell tracking.

A visitor signs in only against an active host user; sign-out
cannot precede sign-in. Dwell is whole minutes on site, and the
overdue list is a single SQL query against the sign-in threshold,
longest-staying first.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_datetime, require_int

DEFAULT_VISITOR_DWELL_MINUTES = 480


def sign_in_visitor(
    store: Store, registry: SpecRegistry, visitor_id: int, *, at: str, actor: str = "cli"
) -> dict[str, object]:
    """Sign an expected visitor in against an active host user."""
    signed_in_at = require_datetime("at", at)
    visitor = get_record(store, registry, "visitor", visitor_id)
    if visitor["status"] != "expected":
        raise ConflictError(f"visitor {visitor['code']} is not expected")
    host = get_record(store, registry, "user", int(str(visitor["host_user_id"])))
    if host["status"] != "active":
        raise ConflictError(f"host {host['code']} is not active")
    with store.transaction():
        update_record(
            store, registry, "visitor", visitor_id, {"signed_in_at": signed_in_at}, actor=actor
        )
        return transition_record(store, registry, "visitor", visitor_id, "signed_in", actor=actor)


def sign_out_visitor(
    store: Store, registry: SpecRegistry, visitor_id: int, *, at: str, actor: str = "cli"
) -> dict[str, object]:
    signed_out_at = require_datetime("at", at)
    visitor = get_record(store, registry, "visitor", visitor_id)
    if visitor["status"] != "signed_in":
        raise ConflictError(f"visitor {visitor['code']} is not signed in")
    if signed_out_at < str(visitor["signed_in_at"]):
        raise ValidationError("sign-out time precedes sign-in time")
    with store.transaction():
        update_record(
            store, registry, "visitor", visitor_id, {"signed_out_at": signed_out_at}, actor=actor
        )
        return transition_record(store, registry, "visitor", visitor_id, "signed_out", actor=actor)


def visitor_dwell_minutes(visitor: dict[str, object], now: str) -> int:
    """Whole minutes on site; signed-out visitors use their out time."""
    if not visitor["signed_in_at"]:
        return 0
    start = datetime.fromisoformat(str(visitor["signed_in_at"]))
    end_text = str(visitor["signed_out_at"]) or require_datetime("now", now)
    end = datetime.fromisoformat(end_text)
    if end < start:
        raise ValidationError("visitor end time precedes sign-in time")
    return int((end - start).total_seconds()) // 60


def overdue_visitors(
    store: Store, now: str, *, max_dwell_minutes: int = DEFAULT_VISITOR_DWELL_MINUTES
) -> list[dict[str, object]]:
    """Signed-in visitors past the allowed dwell, longest first."""
    require_int("max_dwell_minutes", max_dwell_minutes, minimum=1)
    moment = datetime.fromisoformat(require_datetime("now", now))
    threshold = (moment - timedelta(minutes=max_dwell_minutes)).isoformat(timespec="seconds")
    return store.query(
        "SELECT * FROM visitors WHERE status = 'signed_in' AND signed_in_at < ? "
        "ORDER BY signed_in_at, code",
        (threshold,),
    )
