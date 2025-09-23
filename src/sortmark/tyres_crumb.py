"""Tyre crumb lot production.

Split from :mod:`sortmark.tyres_ops`, which re-exports these
names. Status and facility are checked inside the same
transaction as the writes; pure rules live in
:mod:`sortmark.tyres`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.tyres import (
    crumb_purity_band_bp,
    crumb_value_cents,
    effective_crumb_price_cents_per_kg,
    mesh_band,
    mesh_share_bp,
    value_per_tonne_cents,
)
from sortmark.validation import require_date, require_percent_bp


def stored_product_lot(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    values: dict[str, object],
    actor: str,
) -> dict[str, object]:
    """Create a recovered product lot and store it, same transaction."""
    lot = create_record(store, registry, entity, values, actor=actor)
    return transition_record(store, registry, entity, row_int(lot, "id"), "stored", actor=actor)


def produce_crumb_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    source_id: int,
    produced_on: str,
    weight_grams: int,
    mesh_size: int,
    purity_bp: int,
    shred_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Produce a crumb lot priced by an active tyre source.

    Purity below the source minimum is refused rather than
    discounted into a grade the crumb does not meet; at or
    above it, mesh and purity shares price the lot and the
    snapshot price and total are stored on it. A named shred
    batch must be live at the same facility, and the lot is
    stored ready for shipment.
    """
    require_date("produced_on", produced_on)
    require_positive("weight_grams", weight_grams)
    require_non_negative("mesh_size", mesh_size)
    require_percent_bp("purity_bp", purity_bp)
    with store.transaction():
        source = get_record(store, registry, "tyre-source", source_id)
        if str(source["status"]) != "active":
            raise ConflictError(f"tyre source {source['code']} is {source['status']}")
        if purity_bp < row_int(source, "min_crumb_purity_bp"):
            raise ConflictError(
                f"tyre source {source['code']} needs "
                f"{row_int(source, 'min_crumb_purity_bp')} bp purity, got {purity_bp}"
            )
        if shred_batch_id is not None:
            batch = get_record(store, registry, "shred-batch", shred_batch_id)
            require_at_facility(batch, facility_id, "shred batch")
            if str(batch["status"]) == "void":
                raise ConflictError(f"shred batch {batch['code']} is void")
            if weight_grams > row_int(batch, "crumb_grams"):
                raise ConflictError(
                    f"shred batch {batch['code']} made {row_int(batch, 'crumb_grams')} "
                    f"crumb grams, cannot lot {weight_grams}"
                )
        price = row_int(source, "crumb_price_cents_per_kg")
        total = crumb_value_cents(weight_grams, price, mesh_size, purity_bp)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "source_id": source_id,
            "produced_on": produced_on,
            "weight_grams": weight_grams,
            "mesh_size": mesh_size,
            "purity_bp": purity_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if shred_batch_id is not None:
            values["shred_batch_id"] = shred_batch_id
        lot = stored_product_lot(store, registry, "crumb-lot", values, actor)
    return {
        "lot": lot,
        "price_cents_per_kg": price,
        "mesh_band": mesh_band(mesh_size),
        "mesh_share_bp": mesh_share_bp(mesh_size),
        "purity_band_bp": crumb_purity_band_bp(purity_bp),
        "effective_price_cents_per_kg": effective_crumb_price_cents_per_kg(
            price, mesh_size, purity_bp
        ),
        "total_cents": total,
        "value_per_tonne_cents": value_per_tonne_cents(total, weight_grams),
    }
