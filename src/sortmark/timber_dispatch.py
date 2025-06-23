"""Timber dispatch: chip and mulch shipments, target assessment.

A shipment draws its stock lot down and stores its priced
cent components in the same transaction, so stock and money
always reconcile. Voiding a dispatched shipment returns its
weight; a delivered shipment is final.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int, summary_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber import (
    biomass_energy_mj,
    dry_weight_g,
    energy_value_cents,
    lot_headroom_g,
    price_mulch_sale,
    price_timber_shipment,
    require_bp,
    stock_after_g,
    target_attainment_bp,
    target_standing,
)
from sortmark.timber_ops import check_facility
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

_LOT_ENTITY = {"chip": "chip-lot", "mulch": "mulch-lot"}
_LOT_FIELD = {"chip": "chip_lot_id", "mulch": "mulch_lot_id"}


def dispatch_biomass_shipment(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    product: str,
    stock_lot_id: int,
    buyer: str,
    shipped_on: str,
    net_g: int,
    moisture_bp: int,
    contamination_bp: int = 0,
    price_cents_per_tonne: int | None = None,
    haul_cents: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a priced chip or mulch shipment from stock.

    The lot must be available at this facility and hold the
    weight. Price follows the lot source: the base chip price
    or the mulch price unless an agreed price overrides it,
    billable weight corrected to the source target moisture,
    and a deduction for contamination past the source
    allowance. Chip also carries its exact energy value in
    megajoules and cents at the source energy rate. Stock,
    price components and the shipment record land in one
    transaction; a lot drawn to its last gram is depleted.
    """
    require_date("shipped_on", shipped_on)
    if product not in _LOT_ENTITY:
        raise ValidationError(f"unknown product {product}")
    require_positive("net_g", net_g)
    require_bp("moisture_bp", moisture_bp)
    require_bp("contamination_bp", contamination_bp)
    require_non_negative("haul_cents", haul_cents)
    if price_cents_per_tonne is not None:
        require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    entity = _LOT_ENTITY[product]
    with store.transaction():
        lot = get_record(store, registry, entity, stock_lot_id)
        check_facility(lot, facility_id, f"{product} lot")
        if str(lot["status"]) != "available":
            raise ConflictError(f"{product} lot {lot['code']} is {lot['status']}")
        stock = row_int(lot, "stock_g")
        if net_g > stock:
            raise ConflictError(f"{product} lot {lot['code']} holds {stock} g, cannot ship {net_g}")
        source = get_record(store, registry, "timber-source", row_int(lot, "source_id"))
        default_price = row_int(
            source,
            "base_price_cents_per_tonne" if product == "chip" else "mulch_price_cents_per_tonne",
        )
        price_per_tonne = default_price if price_cents_per_tonne is None else price_cents_per_tonne
        price_fn = price_timber_shipment if product == "chip" else price_mulch_sale
        price = price_fn(
            net_g,
            moisture_bp,
            row_int(source, "target_moisture_bp"),
            price_per_tonne,
            contamination_bp,
            row_int(source, "contamination_limit_bp"),
            haul_cents,
        )
        ash_bp = row_int(lot, "ash_bp") if product == "chip" else 0
        energy_mj = biomass_energy_mj(price["dry_g"], ash_bp) if product == "chip" else 0
        shipment = create_record(
            store,
            registry,
            "biomass-shipment",
            {
                "code": code,
                "facility_id": facility_id,
                _LOT_FIELD[product]: stock_lot_id,
                "product": product,
                "buyer": buyer,
                "shipped_on": shipped_on,
                "net_g": net_g,
                "moisture_bp": moisture_bp,
                "contamination_bp": contamination_bp,
                "ash_bp": ash_bp,
                "energy_mj": energy_mj,
                "price_cents_per_tonne": price_per_tonne,
                **price,
            },
            actor=actor,
        )
        remaining = stock_after_g(stock, 0, net_g)
        lot = update_record(
            store,
            registry,
            entity,
            stock_lot_id,
            {"stock_g": remaining, "dry_g": dry_weight_g(remaining, row_int(lot, "moisture_bp"))},
            actor=actor,
        )
        if remaining == 0:
            lot = transition_record(store, registry, entity, stock_lot_id, "depleted", actor=actor)
    return {
        "shipment": shipment,
        "stock_lot": lot,
        "price": price,
        "energy_mj": energy_mj,
        "energy_cents": energy_value_cents(energy_mj, row_int(source, "energy_cents_per_gj")),
    }


def deliver_biomass_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a dispatched shipment delivered; delivery is final."""
    with store.transaction():
        shipment = get_record(store, registry, "biomass-shipment", shipment_id)
        if str(shipment["status"]) != "dispatched":
            raise ConflictError(f"shipment {shipment['code']} is {shipment['status']}")
        delivered = transition_record(
            store, registry, "biomass-shipment", shipment_id, "delivered", actor=actor
        )
    return {"shipment": delivered, "net_cents": row_int(shipment, "net_cents")}


def void_biomass_shipment(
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
        shipment = get_record(store, registry, "biomass-shipment", shipment_id)
        if str(shipment["status"]) != "dispatched":
            raise ConflictError(f"shipment {shipment['code']} is {shipment['status']}")
        product = str(shipment["product"])
        entity = _LOT_ENTITY[product]
        stock_lot_id = row_int(shipment, _LOT_FIELD[product])
        lot = get_record(store, registry, entity, stock_lot_id)
        if str(lot["status"]) not in ("available", "depleted"):
            raise ConflictError(f"{product} lot {lot['code']} is {lot['status']}")
        headroom = lot_headroom_g(row_int(lot, "capacity_g"), row_int(lot, "stock_g"))
        net_g = row_int(shipment, "net_g")
        if net_g > headroom:
            raise ConflictError(
                f"{product} lot {lot['code']} has {headroom} g headroom, cannot take back {net_g}"
            )
        restored = stock_after_g(row_int(lot, "stock_g"), net_g, 0)
        lot = update_record(
            store,
            registry,
            entity,
            stock_lot_id,
            {"stock_g": restored, "dry_g": dry_weight_g(restored, row_int(lot, "moisture_bp"))},
            actor=actor,
        )
        if str(lot["status"]) == "depleted":
            lot = transition_record(store, registry, entity, stock_lot_id, "available", actor=actor)
        voided = transition_record(
            store, registry, "biomass-shipment", shipment_id, "void", actor=actor
        )
    return {"shipment": voided, "stock_lot": lot}


def assess_timber_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Assess a target from accepted lots received in period.

    Achieved weight is summed in SQL over accepted and
    chipped lots at the target facility between its start and
    end dates, attainment is floored basis points of the
    target, and both are stored on the target in the same
    transaction that read them.
    """
    with store.transaction():
        target = get_record(store, registry, "timber-target", target_id)
        if str(target["status"]) != "open":
            raise ConflictError(f"target {target['code']} is {target['status']}")
        row = store.query_one(
            "SELECT COALESCE(SUM(net_g), 0) AS achieved_g FROM timber_lots "
            "WHERE facility_id = ? AND status IN ('accepted', 'chipped') "
            "AND received_on BETWEEN ? AND ?",
            (row_int(target, "facility_id"), str(target["starts_on"]), str(target["ends_on"])),
        )
        achieved_g = summary_int(row, "achieved_g")
        attainment_bp = target_attainment_bp(achieved_g, row_int(target, "target_g"))
        target = update_record(
            store,
            registry,
            "timber-target",
            target_id,
            {"achieved_g": achieved_g, "attainment_bp": attainment_bp},
            actor=actor,
        )
    return {
        "target": target,
        "achieved_g": achieved_g,
        "attainment_bp": attainment_bp,
        "standing": target_standing(attainment_bp),
    }


def close_timber_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Close an open target after its final assessment."""
    with store.transaction():
        target = get_record(store, registry, "timber-target", target_id)
        if str(target["status"]) != "open":
            raise ConflictError(f"target {target['code']} is {target['status']}")
        closed = transition_record(
            store, registry, "timber-target", target_id, "closed", actor=actor
        )
    return {"target": closed, "attainment_bp": row_int(target, "attainment_bp")}
