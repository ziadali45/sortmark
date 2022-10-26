"""Gate operations: passes, vehicle movements and visitors.

A pass is drafted, issued for a date window, then expires or is
revoked. Vehicles check in and out over the weighbridge: gross
weight must cover the tare and the payload must fit the rated
capacity, and every movement lands in ``gate_movements``. Visitors
sign in against an active host and out again; anyone still signed
in past the allowed dwell is overdue.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.records import get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date, require_int

DEFAULT_VISITOR_DWELL_MINUTES = 480


def pass_valid_on(gate_pass: dict[str, object], on_date: str) -> bool:
    """An issued pass whose window contains ``on_date`` (inclusive)."""
    require_date("on_date", on_date)
    return gate_pass["status"] == "issued" and str(gate_pass["valid_from"]) <= on_date <= str(
        gate_pass["valid_to"]
    )


def issue_gate_pass(
    store: Store, registry: SpecRegistry, pass_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Issue a drafted pass after window and facility checks."""
    require_date("on_date", on_date)
    gate_pass = get_record(store, registry, "gate-pass", pass_id)
    if str(gate_pass["valid_from"]) > str(gate_pass["valid_to"]):
        raise ConflictError(f"gate pass {gate_pass['code']} window ends before it starts")
    if str(gate_pass["valid_to"]) < on_date:
        raise ConflictError(f"gate pass {gate_pass['code']} window already ended")
    facility = get_record(store, registry, "facility", int(str(gate_pass["facility_id"])))
    if facility["status"] != "active":
        raise ConflictError(f"facility {facility['code']} is not active")
    return transition_record(store, registry, "gate-pass", pass_id, "issued", actor=actor)


def revoke_gate_pass(
    store: Store, registry: SpecRegistry, pass_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    return transition_record(store, registry, "gate-pass", pass_id, "revoked", actor=actor)


def expire_gate_passes(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> list[int]:
    """Expire every issued pass whose window ended before ``on_date``."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id FROM gate_passes WHERE status = 'issued' AND valid_to < ? ORDER BY id",
        (on_date,),
    )
    expired: list[int] = []
    for row in rows:
        pass_id = int(str(row["id"]))
        transition_record(store, registry, "gate-pass", pass_id, "expired", actor=actor)
        expired.append(pass_id)
    return expired


def passes_expiring_within(store: Store, on_date: str, within_days: int) -> list[dict[str, object]]:
    """Issued passes expiring in the next ``within_days`` days."""
    require_date("on_date", on_date)
    require_int("within_days", within_days, minimum=0)
    return store.query(
        "SELECT * FROM gate_passes WHERE status = 'issued' "
        "AND valid_to BETWEEN ? AND date(?, '+' || ? || ' days') "
        "ORDER BY valid_to, code",
        (on_date, on_date, within_days),
    )


def active_passes(store: Store, facility_id: int, on_date: str) -> list[dict[str, object]]:
    """Passes usable at a facility on a date."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT * FROM gate_passes WHERE facility_id = ? AND status = 'issued' "
        "AND valid_from <= ? AND valid_to >= ? ORDER BY code",
        (facility_id, on_date, on_date),
    )
