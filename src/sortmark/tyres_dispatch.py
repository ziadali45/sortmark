"""Rubber shipment dispatch: planning and loading crumb lots.

A shipment is planned against a stored crumb lot at an
agreed price, then dispatched in one transaction with its
lot, so a lot ships exactly once and the margin against the
lot valuation is visible before it loads. Shredding, crumb
production and targets live in :mod:`sortmark.tyres_ops`,
which re-exports these operations.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.tyres import (
    margin_bp,
    margin_cents,
    price_cents_per_tonne,
    shipment_value_cents,
)
from sortmark.validation import require_date


def plan_rubber_shipment(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    planned_on: str,
    weight_grams: int,
    price_cents_per_kg: int,
    product_kind: str = "crumb",
    crumb_lot_id: int | None = None,
    party_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Plan a shipment, optionally against a stored crumb lot.

    Weight cannot pass the lot it ships from, the agreed
    price is fixed at planning, and the margin against the
    lot value is reported so a shipment planned below the
    lot valuation is visible before it loads.
    """
    require_date("planned_on", planned_on)
    require_positive("weight_grams", weight_grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    total = shipment_value_cents(weight_grams, price_cents_per_kg)
    with store.transaction():
        lot_total = 0
        if crumb_lot_id is not None:
            lot = get_record(store, registry, "crumb-lot", crumb_lot_id)
            require_at_facility(lot, facility_id, "crumb lot")
            if str(lot["status"]) != "stored":
                raise ConflictError(f"crumb lot {lot['code']} is {lot['status']}")
            if weight_grams > row_int(lot, "weight_grams"):
                raise ConflictError(
                    f"crumb lot {lot['code']} holds {row_int(lot, 'weight_grams')} "
                    f"grams, cannot ship {weight_grams}"
                )
            lot_total = row_int(lot, "total_cents")
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "product_kind": product_kind,
            "planned_on": planned_on,
            "weight_grams": weight_grams,
            "price_cents_per_kg": price_cents_per_kg,
            "total_cents": total,
        }
        if crumb_lot_id is not None:
            values["crumb_lot_id"] = crumb_lot_id
        if party_id is not None:
            values["party_id"] = party_id
        shipment = create_record(store, registry, "rubber-shipment", values, actor=actor)
    return {
        "shipment": shipment,
        "weight_grams": weight_grams,
        "price_cents_per_kg": price_cents_per_kg,
        "price_cents_per_tonne": price_cents_per_tonne(price_cents_per_kg),
        "total_cents": total,
        "margin_cents": margin_cents(total, lot_total),
        "margin_bp": margin_bp(total, lot_total),
    }


def dispatch_rubber_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a planned shipment and ship its crumb lot.

    A planned shipment passes through loaded to dispatched
    in one transaction with its crumb lot moving to shipped,
    so a dispatched shipment always shows the lot that left
    with it and a lot ships exactly once.
    """
    with store.transaction():
        shipment = get_record(store, registry, "rubber-shipment", shipment_id)
        if str(shipment["status"]) not in ("planned", "loaded"):
            raise ConflictError(f"rubber shipment {shipment['code']} is {shipment['status']}")
        lot_id = shipment.get("crumb_lot_id")
        lot: dict[str, object] | None = None
        if isinstance(lot_id, int):
            lot = get_record(store, registry, "crumb-lot", lot_id)
            if str(lot["status"]) != "stored":
                raise ConflictError(f"crumb lot {lot['code']} is {lot['status']}")
        if str(shipment["status"]) == "planned":
            transition_record(
                store, registry, "rubber-shipment", shipment_id, "loaded", actor=actor
            )
        shipment = transition_record(
            store, registry, "rubber-shipment", shipment_id, "dispatched", actor=actor
        )
        if lot is not None and isinstance(lot_id, int):
            lot = transition_record(store, registry, "crumb-lot", lot_id, "shipped", actor=actor)
    return {
        "shipment": shipment,
        "lot": lot,
        "weight_grams": row_int(shipment, "weight_grams"),
        "total_cents": row_int(shipment, "total_cents"),
    }
