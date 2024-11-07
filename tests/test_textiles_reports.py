"""Textile reports aggregate in SQL with exact totals."""

from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.textiles_ops import (
    complete_rag_cutting,
    grade_garment_batch,
    plan_rag_cutting,
    press_fibre_bale,
    set_textile_target,
)
from sortmark.textiles_reports import (
    lot_status_totals,
    lots_by_kind,
    lots_by_source,
    sorting_totals,
)
from textiles_seed import (
    seed_facility,
    seed_grade,
    seed_lot,
    seed_sorted_lot,
    seed_source,
)


def seed_plant(store: Store, registry: SpecRegistry) -> int:
    """One sorted lot, one rejected lot, batch, rag, bale, target."""
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_sorted_lot(store, registry, facility_id, source_id)
    seed_lot(
        store,
        registry,
        facility_id,
        source_id,
        code="LOT2",
        gross_kg=1000,
        contamination_bp=2000,
    )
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
    if not isinstance(order, dict):
        raise TypeError("order result must be a record")
    complete_rag_cutting(store, registry, row_int(order, "id"), output_kg=430)
    grade_id = seed_grade(store, registry)
    press_fibre_bale(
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
    set_textile_target(
        store,
        registry,
        code="TGT2026",
        facility_id=facility_id,
        label="2026 recovery",
        period_start="2026-01-01",
        period_days=365,
        target_kg=500000,
    )
    return facility_id


def test_lot_status_and_source_totals(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_plant(store, registry)
    assert lot_status_totals(store) == [
        {"status": "rejected", "lots": 1, "gross_kg": 1000, "net_kg": 800},
        {"status": "sorted", "lots": 1, "gross_kg": 2000, "net_kg": 1800},
    ]
    by_source = lots_by_source(store, registry, facility_id=facility_id)
    assert by_source == [
        {
            "source_id": 1,
            "source_code": "BANK1",
            "kind": "charity_bank",
            "lots": 2,
            "gross_kg": 3000,
            "net_kg": 2600,
            "rejected_lots": 1,
            "rejected_kg": 1000,
            "net_share_bp": 8666,
        }
    ]
    assert lots_by_kind(store, registry) == [
        {"kind": "charity_bank", "lots": 2, "gross_kg": 3000, "net_kg": 2600}
    ]


def test_sorting_totals_exclude_nothing_live(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_plant(store, registry)
    totals = sorting_totals(store, registry, facility_id=facility_id)
    assert totals["runs"] == 1
    assert totals["input_kg"] == 1700
    assert totals["reuse_kg"] == 600
    assert totals["rag_kg"] == 500
    assert totals["fibre_kg"] == 400
    assert totals["residue_kg"] == 200
    assert totals["minutes"] == 240
    assert totals["recovered_kg"] == 1500
    assert totals["yield_bp"] == 8823
    assert totals["reuse_share_bp"] == 3529
    assert totals["residue_share_bp"] == 1176
    assert totals["throughput_kg_per_hour"] == 425
