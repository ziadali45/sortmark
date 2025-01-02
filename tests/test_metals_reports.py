"""Metals reports: SQL aggregates and combined standings."""

from sortmark.metals_reports import eddy_summary, lots_by_metal_type, magnet_summary
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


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
