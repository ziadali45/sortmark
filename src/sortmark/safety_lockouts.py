"""Lockout-tagout operations: applying and releasing locks.

A second applied lock on one machine is refused: the first
lock owns the machine until its holder releases it. The
equipment moves to maintenance and back in the same
transaction as the lock, so a locked machine never still
shows operational. Permits, risk and incidents live in
:mod:`sortmark.safety`, which re-exports these operations.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, drop_none, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def active_lockout(store: Store, equipment_id: int) -> dict[str, object] | None:
    """The applied lockout on one machine, if any."""
    return store.query_one(
        "SELECT * FROM lockout_tagouts WHERE equipment_id = ? AND status = 'applied' "
        "ORDER BY id LIMIT 1",
        (equipment_id,),
    )


def apply_lockout(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Lock a machine out and move it to maintenance, atomically.

    A second applied lock on the same equipment is refused: the
    first lock owns the machine until its holder releases it. The
    equipment status change rides in the same transaction, so a
    failed lock never strands a machine in maintenance (or the
    reverse, a locked machine still showing operational).
    """
    equipment_id = row_int(values, "equipment_id")
    equipment = get_record(store, registry, "equipment", equipment_id)
    existing = active_lockout(store, equipment_id)
    if existing is not None:
        raise ConflictError(
            f"equipment {equipment['code']} is already locked out by {existing['code']}"
        )
    prepared = drop_none(values)
    prepared["applied_on"] = require_date("applied_on", values["applied_on"])
    with store.transaction():
        lockout = create_record(store, registry, "lockout-tagout", prepared, actor=actor)
        if equipment["status"] == "operational":
            transition_record(
                store, registry, "equipment", equipment_id, "maintenance", actor=actor
            )
        return lockout


def release_lockout(
    store: Store,
    registry: SpecRegistry,
    lockout_id: int,
    *,
    released_on: str,
    released_by: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Release a lock and return the machine to service, atomically.

    The release cannot predate the application, and the equipment
    only returns to operational when no other applied lock remains
    on it.
    """
    require_date("released_on", released_on)
    lockout = get_record(store, registry, "lockout-tagout", lockout_id)
    if released_on < str(lockout["applied_on"]):
        raise ValidationError("released_on must not be before applied_on")
    equipment_id = row_int(lockout, "equipment_id")
    with store.transaction():
        update_record(
            store,
            registry,
            "lockout-tagout",
            lockout_id,
            {"released_on": released_on, "released_by": released_by},
            actor=actor,
        )
        released = transition_record(
            store, registry, "lockout-tagout", lockout_id, "released", actor=actor
        )
        equipment = get_record(store, registry, "equipment", equipment_id)
        if equipment["status"] == "maintenance" and active_lockout(store, equipment_id) is None:
            transition_record(
                store, registry, "equipment", equipment_id, "operational", actor=actor
            )
        return released
