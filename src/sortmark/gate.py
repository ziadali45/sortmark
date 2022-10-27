"""Gate operations: passes, vehicle movements and visitors.

Vehicles check in/out over the weighbridge (gross must cover tare,
payload must fit capacity) and every movement lands in
``gate_movements``. Visitors sign in against an active host.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sortmark.audit import record_audit
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date, require_datetime, require_int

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


def payload_kg(gross_kg: int, tare_kg: int, capacity_kg: int) -> int:
    """Weighbridge payload with tare and capacity checks, exact kg."""
    require_int("gross_kg", gross_kg, minimum=0)
    require_int("tare_kg", tare_kg, minimum=0)
    require_int("capacity_kg", capacity_kg, minimum=0)
    if gross_kg < tare_kg:
        raise ValidationError(f"gross_kg {gross_kg} is below tare_kg {tare_kg}")
    payload = gross_kg - tare_kg
    if payload > capacity_kg:
        raise ConflictError(f"payload {payload} kg exceeds capacity {capacity_kg} kg")
    return payload


def _record_movement(
    store: Store,
    *,
    facility_id: int,
    vehicle_id: int,
    pass_id: int | None,
    direction: str,
    gross_kg: int,
    payload: int,
    moved_at: str,
    actor: str,
) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO gate_movements (facility_id, vehicle_id, pass_id, direction, "
            "gross_kg, payload_kg, moved_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (facility_id, vehicle_id, pass_id, direction, gross_kg, payload, moved_at),
        )
        record_audit(
            conn,
            actor=actor,
            action=f"gate_{direction}",
            entity="vehicle",
            record_id=vehicle_id,
            detail={"facility_id": facility_id, "gross_kg": gross_kg, "payload_kg": payload},
        )


def check_in_vehicle(
    store: Store,
    registry: SpecRegistry,
    vehicle_id: int,
    facility_id: int,
    *,
    gross_kg: int,
    at: str,
    pass_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Check a vehicle in over the weighbridge, optionally on a pass."""
    moved_at = require_datetime("at", at)
    vehicle = get_record(store, registry, "vehicle", vehicle_id)
    if vehicle["status"] != "off_site":
        raise ConflictError(f"vehicle {vehicle['code']} is already on site")
    facility = get_record(store, registry, "facility", facility_id)
    if facility["status"] != "active":
        raise ConflictError(f"facility {facility['code']} is not active")
    if pass_id is not None:
        gate_pass = get_record(store, registry, "gate-pass", pass_id)
        if int(str(gate_pass["facility_id"])) != facility_id:
            raise ConflictError(f"gate pass {gate_pass['code']} is for another facility")
        if not pass_valid_on(gate_pass, moved_at[:10]):
            raise ConflictError(f"gate pass {gate_pass['code']} is not valid on {moved_at[:10]}")
    payload = payload_kg(gross_kg, int(str(vehicle["tare_kg"])), int(str(vehicle["capacity_kg"])))
    update_record(
        store,
        registry,
        "vehicle",
        vehicle_id,
        {
            "facility_id": facility_id,
            "last_gross_kg": gross_kg,
            "last_payload_kg": payload,
            "checked_in_at": moved_at,
            "checked_out_at": "",
        },
        actor=actor,
    )
    updated = transition_record(store, registry, "vehicle", vehicle_id, "on_site", actor=actor)
    _record_movement(
        store,
        facility_id=facility_id,
        vehicle_id=vehicle_id,
        pass_id=pass_id,
        direction="in",
        gross_kg=gross_kg,
        payload=payload,
        moved_at=moved_at,
        actor=actor,
    )
    return updated


def check_out_vehicle(
    store: Store,
    registry: SpecRegistry,
    vehicle_id: int,
    *,
    gross_kg: int,
    at: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Check a vehicle out; it must be on site and leave after arrival."""
    moved_at = require_datetime("at", at)
    vehicle = get_record(store, registry, "vehicle", vehicle_id)
    if vehicle["status"] != "on_site":
        raise ConflictError(f"vehicle {vehicle['code']} is not on site")
    if moved_at < str(vehicle["checked_in_at"]):
        raise ValidationError("check-out time precedes check-in time")
    payload = payload_kg(gross_kg, int(str(vehicle["tare_kg"])), int(str(vehicle["capacity_kg"])))
    update_record(
        store,
        registry,
        "vehicle",
        vehicle_id,
        {"last_gross_kg": gross_kg, "last_payload_kg": payload, "checked_out_at": moved_at},
        actor=actor,
    )
    updated = transition_record(store, registry, "vehicle", vehicle_id, "off_site", actor=actor)
    _record_movement(
        store,
        facility_id=int(str(vehicle["facility_id"])),
        vehicle_id=vehicle_id,
        pass_id=None,
        direction="out",
        gross_kg=gross_kg,
        payload=payload,
        moved_at=moved_at,
        actor=actor,
    )
    return updated


def vehicles_on_site(store: Store, facility_id: int) -> list[dict[str, object]]:
    return store.query(
        "SELECT * FROM vehicles WHERE facility_id = ? AND status = 'on_site' "
        "ORDER BY checked_in_at, code",
        (facility_id,),
    )


def sign_in_visitor(
    store: Store, registry: SpecRegistry, visitor_id: int, *, at: str, actor: str = "cli"
) -> dict[str, object]:
    """Sign an expected visitor in against an active host user."""
    signed_in_at = require_datetime("at", at)
    visitor = get_record(store, registry, "visitor", visitor_id)
    host = get_record(store, registry, "user", int(str(visitor["host_user_id"])))
    if host["status"] != "active":
        raise ConflictError(f"host {host['code']} is not active")
    update_record(
        store, registry, "visitor", visitor_id, {"signed_in_at": signed_in_at}, actor=actor
    )
    return transition_record(store, registry, "visitor", visitor_id, "signed_in", actor=actor)


def sign_out_visitor(
    store: Store, registry: SpecRegistry, visitor_id: int, *, at: str, actor: str = "cli"
) -> dict[str, object]:
    signed_out_at = require_datetime("at", at)
    visitor = get_record(store, registry, "visitor", visitor_id)
    if visitor["status"] == "signed_in" and signed_out_at < str(visitor["signed_in_at"]):
        raise ValidationError("sign-out time precedes sign-in time")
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
