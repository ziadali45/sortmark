"""Textile operations: reuse grading, rag cutting, bales, targets."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.textiles_ops import (
    close_textile_target,
    complete_rag_cutting,
    grade_garment_batch,
    plan_rag_cutting,
    press_fibre_bale,
    set_textile_target,
)
from textiles_seed import (
    seed_facility,
    seed_grade,
    seed_lot,
    seed_sorted_lot,
    seed_source,
)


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


def test_press_bale_snapshots_grade_price(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_sorted_lot(store, registry, facility_id, source_id)
    grade_id = seed_grade(store, registry)
    result = press_fibre_bale(
        store,
        registry,
        code="BALE1",
        facility_id=facility_id,
        grade_id=grade_id,
        produced_on="2026-03-05",
        weight_kg=333,
        purity_bp=9000,
        lot_id=lot_id,
    )
    assert result["price_cents_per_kg"] == 41
    assert result["purity_band_bp"] == 9000
    assert result["effective_price_cents_per_kg"] == 37
    assert result["total_cents"] == 12288
    bale = result["bale"]
    assert isinstance(bale, dict)
    assert bale["status"] == "pressed"
    assert bale["lot_id"] == lot_id
    clean = press_fibre_bale(
        store,
        registry,
        code="BALE2",
        facility_id=facility_id,
        grade_id=grade_id,
        produced_on="2026-03-05",
        weight_kg=400,
        purity_bp=9600,
    )
    assert clean["total_cents"] == 16400


def test_press_bale_refuses_low_purity_and_draft_grade(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    grade_id = seed_grade(store, registry, min_purity_bp=8000)
    with pytest.raises(ConflictError):
        press_fibre_bale(
            store,
            registry,
            code="BALE1",
            facility_id=facility_id,
            grade_id=grade_id,
            produced_on="2026-03-05",
            weight_kg=400,
            purity_bp=7999,
        )
    draft_id = seed_grade(store, registry, code="WOOL-A", fibre="wool", activate=False)
    with pytest.raises(ConflictError):
        press_fibre_bale(
            store,
            registry,
            code="BALE2",
            facility_id=facility_id,
            grade_id=draft_id,
            produced_on="2026-03-05",
            weight_kg=400,
            purity_bp=9600,
        )
    assert list_records(store, registry, "fibre-bale") == []


def test_target_sets_weekly_rate_and_closes_met(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    result = set_textile_target(
        store,
        registry,
        code="TGT2026",
        facility_id=facility_id,
        label="2026 recovery",
        period_start="2026-01-01",
        period_days=365,
        target_kg=500000,
    )
    assert result["target_kg"] == 500000
    assert result["weekly_rate_kg"] == 9589
    target = result["target"]
    assert isinstance(target, dict)
    target_id = target["id"]
    assert isinstance(target_id, int)
    closed = close_textile_target(store, registry, target_id, current_kg=512500)
    assert closed["outcome"] == "met"
    assert closed["attainment_bp"] == 10250
    assert closed["shortfall_kg"] == 0
    assert closed["standing"] == "met"
    with pytest.raises(ConflictError):
        close_textile_target(store, registry, target_id, current_kg=512500)


def test_target_closes_missed_with_shortfall(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    result = set_textile_target(
        store,
        registry,
        code="TGT2026",
        facility_id=facility_id,
        label="2026 recovery",
        period_start="2026-01-01",
        period_days=365,
        target_kg=500000,
    )
    target = result["target"]
    assert isinstance(target, dict)
    target_id = target["id"]
    assert isinstance(target_id, int)
    closed = close_textile_target(store, registry, target_id, current_kg=123456)
    assert closed["outcome"] == "missed"
    assert closed["attainment_bp"] == 2469
    assert closed["shortfall_kg"] == 376544
    assert closed["standing"] == "behind"
    stored = get_record(store, registry, "textile-target", target_id)
    assert stored["status"] == "missed"
    assert stored["current_kg"] == 123456
