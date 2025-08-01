"""RDF lot booking: bales and aggregate lots priced exactly.

A bale is priced on heat, purity and density and an
aggregate lot by type and grading, each adjustment applied
exactly once; a lot cannot be booked against another
facility's batch. Gate, batch, test and target operations
live in :mod:`sortmark.rdf_ops`, which re-exports these.
"""

from __future__ import annotations

from sortmark.domain_rdf import AGGREGATE_GRADINGS, AGGREGATE_TYPES, BALE_GRADES
from sortmark.money import require_non_negative, require_positive
from sortmark.rdf import (
    aggregate_grade,
    aggregate_price_cents_per_kg,
    aggregate_value_cents,
    bale_density_kg_per_m3,
    bale_factor_bp,
    bale_price_cents_per_kg,
    bale_value_cents,
    calorific_band,
)
from sortmark.records import create_record, get_record, require_at_facility
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_choice


def _batch_at_facility(
    store: Store, registry: SpecRegistry, batch_id: int | None, facility_id: int
) -> None:
    """Refuse a lot booked against another facility's batch."""
    if batch_id is None:
        return
    batch = get_record(store, registry, "rdf-batch", batch_id)
    require_at_facility(batch, facility_id, "rdf batch")


def book_rdf_bale(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    grade: str,
    grams: int,
    volume_litres: int = 0,
    calorific_kj_per_kg: int = 0,
    moisture_bp: int = 0,
    chlorine_bp: int = 0,
    price_cents_per_kg: int = 0,
    rdf_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book an RDF bale priced on heat, purity and density.

    With no agreed price the grade band price stands; the
    stored total carries calorific, chlorine, moisture and
    density adjustments exactly once.
    """
    require_choice("grade", grade, BALE_GRADES)
    require_positive("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    price = price_cents_per_kg or bale_price_cents_per_kg(grade)
    total = bale_value_cents(
        grams, price, calorific_kj_per_kg, chlorine_bp, moisture_bp, volume_litres
    )
    density = bale_density_kg_per_m3(grams, volume_litres) if volume_litres else 450
    with store.transaction():
        _batch_at_facility(store, registry, rdf_batch_id, facility_id)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "grade": grade,
            "grams": grams,
            "volume_litres": volume_litres,
            "calorific_kj_per_kg": calorific_kj_per_kg,
            "moisture_bp": moisture_bp,
            "chlorine_bp": chlorine_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if rdf_batch_id is not None:
            values["rdf_batch_id"] = rdf_batch_id
        bale = create_record(store, registry, "rdf-bale", values, actor=actor)
    return {
        "bale": bale,
        "price_cents_per_kg": price,
        "total_cents": total,
        "calorific_band": calorific_band(calorific_kj_per_kg),
        "density_kg_per_m3": density,
        "factor_bp": bale_factor_bp(calorific_kj_per_kg, chlorine_bp, moisture_bp, density),
    }


def book_aggregate_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    aggregate_type: str,
    grading: str,
    grams: int,
    fines_bp: int = 0,
    contamination_bp: int = 0,
    price_cents_per_kg: int = 0,
    rdf_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book an aggregate lot priced by type and grading.

    With no agreed price the type price stands; excess
    fines and contamination are deducted exactly once.
    """
    require_choice("aggregate_type", aggregate_type, AGGREGATE_TYPES)
    require_choice("grading", grading, AGGREGATE_GRADINGS)
    require_positive("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    price = price_cents_per_kg or aggregate_price_cents_per_kg(aggregate_type)
    total = aggregate_value_cents(grams, price, grading, fines_bp, contamination_bp)
    with store.transaction():
        _batch_at_facility(store, registry, rdf_batch_id, facility_id)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "aggregate_type": aggregate_type,
            "grading": grading,
            "grams": grams,
            "fines_bp": fines_bp,
            "contamination_bp": contamination_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if rdf_batch_id is not None:
            values["rdf_batch_id"] = rdf_batch_id
        lot = create_record(store, registry, "aggregate-lot", values, actor=actor)
    return {
        "lot": lot,
        "price_cents_per_kg": price,
        "total_cents": total,
        "quality_grade": aggregate_grade(fines_bp, contamination_bp),
    }
