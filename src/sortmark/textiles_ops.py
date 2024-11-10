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
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.textiles import (
    average_item_grams,
    bale_purity_band_bp,
    bale_value_cents,
    effective_price_cents_per_kg,
    garment_batch_value_cents,
    rag_value_cents,
    rag_waste_kg,
    rag_yield_bp,
    reuse_grade_for_wear,
    reuse_price_cents_per_kg,
    target_attainment_bp,
    target_shortfall_kg,
    target_standing,
    value_per_item_cents,
    weekly_rate_kg,
)
from sortmark.transitions import transition_record, update_record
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


def plan_rag_cutting(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    lot_id: int,
    ordered_on: str,
    input_kg: int,
    price_cents_per_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Plan a rag cutting order against a sorted lot.

    The order price is fixed at planning; completion values
    the cut output at that price, not whatever the rag
    market is doing on the day the cutting finishes.
    """
    require_date("ordered_on", ordered_on)
    require_positive("input_kg", input_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    with store.transaction():
        _sorted_lot(store, registry, lot_id, facility_id)
        order = create_record(
            store,
            registry,
            "rag-cutting-order",
            {
                "code": code,
                "facility_id": facility_id,
                "lot_id": lot_id,
                "ordered_on": ordered_on,
                "input_kg": input_kg,
                "price_cents_per_kg": price_cents_per_kg,
            },
            actor=actor,
        )
    return {"order": order, "input_kg": input_kg, "price_cents_per_kg": price_cents_per_kg}


def complete_rag_cutting(
    store: Store,
    registry: SpecRegistry,
    order_id: int,
    *,
    output_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a rag order on its cut output kilograms.

    A planned order passes through cutting to completed in
    one transaction with its yield, waste and value stored,
    so a completed order always shows the figures that
    completed it. Output past the input is refused whole.
    """
    require_non_negative("output_kg", output_kg)
    with store.transaction():
        order = get_record(store, registry, "rag-cutting-order", order_id)
        if str(order["status"]) not in ("planned", "cutting"):
            raise ConflictError(f"rag order {order['code']} is {order['status']}")
        input_kg = row_int(order, "input_kg")
        waste_kg = rag_waste_kg(input_kg, output_kg)
        yield_bp = rag_yield_bp(input_kg, output_kg)
        total = rag_value_cents(output_kg, row_int(order, "price_cents_per_kg"))
        if str(order["status"]) == "planned":
            transition_record(
                store, registry, "rag-cutting-order", order_id, "cutting", actor=actor
            )
        update_record(
            store,
            registry,
            "rag-cutting-order",
            order_id,
            {
                "output_kg": output_kg,
                "waste_kg": waste_kg,
                "yield_bp": yield_bp,
                "total_cents": total,
            },
            actor=actor,
        )
        order = transition_record(
            store, registry, "rag-cutting-order", order_id, "completed", actor=actor
        )
    return {
        "order": order,
        "output_kg": output_kg,
        "waste_kg": waste_kg,
        "yield_bp": yield_bp,
        "total_cents": total,
    }


def press_fibre_bale(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    grade_id: int,
    produced_on: str,
    weight_kg: int,
    purity_bp: int,
    lot_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Press a fibre bale priced by an active grade.

    Purity below the grade minimum is refused rather than
    discounted into a grade the fibre does not meet; at or
    above it, the purity band shares the grade price and
    the snapshot price and total are stored on the bale.
    A named lot must be sorted at the same facility.
    """
    require_date("produced_on", produced_on)
    require_positive("weight_kg", weight_kg)
    require_percent_bp("purity_bp", purity_bp)
    with store.transaction():
        grade = get_record(store, registry, "fibre-grade", grade_id)
        if str(grade["status"]) != "active":
            raise ConflictError(f"fibre grade {grade['code']} is {grade['status']}")
        if purity_bp < row_int(grade, "min_purity_bp"):
            raise ConflictError(
                f"fibre grade {grade['code']} needs {row_int(grade, 'min_purity_bp')} bp "
                f"purity, got {purity_bp}"
            )
        if lot_id is not None:
            _sorted_lot(store, registry, lot_id, facility_id)
        price = row_int(grade, "price_cents_per_kg")
        total = bale_value_cents(weight_kg, price, purity_bp)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "grade_id": grade_id,
            "produced_on": produced_on,
            "weight_kg": weight_kg,
            "purity_bp": purity_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if lot_id is not None:
            values["lot_id"] = lot_id
        bale = create_record(store, registry, "fibre-bale", values, actor=actor)
    return {
        "bale": bale,
        "price_cents_per_kg": price,
        "purity_band_bp": bale_purity_band_bp(purity_bp),
        "effective_price_cents_per_kg": effective_price_cents_per_kg(price, purity_bp),
        "total_cents": total,
    }


def set_textile_target(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    period_start: str,
    period_days: int,
    target_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Set a recovered-kilogram target for a period.

    The weekly rate the target implies is reported with it,
    so a period goal is set against the collection rhythm
    the sources actually deliver.
    """
    require_date("period_start", period_start)
    require_positive("period_days", period_days)
    require_positive("target_kg", target_kg)
    target = create_record(
        store,
        registry,
        "textile-target",
        {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "period_start": period_start,
            "period_days": period_days,
            "target_kg": target_kg,
            "current_kg": 0,
        },
        actor=actor,
    )
    return {
        "target": target,
        "target_kg": target_kg,
        "weekly_rate_kg": weekly_rate_kg(target_kg, period_days),
    }


def close_textile_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    current_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Close a target met or missed on recovered kilograms."""
    require_non_negative("current_kg", current_kg)
    with store.transaction():
        target = get_record(store, registry, "textile-target", target_id)
        if str(target["status"]) != "active":
            raise ConflictError(f"textile target {target['code']} is {target['status']}")
        update_record(
            store, registry, "textile-target", target_id, {"current_kg": current_kg}, actor=actor
        )
        outcome = "met" if current_kg >= row_int(target, "target_kg") else "missed"
        closed = transition_record(
            store, registry, "textile-target", target_id, outcome, actor=actor
        )
    target_kg = row_int(target, "target_kg")
    return {
        "target": closed,
        "outcome": outcome,
        "attainment_bp": target_attainment_bp(current_kg, target_kg),
        "shortfall_kg": target_shortfall_kg(current_kg, target_kg),
        "standing": target_standing(current_kg, target_kg),
    }
