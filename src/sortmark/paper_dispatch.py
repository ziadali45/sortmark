"""Paper dispatch: shipments out of fibre lots, reject removal.

A shipment draws its fibre lot down and stores its priced
cent components in the same transaction, so stock and money
always reconcile. Voiding a dispatched shipment returns its
weight; a delivered shipment is final.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.paper import (
    dry_weight_g,
    lot_headroom_g,
    price_paper_shipment,
    require_bp,
    stock_after_g,
)
from sortmark.paper_ops import check_facility
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def dispatch_paper_shipment(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    fibre_lot_id: int,
    buyer: str,
    shipped_on: str,
    net_g: int,
    moisture_bp: int,
    prohibitives_bp: int = 0,
    price_cents_per_tonne: int | None = None,
    haul_cents: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a priced paper shipment from a fibre lot.

    The lot must be available at this facility and hold the
    weight. Price follows the lot grade: the base price unless
    an agreed price overrides it, billable weight corrected to
    the grade target moisture, and a deduction for prohibitives
    past the grade allowance. Stock, price components and the
    shipment record land in one transaction; a lot drawn to
    its last gram moves to depleted.
    """
    require_date("shipped_on", shipped_on)
    require_positive("net_g", net_g)
    require_bp("moisture_bp", moisture_bp)
    require_bp("prohibitives_bp", prohibitives_bp)
    require_non_negative("haul_cents", haul_cents)
    if price_cents_per_tonne is not None:
        require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    with store.transaction():
        lot = get_record(store, registry, "fibre-lot", fibre_lot_id)
        check_facility(lot, facility_id, "fibre lot")
        if str(lot["status"]) != "available":
            raise ConflictError(f"fibre lot {lot['code']} is {lot['status']}")
        stock = row_int(lot, "stock_g")
        if net_g > stock:
            raise ConflictError(f"fibre lot {lot['code']} holds {stock} g, cannot ship {net_g}")
        grade = get_record(store, registry, "paper-grade", row_int(lot, "grade_id"))
        price_per_tonne = (
            row_int(grade, "base_price_cents_per_tonne")
            if price_cents_per_tonne is None
            else price_cents_per_tonne
        )
        price = price_paper_shipment(
            net_g,
            moisture_bp,
            row_int(grade, "target_moisture_bp"),
            price_per_tonne,
            prohibitives_bp,
            row_int(grade, "prohibitives_limit_bp"),
            haul_cents,
        )
        shipment = create_record(
            store,
            registry,
            "paper-shipment",
            {
                "code": code,
                "facility_id": facility_id,
                "fibre_lot_id": fibre_lot_id,
                "buyer": buyer,
                "shipped_on": shipped_on,
                "net_g": net_g,
                "moisture_bp": moisture_bp,
                "prohibitives_bp": prohibitives_bp,
                "price_cents_per_tonne": price_per_tonne,
                **price,
            },
            actor=actor,
        )
        remaining = stock_after_g(stock, 0, net_g)
        lot = update_record(
            store,
            registry,
            "fibre-lot",
            fibre_lot_id,
            {"stock_g": remaining, "dry_g": dry_weight_g(remaining, row_int(lot, "moisture_bp"))},
            actor=actor,
        )
        if remaining == 0:
            lot = transition_record(
                store, registry, "fibre-lot", fibre_lot_id, "depleted", actor=actor
            )
    return {"shipment": shipment, "fibre_lot": lot, "price": price}


def deliver_paper_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a dispatched shipment delivered; delivery is final."""
    with store.transaction():
        shipment = get_record(store, registry, "paper-shipment", shipment_id)
        if str(shipment["status"]) != "dispatched":
            raise ConflictError(f"shipment {shipment['code']} is {shipment['status']}")
        delivered = transition_record(
            store, registry, "paper-shipment", shipment_id, "delivered", actor=actor
        )
    return {"shipment": delivered, "net_cents": row_int(shipment, "net_cents")}


def void_paper_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a dispatched shipment, returning weight to its lot.

    The returned weight must still fit the lot capacity, and a
    depleted lot reopens to available, all in the transaction
    that voids the shipment.
    """
    with store.transaction():
        shipment = get_record(store, registry, "paper-shipment", shipment_id)
        if str(shipment["status"]) != "dispatched":
            raise ConflictError(f"shipment {shipment['code']} is {shipment['status']}")
        fibre_lot_id = row_int(shipment, "fibre_lot_id")
        lot = get_record(store, registry, "fibre-lot", fibre_lot_id)
        if str(lot["status"]) not in ("available", "depleted"):
            raise ConflictError(f"fibre lot {lot['code']} is {lot['status']}")
        headroom = lot_headroom_g(row_int(lot, "capacity_g"), row_int(lot, "stock_g"))
        net_g = row_int(shipment, "net_g")
        if net_g > headroom:
            raise ConflictError(
                f"fibre lot {lot['code']} has {headroom} g headroom, cannot take back {net_g}"
            )
        restored = stock_after_g(row_int(lot, "stock_g"), net_g, 0)
        lot = update_record(
            store,
            registry,
            "fibre-lot",
            fibre_lot_id,
            {"stock_g": restored, "dry_g": dry_weight_g(restored, row_int(lot, "moisture_bp"))},
            actor=actor,
        )
        if str(lot["status"]) == "depleted":
            lot = transition_record(
                store, registry, "fibre-lot", fibre_lot_id, "available", actor=actor
            )
        voided = transition_record(
            store, registry, "paper-shipment", shipment_id, "void", actor=actor
        )
    return {"shipment": voided, "fibre_lot": lot}


def remove_reject_load(
    store: Store,
    registry: SpecRegistry,
    reject_load_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a pending reject load removed from the plant."""
    with store.transaction():
        load = get_record(store, registry, "reject-load", reject_load_id)
        if str(load["status"]) != "pending":
            raise ConflictError(f"reject load {load['code']} is {load['status']}")
        removed = transition_record(
            store, registry, "reject-load", reject_load_id, "removed", actor=actor
        )
    return {"reject_load": removed, "disposal_cents": row_int(load, "disposal_cents")}
