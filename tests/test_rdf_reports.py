"""RDF reports: grouped totals, standings and open feedstock."""

import pytest

from sortmark.errors import ValidationError
from sortmark.rdf_ops import (
    accept_rdf_feedstock,
    assess_rdf_target,
    book_aggregate_lot,
    book_rdf_bale,
    complete_rdf_batch,
    dispatch_rdf_shipment,
    issue_calorific_test,
    manifest_fines_lot,
)
from sortmark.rdf_reports import (
    aggregates_by_type,
    bales_by_grade,
    batch_summary,
    feedstock_by_category,
    fines_by_status,
    open_feedstock,
    rdf_report,
    shipments_by_status,
    targets_by_status,
)
from sortmark.rdf_reports import tests_by_method as calorific_tests_by_method
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_plant(store: Store, registry: SpecRegistry) -> int:
    """One accepted feedstock through to bales, lots and a target."""
    facility_id = seed_facility(store, registry)
    feedstock = create_record(
        store,
        registry,
        "rdf-feedstock",
        {
            "code": "FS-1",
            "facility_id": facility_id,
            "label": "Plastic rejects",
            "category": "plastic_reject",
            "received_on": "2026-03-02",
            "gross_grams": 2_000_000,
            "moisture_bp": 1000,
            "chlorine_bp": 40,
            "inert_bp": 500,
        },
    )
    accept_rdf_feedstock(store, registry, row_int(feedstock, "id"))
    batch = create_record(
        store,
        registry,
        "rdf-batch",
        {
            "code": "RB-1",
            "facility_id": facility_id,
            "rdf_feedstock_id": row_int(feedstock, "id"),
            "label": "March shred",
            "started_on": "2026-03-03",
            "operator": "Jo",
            "input_grams": 2_000_000,
        },
    )
    complete_rdf_batch(
        store,
        registry,
        row_int(batch, "id"),
        rdf_grams=1_520_000,
        aggregate_grams=200_000,
        fines_grams=150_000,
        reject_grams=100_000,
    )
    booked = book_rdf_bale(
        store,
        registry,
        code="BALE-1",
        facility_id=facility_id,
        label="Kiln bale",
        grade="standard",
        grams=1_000_000,
        volume_litres=1800,
        calorific_kj_per_kg=19000,
        moisture_bp=1000,
        chlorine_bp=40,
        rdf_batch_id=row_int(batch, "id"),
    )
    bale = booked["bale"]
    assert isinstance(bale, dict)
    book_aggregate_lot(
        store,
        registry,
        code="AGG-1",
        facility_id=facility_id,
        label="Crushed concrete",
        aggregate_type="crushed_concrete",
        grading="fine",
        grams=2_000_000,
        fines_bp=400,
        contamination_bp=100,
        rdf_batch_id=row_int(batch, "id"),
    )
    fines = create_record(
        store,
        registry,
        "fines-lot",
        {
            "code": "FIN-1",
            "facility_id": facility_id,
            "rdf_batch_id": row_int(batch, "id"),
            "label": "Screen fines",
            "grams": 800_000,
            "organic_bp": 4000,
            "moisture_bp": 3500,
        },
    )
    manifest_fines_lot(store, registry, row_int(fines, "id"))
    test = create_record(
        store,
        registry,
        "calorific-test",
        {
            "code": "CT-1",
            "facility_id": facility_id,
            "rdf_bale_id": row_int(bale, "id"),
            "label": "March sample",
            "tested_on": "2026-03-04",
            "calorific_kj_per_kg": 19000,
            "moisture_bp": 1000,
            "chlorine_bp": 40,
            "ash_bp": 1200,
        },
    )
    issue_calorific_test(store, registry, row_int(test, "id"))
    shipment = create_record(
        store,
        registry,
        "rdf-shipment",
        {
            "code": "SHIP-1",
            "facility_id": facility_id,
            "label": "Kiln load",
            "destination": "Cement works",
            "shipped_on": "2026-03-05",
            "grams": 20_000_000,
            "bales": 40,
            "value_cents": 500_000,
            "freight_cents": 80_000,
            "handling_bp": 250,
        },
    )
    dispatch_rdf_shipment(store, registry, row_int(shipment, "id"))
    target = create_record(
        store,
        registry,
        "rdf-target",
        {
            "code": "TGT-1",
            "facility_id": facility_id,
            "label": "March target",
            "starts_on": "2026-03-01",
            "ends_on": "2026-03-31",
            "target_grams": 1_000_000,
            "bonus_cents_per_kg": 6,
        },
    )
    assess_rdf_target(store, registry, row_int(target, "id"), achieved_grams=1_100_000)
    return facility_id


def test_feedstock_and_batch_reports(store: Store, registry: SpecRegistry) -> None:
    seed_plant(store, registry)
    feedstock = feedstock_by_category(store)
    assert len(feedstock) == 1
    assert feedstock[0]["category"] == "plastic_reject"
    assert feedstock[0]["status"] == "processed"
    assert feedstock[0]["gross_grams"] == 2_000_000
    assert feedstock[0]["expected_rdf_grams"] == 1_520_000
    assert feedstock[0]["mean_moisture_bp"] == 1000
    assert feedstock[0]["mean_chlorine_bp"] == 40
    assert feedstock[0]["total_cents"] == 72960
    summary = batch_summary(store)
    assert summary["batches"] == 1
    assert summary["input_grams"] == 2_000_000
    assert summary["rdf_grams"] == 1_520_000
    assert summary["loss_grams"] == 30_000
    assert summary["yield_bp"] == 7600
    assert summary["aggregate_bp"] == 1000
    assert summary["fines_bp"] == 750
    assert summary["reject_bp"] == 500


def test_bale_aggregate_and_fines_reports(store: Store, registry: SpecRegistry) -> None:
    seed_plant(store, registry)
    bales = bales_by_grade(store)
    assert len(bales) == 1
    assert bales[0]["grade"] == "standard"
    assert bales[0]["grams"] == 1_000_000
    assert bales[0]["total_cents"] == 46740
    assert bales[0]["mean_cents_per_kg"] == 47
    assert bales[0]["mean_calorific_kj_per_kg"] == 19000
    assert bales[0]["calorific_band"] == "premium"
    assert bales[0]["mean_chlorine_bp"] == 40
    assert bales[0]["density_kg_per_m3"] == 556
    aggregates = aggregates_by_type(store)
    assert aggregates[0]["aggregate_type"] == "crushed_concrete"
    assert aggregates[0]["grading"] == "fine"
    assert aggregates[0]["total_cents"] == 19602
    assert aggregates[0]["mean_fines_bp"] == 400
    assert aggregates[0]["mean_contamination_bp"] == 100
    fines = fines_by_status(store)
    assert fines[0]["status"] == "manifested"
    assert fines[0]["grams"] == 800_000
    assert fines[0]["mean_organic_bp"] == 4000
    assert fines[0]["total_cents"] == 13440


def test_test_shipment_and_target_reports(store: Store, registry: SpecRegistry) -> None:
    seed_plant(store, registry)
    tests = calorific_tests_by_method(store)
    assert tests[0]["method"] == "bomb"
    assert tests[0]["tests"] == 1
    assert tests[0]["mean_calorific_kj_per_kg"] == 19000
    assert tests[0]["calorific_band"] == "premium"
    assert tests[0]["mean_chlorine_bp"] == 40
    assert tests[0]["total_cents"] == 8500
    shipments = shipments_by_status(store)
    assert shipments[0]["status"] == "dispatched"
    assert shipments[0]["grams_per_bale"] == 500_000
    assert shipments[0]["total_cents"] == 407500
    assert shipments[0]["value_cents_per_kg"] == 25
    targets = targets_by_status(store)
    assert targets[0]["status"] == "met"
    assert targets[0]["attainment_bp"] == 11000
    assert targets[0]["verdict"] == "met"
    assert targets[0]["total_cents"] == 600


def test_open_feedstock_and_combined_report(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_plant(store, registry)
    create_record(
        store,
        registry,
        "rdf-feedstock",
        {
            "code": "FS-2",
            "facility_id": facility_id,
            "label": "Waiting load",
            "category": "mixed_msw",
            "received_on": "2026-03-01",
            "gross_grams": 500_000,
            "moisture_bp": 3000,
            "chlorine_bp": 60,
        },
    )
    waiting = open_feedstock(store, on_date="2026-03-06")
    assert len(waiting) == 1
    assert waiting[0]["code"] == "FS-2"
    assert waiting[0]["days_waiting"] == 5
    assert waiting[0]["status"] == "received"
    report = rdf_report(store, registry, on_date="2026-03-06")
    assert report["on_date"] == "2026-03-06"
    assert report["feedstock_grams"] == 2_500_000
    assert report["stored_bale_grams"] == 1_000_000
    assert report["manifested_fines_grams"] == 800_000
    assert report["open_feedstock_count"] == 1
    batches = report["batches"]
    assert isinstance(batches, dict)
    assert batches["yield_bp"] == 7600
    with pytest.raises(ValidationError):
        rdf_report(store, registry, on_date="06-03-2026")


def test_empty_reports(store: Store, registry: SpecRegistry) -> None:
    assert feedstock_by_category(store) == []
    assert bales_by_grade(store) == []
    assert aggregates_by_type(store) == []
    assert fines_by_status(store) == []
    assert calorific_tests_by_method(store) == []
    assert shipments_by_status(store) == []
    assert targets_by_status(store) == []
    summary = batch_summary(store)
    assert summary == {"batches": 0, "input_grams": 0, "rdf_grams": 0, "yield_bp": 0}
    report = rdf_report(store, registry, on_date="2026-03-06")
    assert report["feedstock_grams"] == 0
    assert report["open_feedstock_count"] == 0
