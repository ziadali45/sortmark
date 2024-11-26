"""Glass cullet dispatch: shipments out of bunkers, target closing.

A shipment draws its bunker down and stores its priced cent
components in the same transaction, so stock and money always
reconcile. Voiding a dispatched shipment returns its weight;
a delivered shipment is final.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.glass import (
    bunker_headroom_kg,
    grade_accepts_colour,
    grade_limits_bp,
    price_cullet_shipment,
    recovery_rate_bp,
    recovery_shortfall_kg,
    require_bp,
    stock_after_kg,
    target_attainment_bp,
)
from sortmark.glass_ops import check_facility
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def dispatch_cullet_shipment(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    bunker_id: int,
    buyer: str,
    grade: str,
    shipped_on: str,
    net_kg: int,
    price_cents_per_tonne: int,
    contamination_bp: int = 0,
    haul_cents: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a priced cullet shipment from a bunker.

    The grade must accept the bunker colour, the bunker must
    hold the weight, and pricing deducts contamination past the
    grade allowance. Stock, price components and the shipment
    record land in one transaction.
    """
    require_date("shipped_on", shipped_on)
    require_positive("net_kg", net_kg)
    require_bp("contamination_bp", contamination_bp)
    require_non_negative("haul_cents", haul_cents)
    allowance_bp = grade_limits_bp(grade)[0]
    price = price_cullet_shipment(
        net_kg, price_cents_per_tonne, contamination_bp, allowance_bp, haul_cents
    )
    with store.transaction():
        bunker = get_record(store, registry, "cullet-bunker", bunker_id)
        check_facility(bunker, facility_id, "bunker")
        if str(bunker["status"]) != "open":
            raise ConflictError(f"bunker {bunker['code']} is {bunker['status']}")
        if not grade_accepts_colour(grade, str(bunker["colour"])):
            raise ConflictError(
                f"grade {grade} cannot draw {bunker['colour']} cullet from bunker {bunker['code']}"
            )
        stock = row_int(bunker, "stock_kg")
        if net_kg > stock:
            raise ConflictError(f"bunker {bunker['code']} holds {stock} kg, cannot ship {net_kg}")
        shipment = create_record(
            store,
            registry,
            "cullet-shipment",
            {
                "code": code,
                "facility_id": facility_id,
                "bunker_id": bunker_id,
                "buyer": buyer,
                "grade": grade,
                "shipped_on": shipped_on,
                "net_kg": net_kg,
                "price_cents_per_tonne": price_cents_per_tonne,
                "contamination_bp": contamination_bp,
                **price,
            },
            actor=actor,
        )
        bunker = update_record(
            store,
            registry,
            "cullet-bunker",
            bunker_id,
            {"stock_kg": stock_after_kg(stock, 0, net_kg)},
            actor=actor,
        )
    return {"shipment": shipment, "bunker": bunker, "price": price}


def deliver_cullet_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a dispatched shipment delivered; delivery is final."""
    with store.transaction():
        shipment = get_record(store, registry, "cullet-shipment", shipment_id)
        if str(shipment["status"]) != "dispatched":
            raise ConflictError(f"shipment {shipment['code']} is {shipment['status']}")
        delivered = transition_record(
            store, registry, "cullet-shipment", shipment_id, "delivered", actor=actor
        )
    return {"shipment": delivered, "net_cents": row_int(shipment, "net_cents")}


def void_cullet_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a dispatched shipment, returning weight to its bunker."""
    with store.transaction():
        shipment = get_record(store, registry, "cullet-shipment", shipment_id)
        if str(shipment["status"]) != "dispatched":
            raise ConflictError(f"shipment {shipment['code']} is {shipment['status']}")
        bunker_id = row_int(shipment, "bunker_id")
        bunker = get_record(store, registry, "cullet-bunker", bunker_id)
        headroom = bunker_headroom_kg(row_int(bunker, "capacity_kg"), row_int(bunker, "stock_kg"))
        net_kg = row_int(shipment, "net_kg")
        if net_kg > headroom:
            raise ConflictError(
                f"bunker {bunker['code']} has {headroom} kg headroom, cannot take back {net_kg}"
            )
        bunker = update_record(
            store,
            registry,
            "cullet-bunker",
            bunker_id,
            {"stock_kg": stock_after_kg(row_int(bunker, "stock_kg"), net_kg, 0)},
            actor=actor,
        )
        voided = transition_record(
            store, registry, "cullet-shipment", shipment_id, "void", actor=actor
        )
    return {"shipment": voided, "bunker": bunker}


def close_glass_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    inbound_kg: int,
    recovered_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Close a glass recovery target met or missed on actuals.

    Meeting the target means recovering at least the target
    share of inbound glass; attainment and the kilogram
    shortfall are reported either way so a miss is sized, not
    just named.
    """
    require_non_negative("inbound_kg", inbound_kg)
    require_non_negative("recovered_kg", recovered_kg)
    rate = recovery_rate_bp(recovered_kg, inbound_kg)
    with store.transaction():
        target = get_record(store, registry, "glass-target", target_id)
        if str(target["status"]) != "active":
            raise ConflictError(f"glass target {target['code']} is {target['status']}")
        target_bp = row_int(target, "target_bp")
        update_record(
            store,
            registry,
            "glass-target",
            target_id,
            {"inbound_kg": inbound_kg, "recovered_kg": recovered_kg},
            actor=actor,
        )
        outcome = "met" if rate >= target_bp else "missed"
        closed = transition_record(store, registry, "glass-target", target_id, outcome, actor=actor)
    return {
        "target": closed,
        "outcome": outcome,
        "recovery_bp": rate,
        "attainment_bp": target_attainment_bp(recovered_kg, inbound_kg, target_bp),
        "shortfall_kg": recovery_shortfall_kg(inbound_kg, target_bp, recovered_kg),
    }
