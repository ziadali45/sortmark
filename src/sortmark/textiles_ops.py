"""Textile operations: reuse grading, rag cutting, bales, targets.

Each operation checks status and facility inside the same
transaction as its writes and audit rows, so a batch cannot
be graded from a rejected lot, a rag order cannot complete
past its input, and a bale price is the grade price that was
active when it was pressed. Pure rules live in
:mod:`sortmark.textiles`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.textiles import (
    average_item_grams,
    garment_batch_value_cents,
    reuse_grade_for_wear,
    reuse_price_cents_per_kg,
    value_per_item_cents,
)
from sortmark.validation import require_date, require_percent_bp


def _sorted_lot(
    store: Store, registry: SpecRegistry, lot_id: int, facility_id: int
) -> dict[str, object]:
    """Fetch a sorted lot at the facility, refusing any other."""
    lot = get_record(store, registry, "textile-lot", lot_id)
    if row_int(lot, "facility_id") != facility_id:
        raise ConflictError(f"textile lot {lot['code']} is at another facility")
    if str(lot["status"]) != "sorted":
        raise ConflictError(f"textile lot {lot['code']} is {lot['status']}")
    return lot


def grade_garment_batch(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    lot_id: int,
    graded_on: str,
    wear_score_bp: int,
    item_count: int,
    weight_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Grade wearable garments from a sorted lot by wear score.

    The band decides grade and price together and both are
    stored on the batch, so re-pricing a band later never
    restates a batch that was graded under the old price.
    """
    require_date("graded_on", graded_on)
    require_percent_bp("wear_score_bp", wear_score_bp)
    require_positive("item_count", item_count)
    require_positive("weight_kg", weight_kg)
    grade = reuse_grade_for_wear(wear_score_bp)
    price = reuse_price_cents_per_kg(grade)
    total = garment_batch_value_cents(weight_kg, grade)
    with store.transaction():
        _sorted_lot(store, registry, lot_id, facility_id)
        batch = create_record(
            store,
            registry,
            "garment-reuse-batch",
            {
                "code": code,
                "facility_id": facility_id,
                "lot_id": lot_id,
                "graded_on": graded_on,
                "reuse_grade": grade,
                "wear_score_bp": wear_score_bp,
                "item_count": item_count,
                "weight_kg": weight_kg,
                "price_cents_per_kg": price,
                "total_cents": total,
            },
            actor=actor,
        )
    return {
        "batch": batch,
        "reuse_grade": grade,
        "price_cents_per_kg": price,
        "total_cents": total,
        "average_item_grams": average_item_grams(weight_kg, item_count),
        "value_per_item_cents": value_per_item_cents(total, item_count),
    }
