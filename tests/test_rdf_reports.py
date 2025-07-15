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
    tests_by_method,
)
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
