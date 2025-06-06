"""Timber dispatch: chip and mulch shipments, target assessment.

A shipment draws its stock lot down and stores its priced
cent components in the same transaction, so stock and money
always reconcile. Voiding a dispatched shipment returns its
weight; a delivered shipment is final.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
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
