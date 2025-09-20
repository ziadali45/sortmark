"""Plastics pellet lot production.

Split from :mod:`sortmark.plastics_ops`, which re-exports
this name. Status and facility are checked inside the same
transaction as the writes; pure rules live in
:mod:`sortmark.plastics`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.plastics import (
    effective_pellet_price_cents_per_kg,
    melt_flow_band,
    pellet_purity_band_bp,
    pellet_value_cents,
    value_per_tonne_cents,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date, require_percent_bp


def produce_pellet_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    resin_id: int,
    produced_on: str,
    weight_kg: int,
    purity_bp: int,
    melt_flow_tenths: int,
    flake_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Produce a pellet lot priced by an active resin type.

    Purity below the resin minimum is refused rather than
    discounted into a grade the pellets do not meet; at or
    above it, the purity band shares the resin price and
    the snapshot price and total are stored on the lot. A
    named flake batch must be extruded at the same facility,
    and the lot is stored ready for shipment.
    """
    require_date("produced_on", produced_on)
    require_positive("weight_kg", weight_kg)
    require_percent_bp("purity_bp", purity_bp)
    require_non_negative("melt_flow_tenths", melt_flow_tenths)
    with store.transaction():
        resin = get_record(store, registry, "resin-type", resin_id)
        if str(resin["status"]) != "active":
            raise ConflictError(f"resin type {resin['code']} is {resin['status']}")
        if purity_bp < row_int(resin, "min_purity_bp"):
            raise ConflictError(
                f"resin type {resin['code']} needs {row_int(resin, 'min_purity_bp')} bp "
                f"purity, got {purity_bp}"
            )
        if flake_batch_id is not None:
            batch = get_record(store, registry, "flake-batch", flake_batch_id)
            require_at_facility(batch, facility_id, "flake batch")
            if str(batch["status"]) != "extruded":
                raise ConflictError(f"flake batch {batch['code']} is {batch['status']}")
        price = row_int(resin, "pellet_price_cents_per_kg")
        total = pellet_value_cents(weight_kg, price, purity_bp)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "resin_id": resin_id,
            "produced_on": produced_on,
            "weight_kg": weight_kg,
            "purity_bp": purity_bp,
            "melt_flow_tenths": melt_flow_tenths,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if flake_batch_id is not None:
            values["flake_batch_id"] = flake_batch_id
        lot = create_record(store, registry, "pellet-lot", values, actor=actor)
        lot = transition_record(
            store, registry, "pellet-lot", row_int(lot, "id"), "stored", actor=actor
        )
    return {
        "lot": lot,
        "price_cents_per_kg": price,
        "purity_band_bp": pellet_purity_band_bp(purity_bp),
        "effective_price_cents_per_kg": effective_pellet_price_cents_per_kg(price, purity_bp),
        "melt_flow_band": melt_flow_band(melt_flow_tenths),
        "total_cents": total,
        "value_per_tonne_cents": value_per_tonne_cents(total, weight_kg),
    }
