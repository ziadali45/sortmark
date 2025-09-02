"""Water maintenance: tank cleaning and leak repair."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import days_between, require_date
from sortmark.water_rules import leak_priority


def clean_tank(
    store: Store,
    registry: SpecRegistry,
    tank_id: int,
    *,
    cleaned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Clean a tank: empty it, restamp it, return it to service."""
    require_date("cleaned_on", cleaned_on)
    with store.transaction():
        tank = get_record(store, registry, "water-tank", tank_id)
        if str(tank["status"]) == "retired":
            raise ConflictError(f"tank {tank['code']} is retired")
        if cleaned_on < str(tank["cleaned_on"]):
            raise ValidationError("cleaned_on must not be before the last cleaning")
        if str(tank["status"]) == "in_service":
            transition_record(store, registry, "water-tank", tank_id, "cleaning", actor=actor)
        update_record(
            store,
            registry,
            "water-tank",
            tank_id,
            {"current_litres": 0, "cleaned_on": cleaned_on},
            actor=actor,
        )
        return transition_record(store, registry, "water-tank", tank_id, "in_service", actor=actor)


def repair_leak(
    store: Store,
    registry: SpecRegistry,
    leak_id: int,
    *,
    repaired_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Repair an open leak, reporting the water it stood to lose."""
    require_date("repaired_on", repaired_on)
    with store.transaction():
        leak = get_record(store, registry, "leak-report", leak_id)
        if str(leak["status"]) not in ("reported", "investigating"):
            raise ConflictError(f"leak {leak['code']} is {leak['status']}")
        days_open = days_between(
            "reported_on", str(leak["reported_on"]), "repaired_on", repaired_on
        )
        if days_open < 0:
            raise ValidationError("repaired_on must not be before reported_on")
        update_record(
            store, registry, "leak-report", leak_id, {"repaired_on": repaired_on}, actor=actor
        )
        repaired = transition_record(
            store, registry, "leak-report", leak_id, "repaired", actor=actor
        )
    return {
        "leak": repaired,
        "days_open": days_open,
        "litres_lost": row_int(leak, "loss_litres_per_day") * days_open,
        "priority": leak_priority(
            str(leak["severity"]), row_int(leak, "loss_litres_per_day"), days_open
        ),
    }
