"""Plastics shipments: planning and dispatch."""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.plastics import (
    margin_bp,
    margin_cents,
    price_cents_per_tonne,
    shipment_value_cents,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def plan_plastic_shipment(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    planned_on: str,
    weight_kg: int,
    price_cents_per_kg: int,
    pellet_lot_id: int | None = None,
    party_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Plan a shipment, optionally against a stored pellet lot.

    Weight cannot pass the lot it ships from, the agreed
    price is fixed at planning, and the margin against the
    lot value is reported so a shipment planned below the
    lot's own valuation is visible before it loads.
    """
    require_date("planned_on", planned_on)
    require_positive("weight_kg", weight_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    total = shipment_value_cents(weight_kg, price_cents_per_kg)
    with store.transaction():
        lot_total = 0
        if pellet_lot_id is not None:
            lot = get_record(store, registry, "pellet-lot", pellet_lot_id)
            require_at_facility(lot, facility_id, "pellet lot")
            if str(lot["status"]) != "stored":
                raise ConflictError(f"pellet lot {lot['code']} is {lot['status']}")
            if weight_kg > row_int(lot, "weight_kg"):
                raise ConflictError(
                    f"pellet lot {lot['code']} holds {row_int(lot, 'weight_kg')} kg, "
                    f"cannot ship {weight_kg}"
                )
            lot_total = row_int(lot, "total_cents")
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "planned_on": planned_on,
            "weight_kg": weight_kg,
            "price_cents_per_kg": price_cents_per_kg,
            "total_cents": total,
        }
        if pellet_lot_id is not None:
            values["pellet_lot_id"] = pellet_lot_id
        if party_id is not None:
            values["party_id"] = party_id
        shipment = create_record(store, registry, "plastic-shipment", values, actor=actor)
    return {
        "shipment": shipment,
        "weight_kg": weight_kg,
        "price_cents_per_kg": price_cents_per_kg,
        "price_cents_per_tonne": price_cents_per_tonne(price_cents_per_kg),
        "total_cents": total,
        "margin_cents": margin_cents(total, lot_total),
        "margin_bp": margin_bp(total, lot_total),
    }


def dispatch_plastic_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a planned shipment and ship its pellet lot.

    A planned shipment passes through loaded to dispatched
    in one transaction with its pellet lot moving to
    shipped, so a dispatched shipment always shows the lot
    that left with it and a lot ships exactly once.
    """
    with store.transaction():
        shipment = get_record(store, registry, "plastic-shipment", shipment_id)
        if str(shipment["status"]) not in ("planned", "loaded"):
            raise ConflictError(f"plastic shipment {shipment['code']} is {shipment['status']}")
        lot_id = shipment.get("pellet_lot_id")
        lot: dict[str, object] | None = None
        if isinstance(lot_id, int):
            lot = get_record(store, registry, "pellet-lot", lot_id)
            if str(lot["status"]) != "stored":
                raise ConflictError(f"pellet lot {lot['code']} is {lot['status']}")
        if str(shipment["status"]) == "planned":
            transition_record(
                store, registry, "plastic-shipment", shipment_id, "loaded", actor=actor
            )
        shipment = transition_record(
            store, registry, "plastic-shipment", shipment_id, "dispatched", actor=actor
        )
        if lot is not None and isinstance(lot_id, int):
            lot = transition_record(store, registry, "pellet-lot", lot_id, "shipped", actor=actor)
    return {
        "shipment": shipment,
        "lot": lot,
        "weight_kg": row_int(shipment, "weight_kg"),
        "total_cents": row_int(shipment, "total_cents"),
    }
