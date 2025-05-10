"""Tyre operations: shredding, crumb lots, shipments, targets.

Each operation checks status and facility inside the same
transaction as its writes and audit rows, so a lot cannot be
shredded twice, recovered product cannot pass the grams that
were shredded, and a crumb price is the source price that was
active when the lot was produced. Pure rules live in
:mod:`sortmark.tyres`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.tyres import (
    crumb_purity_band_bp,
    crumb_value_cents,
    daily_rate_grams,
    dry_fluff_grams,
    effective_crumb_price_cents_per_kg,
    fluff_value_cents,
    margin_bp,
    margin_cents,
    mesh_band,
    mesh_share_bp,
    price_cents_per_tonne,
    recovered_grams,
    shipment_value_cents,
    shred_recovery_bp,
    shred_share_bp,
    shred_waste_bp,
    shred_waste_grams,
    steel_purity_band_bp,
    steel_value_cents,
    target_attainment_bp,
    target_shortfall_grams,
    target_standing,
    target_surplus_grams,
    throughput_grams_per_hour,
    value_per_tonne_cents,
)
from sortmark.validation import require_date, require_percent_bp, require_text


def _lot_in_status(
    store: Store,
    registry: SpecRegistry,
    lot_id: int,
    facility_id: int,
    statuses: tuple[str, ...],
) -> dict[str, object]:
    """Fetch a tyre lot at the facility in one of the statuses."""
    lot = get_record(store, registry, "tyre-lot", lot_id)
    require_at_facility(lot, facility_id, "tyre lot")
    if str(lot["status"]) not in statuses:
        raise ConflictError(f"tyre lot {lot['code']} is {lot['status']}")
    return lot


def _stored_product_lot(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    values: dict[str, object],
    actor: str,
) -> dict[str, object]:
    """Create a recovered product lot and store it, same transaction."""
    lot = create_record(store, registry, entity, values, actor=actor)
    return transition_record(store, registry, entity, row_int(lot, "id"), "stored", actor=actor)


def _create_shred_products(
    store: Store,
    registry: SpecRegistry,
    *,
    facility_id: int,
    source: dict[str, object],
    batch_id: int,
    shredded_on: str,
    crumb_code: str,
    steel_code: str,
    fluff_code: str,
    crumb_grams: int,
    steel_grams: int,
    fluff_grams: int,
    mesh_size: int,
    crumb_purity_bp: int,
    steel_purity_bp: int,
    fluff_moisture_bp: int,
    actor: str,
) -> tuple[dict[str, object], dict[str, object], dict[str, object], int, int, int]:
    """Create the stored crumb, steel and fluff lots for a batch.

    Prices come from the lot source, snapshotted on each lot;
    the caller owns the transaction, so the three lots land
    with the batch or not at all.
    """
    crumb_price = row_int(source, "crumb_price_cents_per_kg")
    crumb_total = crumb_value_cents(crumb_grams, crumb_price, mesh_size, crumb_purity_bp)
    crumb_lot = _stored_product_lot(
        store,
        registry,
        "crumb-lot",
        {
            "code": crumb_code,
            "facility_id": facility_id,
            "source_id": row_int(source, "id"),
            "shred_batch_id": batch_id,
            "produced_on": shredded_on,
            "weight_grams": crumb_grams,
            "mesh_size": mesh_size,
            "purity_bp": crumb_purity_bp,
            "price_cents_per_kg": crumb_price,
            "total_cents": crumb_total,
        },
        actor,
    )
    steel_price = row_int(source, "steel_price_cents_per_kg")
    steel_total = steel_value_cents(steel_grams, steel_price, steel_purity_bp)
    steel_lot = _stored_product_lot(
        store,
        registry,
        "steel-wire-lot",
        {
            "code": steel_code,
            "facility_id": facility_id,
            "shred_batch_id": batch_id,
            "produced_on": shredded_on,
            "weight_grams": steel_grams,
            "purity_bp": steel_purity_bp,
            "price_cents_per_kg": steel_price,
            "total_cents": steel_total,
        },
        actor,
    )
    fluff_price = row_int(source, "fluff_price_cents_per_kg")
    fluff_total = fluff_value_cents(fluff_grams, fluff_price, fluff_moisture_bp)
    fluff_lot = _stored_product_lot(
        store,
        registry,
        "textile-fluff-lot",
        {
            "code": fluff_code,
            "facility_id": facility_id,
            "shred_batch_id": batch_id,
            "produced_on": shredded_on,
            "weight_grams": fluff_grams,
            "moisture_bp": fluff_moisture_bp,
            "price_cents_per_kg": fluff_price,
            "total_cents": fluff_total,
        },
        actor,
    )
    return crumb_lot, steel_lot, fluff_lot, crumb_total, steel_total, fluff_total
