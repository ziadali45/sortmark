"""Metals reports: SQL aggregates and combined standings."""

from sortmark.metals_reports import (
    bales_by_metal_type,
    eddy_summary,
    lots_by_metal_type,
    magnet_summary,
    metals_report,
    shear_summary,
    target_standings,
)
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_lot(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str,
    metal_type: str,
    gross_kg: int,
    ferrous_bp: int,
    contamination_bp: int,
    total_cents: int,
) -> int:
    source = create_record(
        store,
        registry,
        "metal-source",
        {
            "code": f"SRC-{code}",
            "facility_id": facility_id,
            "label": "Scrap source",
            "kind": "mixed",
        },
    )
    lot = create_record(
        store,
        registry,
        "metal-lot",
        {
            "code": code,
            "facility_id": facility_id,
            "metal_source_id": row_int(source, "id"),
            "label": "Scrap lot",
            "metal_type": metal_type,
            "received_on": "2026-03-02",
            "gross_kg": gross_kg,
            "moisture_bp": 400,
            "contamination_bp": contamination_bp,
            "ferrous_bp": ferrous_bp,
            "price_cents_per_kg": 20,
            "total_cents": total_cents,
        },
    )
    return row_int(lot, "id")


def seed_plant(store: Store, registry: SpecRegistry) -> int:
    facility_id = seed_facility(store, registry)
    steel_id = seed_lot(
        store,
        registry,
        facility_id,
        code="LOT-STEEL",
        metal_type="steel",
        gross_kg=10000,
        ferrous_bp=6200,
        contamination_bp=200,
        total_cents=188000,
    )
    transition_record(store, registry, "metal-lot", steel_id, "accepted")
    seed_lot(
        store,
        registry,
        facility_id,
        code="LOT-COPPER",
        metal_type="copper",
        gross_kg=2000,
        ferrous_bp=0,
        contamination_bp=100,
        total_cents=1178000,
    )
    create_record(
        store,
        registry,
        "magnet-separation-run",
        {
            "code": "MAG-1",
            "metal_lot_id": steel_id,
            "run_on": "2026-03-03",
            "operator": "Jo",
            "input_kg": 10000,
            "ferrous_kg": 5700,
            "nonferrous_kg": 3800,
            "reject_kg": 300,
        },
    )
    create_record(
        store,
        registry,
        "eddy-current-run",
        {
            "code": "EDDY-1",
            "metal_lot_id": steel_id,
            "run_on": "2026-03-03",
            "operator": "Jo",
            "input_kg": 3800,
            "recovered_kg": 3200,
            "residue_kg": 400,
            "reject_kg": 100,
        },
    )
    return facility_id


def test_lots_by_metal_type_aggregates(store: Store, registry: SpecRegistry) -> None:
    seed_plant(store, registry)
    rows = lots_by_metal_type(store)
    assert rows == [
        {
            "metal_type": "copper",
            "status": "received",
            "lots": 1,
            "gross_kg": 2000,
            "mean_ferrous_bp": 0,
            "mean_contamination_bp": 100,
            "total_cents": 1178000,
        },
        {
            "metal_type": "steel",
            "status": "accepted",
            "lots": 1,
            "gross_kg": 10000,
            "mean_ferrous_bp": 6200,
            "mean_contamination_bp": 200,
            "total_cents": 188000,
        },
    ]


def test_separation_summaries_exact(store: Store, registry: SpecRegistry) -> None:
    seed_plant(store, registry)
    assert magnet_summary(store) == {
        "runs": 1,
        "input_kg": 10000,
        "ferrous_kg": 5700,
        "nonferrous_kg": 3800,
        "reject_kg": 300,
        "loss_kg": 200,
        "recovery_bp": 5700,
        "recovery_verdict": "fair",
        "ferrous_share_bp": 6000,
    }
    assert eddy_summary(store) == {
        "runs": 1,
        "input_kg": 3800,
        "recovered_kg": 3200,
        "residue_kg": 400,
        "reject_kg": 100,
        "loss_kg": 100,
        "recovery_bp": 8421,
        "recovery_verdict": "good",
        "residue_bp": 1052,
    }


def seed_trading(store: Store, registry: SpecRegistry, facility_id: int) -> None:
    order = create_record(
        store,
        registry,
        "shear-order",
        {
            "code": "SH-1",
            "facility_id": facility_id,
            "label": "Shear beams",
            "ordered_on": "2026-03-04",
            "due_on": "2026-03-06",
            "input_kg": 10000,
        },
    )
    update_record(
        store,
        registry,
        "shear-order",
        row_int(order, "id"),
        {"output_kg": 8500, "scrap_kg": 1200},
    )
    transition_record(store, registry, "shear-order", row_int(order, "id"), "completed")
    bale = create_record(
        store,
        registry,
        "metal-bale",
        {
            "code": "MB-CU",
            "facility_id": facility_id,
            "label": "Copper bale",
            "metal_type": "copper",
            "baled_on": "2026-03-05",
            "kg": 800,
            "density_kg_per_m3": 1042,
            "price_cents_per_kg": 775,
            "total_cents": 620000,
        },
    )
    steel_bale = create_record(
        store,
        registry,
        "metal-bale",
        {
            "code": "MB-ST",
            "facility_id": facility_id,
            "label": "Steel bale",
            "metal_type": "steel",
            "baled_on": "2026-03-05",
            "kg": 400,
            "density_kg_per_m3": 521,
            "price_cents_per_kg": 20,
            "total_cents": 8000,
        },
    )
    transition_record(store, registry, "metal-bale", row_int(steel_bale, "id"), "reserved")
    assert row_int(bale, "kg") == 800
    create_record(
        store,
        registry,
        "metal-target",
        {
            "code": "MT-2026-03",
            "facility_id": facility_id,
            "label": "March steel",
            "metal_type": "steel",
            "period_start": "2026-03-01",
            "period_end": "2026-03-31",
            "target_kg": 10000,
            "actual_kg": 8500,
            "target_recovery_bp": 8500,
        },
    )


def test_shear_bales_and_targets_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_plant(store, registry)
    seed_trading(store, registry, facility_id)
    assert shear_summary(store) == {
        "orders": 1,
        "input_kg": 10000,
        "output_kg": 8500,
        "scrap_kg": 1200,
        "loss_kg": 300,
        "yield_bp": 8500,
        "scrap_bp": 1200,
    }
    assert bales_by_metal_type(store) == [
        {
            "metal_type": "copper",
            "status": "stored",
            "bales": 1,
            "kg": 800,
            "total_cents": 620000,
            "mean_cents_per_kg": 775,
            "mean_density_kg_per_m3": 1042,
            "density_verdict": "dense",
        },
        {
            "metal_type": "steel",
            "status": "reserved",
            "bales": 1,
            "kg": 400,
            "total_cents": 8000,
            "mean_cents_per_kg": 20,
            "mean_density_kg_per_m3": 521,
            "density_verdict": "standard",
        },
    ]
    targets = target_standings(store, on_date="2026-03-16")
    assert len(targets) == 1
    assert targets[0]["days_remaining"] == 15
    assert targets[0]["attainment_bp"] == 8500
    assert targets[0]["shortfall_kg"] == 1500


def test_combined_and_empty_metals_report(store: Store, registry: SpecRegistry) -> None:
    empty = metals_report(store, registry, on_date="2026-03-16")
    assert empty["lot_kg"] == 0
    assert empty["bale_kg"] == 0
    assert empty["open_targets"] == 0
    assert empty["magnet"] == {"runs": 0, "input_kg": 0, "ferrous_kg": 0, "recovery_bp": 0}
    facility_id = seed_plant(store, registry)
    seed_trading(store, registry, facility_id)
    report = metals_report(store, registry, on_date="2026-03-16")
    assert report["on_date"] == "2026-03-16"
    assert report["lot_kg"] == 12000
    assert report["bale_kg"] == 1200
    assert report["open_targets"] == 1
