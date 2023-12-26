"""Standalone transport-unit movements: empty running and staging.

A movement without a booking repositions a trailer or container.
Recording one moves the unit to in_transit with it; arriving
frees the unit. Both steps are single transactions through the
record engine, and unit status only ever changes by transition.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def record_unit_movement(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a standalone unit repositioning move, in transit.

    Empty running (returning a trailer, staging a container) is a
    movement without a booking. The unit must be available; it
    moves to in_transit with the movement in one transaction.
    """
    unit = get_record(store, registry, "transport-unit", row_int(values, "unit_id"))
    if unit["status"] != "available":
        raise ConflictError(f"transport unit {unit['code']} is {unit['status']}")
    if str(values["from_location"]) == str(values["to_location"]):
        raise ValidationError("from_location and to_location must differ")
    with store.transaction():
        movement = create_record(store, registry, "unit-movement", values, actor=actor)
        transition_record(
            store, registry, "transport-unit", row_int(unit, "id"), "loading", actor=actor
        )
        transition_record(
            store, registry, "transport-unit", row_int(unit, "id"), "in_transit", actor=actor
        )
        return transition_record(
            store, registry, "unit-movement", row_int(movement, "id"), "in_transit", actor=actor
        )


def arrive_unit_movement(
    store: Store,
    registry: SpecRegistry,
    movement_id: int,
    *,
    arrived_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Arrive an in-transit movement and free its unit."""
    require_date("arrived_on", arrived_on)
    movement = get_record(store, registry, "unit-movement", movement_id)
    if movement["status"] != "in_transit":
        raise ConflictError(f"movement {movement['code']} is {movement['status']}")
    if arrived_on < str(movement["moved_on"]):
        raise ValidationError("arrived_on is before moved_on")
    with store.transaction():
        transition_record(store, registry, "unit-movement", movement_id, "arrived", actor=actor)
        arrived = update_record(
            store,
            registry,
            "unit-movement",
            movement_id,
            {"arrived_on": arrived_on},
            actor=actor,
        )
        unit = get_record(store, registry, "transport-unit", row_int(movement, "unit_id"))
        if unit["status"] == "in_transit":
            transition_record(
                store, registry, "transport-unit", row_int(unit, "id"), "available", actor=actor
            )
    return arrived
