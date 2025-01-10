"""Digestate, biogas and compost dispatch operations.

Checks and writes share one transaction so a tank cannot be
filled past capacity, a reading cannot name another
facility's tank, and a dispatch cannot draw compost the
windrow does not hold. Pure rules live in
:mod:`sortmark.organics_rules`; feedstock and windrow
operations live in :mod:`sortmark.organics`; reports live
in :mod:`sortmark.organics_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.organics_rules import (
    digestate_fill_bp,
    digestate_solids_kg,
    digestate_standing,
)
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record
from sortmark.validation import require_date


def fill_digestate(
    store: Store, registry: SpecRegistry, tank_id: int, *, litres: int, actor: str = "cli"
) -> dict[str, object]:
    """Add digestate to an in-service tank, refusing past capacity."""
    require_positive("litres", litres)
    with store.transaction():
        tank = get_record(store, registry, "digestate-tank", tank_id)
        if str(tank["status"]) != "in_service":
            raise ConflictError(f"digestate tank {tank['code']} is {tank['status']}")
        capacity = row_int(tank, "capacity_litres")
        current = row_int(tank, "current_litres")
        if current + litres > capacity:
            raise ConflictError(
                f"digestate tank {tank['code']} holds {current} of {capacity} litres, "
                f"cannot add {litres}"
            )
        updated = update_record(
            store,
            registry,
            "digestate-tank",
            tank_id,
            {"current_litres": current + litres},
            actor=actor,
        )
    return {
        "tank": updated,
        "fill_bp": digestate_fill_bp(capacity, current + litres),
        "standing": digestate_standing(capacity, current + litres),
    }


def empty_digestate(
    store: Store,
    registry: SpecRegistry,
    tank_id: int,
    *,
    emptied_on: str,
    litres: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Draw digestate down for land spreading, restamping the tank.

    Omitting litres empties the tank whole. The solids drawn
    are reported so spreading records carry dry matter, not
    just tanker volume.
    """
    require_date("emptied_on", emptied_on)
    with store.transaction():
        tank = get_record(store, registry, "digestate-tank", tank_id)
        if str(tank["status"]) not in ("in_service", "cleaning"):
            raise ConflictError(f"digestate tank {tank['code']} is {tank['status']}")
        if emptied_on < str(tank["emptied_on"]):
            raise ValidationError("emptied_on must not be before the last emptying")
        current = row_int(tank, "current_litres")
        drawn = current if litres is None else litres
        require_non_negative("litres", drawn)
        if drawn > current:
            raise ConflictError(
                f"digestate tank {tank['code']} holds {current} litres, cannot draw {drawn}"
            )
        updated = update_record(
            store,
            registry,
            "digestate-tank",
            tank_id,
            {"current_litres": current - drawn, "emptied_on": emptied_on},
            actor=actor,
        )
    return {
        "tank": updated,
        "drawn_litres": drawn,
        "solids_kg": digestate_solids_kg(drawn, row_int(tank, "solids_bp")),
    }
