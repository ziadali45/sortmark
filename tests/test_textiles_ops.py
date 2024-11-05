"""Textile operations: reuse grading, rag cutting, bales, targets."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.textiles_ops import (
    complete_rag_cutting,
    grade_garment_batch,
    plan_rag_cutting,
)
from textiles_seed import seed_facility, seed_lot, seed_sorted_lot, seed_source


def test_grade_batch_prices_by_wear_band(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_sorted_lot(store, registry, facility_id, source_id)
    result = grade_garment_batch(
        store,
        registry,
        code="REUSE1",
        facility_id=facility_id,
        lot_id=lot_id,
        graded_on="2026-03-04",
        wear_score_bp=1500,
        item_count=1200,
        weight_kg=480,
    )
    assert result["reuse_grade"] == "premium"
    assert result["price_cents_per_kg"] == 180
    assert result["total_cents"] == 86400
    assert result["average_item_grams"] == 400
    assert result["value_per_item_cents"] == 72
    batch = result["batch"]
    assert isinstance(batch, dict)
    assert batch["status"] == "graded"
    assert batch["total_cents"] == 86400
    downgrade = grade_garment_batch(
        store,
        registry,
        code="REUSE2",
        facility_id=facility_id,
        lot_id=lot_id,
        graded_on="2026-03-04",
        wear_score_bp=8000,
        item_count=100,
        weight_kg=50,
    )
    assert downgrade["reuse_grade"] == "downgrade"
    assert downgrade["total_cents"] == 600


def test_grade_batch_refuses_unsorted_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    with pytest.raises(ConflictError):
        grade_garment_batch(
            store,
            registry,
            code="REUSE1",
            facility_id=facility_id,
            lot_id=lot_id,
            graded_on="2026-03-04",
            wear_score_bp=1500,
            item_count=1200,
            weight_kg=480,
        )
    assert list_records(store, registry, "garment-reuse-batch") == []


def test_rag_order_plans_and_completes(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_sorted_lot(store, registry, facility_id, source_id)
    planned = plan_rag_cutting(
        store,
        registry,
        code="RAG1",
        facility_id=facility_id,
        lot_id=lot_id,
        ordered_on="2026-03-04",
        input_kg=500,
        price_cents_per_kg=18,
    )
    order = planned["order"]
    assert isinstance(order, dict)
    assert order["status"] == "planned"
    order_id = order["id"]
    assert isinstance(order_id, int)
    completed = complete_rag_cutting(store, registry, order_id, output_kg=430)
    assert completed["output_kg"] == 430
    assert completed["waste_kg"] == 70
    assert completed["yield_bp"] == 8600
    assert completed["total_cents"] == 7740
    stored = get_record(store, registry, "rag-cutting-order", order_id)
    assert stored["status"] == "completed"
    assert stored["yield_bp"] == 8600
    with pytest.raises(ConflictError):
        complete_rag_cutting(store, registry, order_id, output_kg=430)


def test_rag_completion_refuses_output_past_input(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_sorted_lot(store, registry, facility_id, source_id)
    planned = plan_rag_cutting(
        store,
        registry,
        code="RAG1",
        facility_id=facility_id,
        lot_id=lot_id,
        ordered_on="2026-03-04",
        input_kg=500,
        price_cents_per_kg=18,
    )
    order = planned["order"]
    assert isinstance(order, dict)
    order_id = order["id"]
    assert isinstance(order_id, int)
    with pytest.raises(ValidationError):
        complete_rag_cutting(store, registry, order_id, output_kg=501)
    stored = get_record(store, registry, "rag-cutting-order", order_id)
    assert stored["status"] == "planned"
    assert stored["output_kg"] == 0
