"""Tyre reports: SQL aggregates over lots, shredding, products."""

from sortmark.records import list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.tyres import receive_tyre_lot
from sortmark.tyres_ops import assess_tyre_target, dispatch_rubber_shipment
from sortmark.tyres_reports import (
    crumb_by_mesh,
    crumb_status_totals,
    crumb_summary,
    fluff_summary,
    lot_status_totals,
    lots_by_grade,
    lots_by_source,
    shipment_summary,
    shred_totals,
    source_catalogue,
    steel_summary,
    target_summary,
    tyres_report,
)
from tyres_seed import (
    seed_facility,
    seed_lot,
    seed_shipment,
    seed_shredded,
    seed_source,
    seed_target,
)


def test_empty_reports_are_zero(store: Store, registry: SpecRegistry) -> None:
    assert lot_status_totals(store) == []
    assert crumb_status_totals(store) == []
    assert lots_by_source(store, registry) == []
    assert lots_by_grade(store, registry) == []
    shred = shred_totals(store, registry)
    assert shred["batches"] == 0
    assert shred["input_grams"] == 0
    assert shred["recovery_bp"] == 0
    assert shred["throughput_grams_per_hour"] == 0
    assert crumb_summary(store, registry)["live_lots"] == 0
    assert shipment_summary(store, registry)["shipped_grams"] == 0
    assert target_summary(store, registry)["closed_targets"] == 0
    report = tyres_report(store, registry)
    assert report["recovered_grams"] == 0
    assert report["crumb_grams"] == 0
    assert report["shipped_grams"] == 0


def test_lots_by_source_and_grade(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    seed_lot(store, registry, facility_id, source_id)
    receive_tyre_lot(
        store,
        registry,
        code="LOT9",
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-03-02",
        tyre_count=10,
        gross_grams=100000,
        wear_bp=9000,
    )
    by_source = lots_by_source(store, registry, facility_id=facility_id)
    assert len(by_source) == 1
    row = by_source[0]
    assert row["code"] == "GARAGE-A"
    assert row["source_kind"] == "garage"
    assert row["lots"] == 2
    assert row["tyre_count"] == 110
    assert row["gross_grams"] == 1100000
    assert row["usable_grams"] == 610000
    assert row["total_cents"] == 6120
    assert row["rejected_lots"] == 1
    assert row["rejected_grams"] == 100000
    assert row["usable_share_bp"] == 5545
    by_grade = lots_by_grade(store, registry)
    assert [row["wear_grade"] for row in by_grade] == ["standard", "reject"]
    assert by_grade[0]["usable_grams"] == 600000
    assert by_grade[0]["usable_share_bp"] == 6000
    assert by_grade[1]["usable_grams"] == 10000
    assert by_grade[1]["total_cents"] == 0
    totals = lot_status_totals(store)
    assert [row["status"] for row in totals] == ["graded", "rejected"]
    assert totals[0]["lots"] == 1
    assert totals[0]["gross_grams"] == 1000000
    assert totals[0]["usable_grams"] == 600000
    assert totals[1]["total_cents"] == 0


def test_shred_and_product_summaries(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    seed_shredded(store, registry, facility_id, source_id)
    shred = shred_totals(store, registry, facility_id=facility_id)
    assert shred["batches"] == 1
    assert shred["input_grams"] == 600000
    assert shred["crumb_grams"] == 360000
    assert shred["steel_grams"] == 90000
    assert shred["fluff_grams"] == 60000
    assert shred["waste_grams"] == 90000
    assert shred["recovered_grams"] == 510000
    assert shred["crumb_share_bp"] == 6000
    assert shred["steel_share_bp"] == 1500
    assert shred["fluff_share_bp"] == 1000
    assert shred["recovery_bp"] == 8500
    assert shred["waste_bp"] == 1500
    assert shred["throughput_grams_per_hour"] == 300000
    crumb = crumb_summary(store, registry)
    assert crumb["live_lots"] == 1
    assert crumb["live_weight_grams"] == 360000
    assert crumb["live_total_cents"] == 17140
    steel = steel_summary(store, registry)
    assert steel["live_weight_grams"] == 90000
    assert steel["live_total_cents"] == 2700
    fluff = fluff_summary(store, registry)
    assert fluff["live_weight_grams"] == 60000
    assert fluff["live_total_cents"] == 432
    by_mesh = crumb_by_mesh(store, registry)
    assert len(by_mesh) == 1
    assert by_mesh[0]["mesh_size"] == 40
    assert by_mesh[0]["weight_grams"] == 360000
    assert by_mesh[0]["total_cents"] == 17140
    totals = crumb_status_totals(store)
    assert totals[0]["status"] == "stored"
    assert totals[0]["weight_grams"] == 360000


def test_shipment_target_and_catalogue_summaries(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    shipment_id = seed_shipment(store, registry, facility_id, source_id)
    planned = shipment_summary(store, registry)
    assert planned["shipped_grams"] == 0
    assert planned["shipped_total_cents"] == 0
    dispatch_rubber_shipment(store, registry, shipment_id)
    shipped = shipment_summary(store, registry)
    assert shipped["shipped_grams"] == 360000
    assert shipped["shipped_total_cents"] == 19800
    by_status = shipped["by_status"]
    assert isinstance(by_status, list)
    assert by_status[0]["status"] == "dispatched"
    assert by_status[0]["shipments"] == 1
    target_id = seed_target(store, registry, facility_id)
    assess_tyre_target(store, registry, target_id)
    targets = target_summary(store, registry)
    assert targets["closed_targets"] == 1
    assert targets["closed_target_grams"] == 500000
    assert targets["closed_achieved_grams"] == 600000
    assert targets["closed_attainment_bp"] == 12000
    catalogue = source_catalogue(store, registry)
    assert len(catalogue) == 1
    assert catalogue[0]["source_kind"] == "garage"
    assert catalogue[0]["status"] == "active"
    assert catalogue[0]["sources"] == 1
    assert catalogue[0]["lot_price_cents_per_kg"] == 12
    assert catalogue[0]["crumb_price_cents_per_kg"] == 45


def test_void_batch_never_counts(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    seed_shredded(store, registry, facility_id, source_id)
    batches = list_records(store, registry, "shred-batch")
    batch_id = batches[0]["id"]
    assert isinstance(batch_id, int)
    transition_record(store, registry, "shred-batch", batch_id, "void")
    shred = shred_totals(store, registry)
    assert shred["batches"] == 0
    assert shred["input_grams"] == 0
    assert shred["recovered_grams"] == 0


def test_combined_report(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    shipment_id = seed_shipment(store, registry, facility_id, source_id)
    dispatch_rubber_shipment(store, registry, shipment_id)
    target_id = seed_target(store, registry, facility_id)
    assess_tyre_target(store, registry, target_id)
    report = tyres_report(store, registry, facility_id=facility_id)
    assert report["facility_id"] == facility_id
    assert report["recovered_grams"] == 510000
    assert report["crumb_grams"] == 360000
    assert report["shipped_grams"] == 360000
    shred = report["shred"]
    assert isinstance(shred, dict)
    assert shred["recovery_bp"] == 8500
    targets = report["targets"]
    assert isinstance(targets, dict)
    assert targets["closed_attainment_bp"] == 12000
    sources = report["sources"]
    assert isinstance(sources, list)
    assert sources[0]["sources"] == 1
