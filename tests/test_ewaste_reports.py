"""E-waste reports: SQL aggregates over intakes, lots, shipments."""

import pytest

from sortmark.errors import ValidationError
from sortmark.ewaste_ops import (
    accept_device_intake,
    book_cable_lot,
    book_circuit_board_lot,
    classify_battery_lot,
    complete_dismantle_batch,
    dispatch_ewaste_shipment,
    issue_destruction_cert,
    manifest_hazardous_component,
)
from sortmark.ewaste_reports import (
    battery_lots_by_chemistry,
    board_lots_by_grade,
    cable_lots_by_type,
    destruction_summary,
    dismantle_summary,
    ewaste_report,
    hazardous_by_kind,
    intakes_by_category,
    open_intakes,
    shipments_by_status,
)
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_plant(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    facility_id = row_int(facility, "id")
    intake = create_record(
        store,
        registry,
        "device-intake",
        {
            "code": "IN-1",
            "facility_id": facility_id,
            "label": "Server refresh",
            "category": "server",
            "received_on": "2026-03-02",
            "units": 40,
            "gross_grams": 800000,
            "data_bearing_units": 40,
            "battery_units": 8,
            "hazardous_bp": 400,
            "contamination_bp": 200,
        },
    )
    accept_device_intake(store, registry, row_int(intake, "id"))
    batch = create_record(
        store,
        registry,
        "dismantle-batch",
        {
            "code": "DB-1",
            "facility_id": facility_id,
            "device_intake_id": row_int(intake, "id"),
            "label": "March servers",
            "started_on": "2026-03-03",
            "operator": "Jo",
            "input_grams": 800000,
        },
    )
    complete_dismantle_batch(
        store,
        registry,
        row_int(batch, "id"),
        recovered_grams=672000,
        residue_grams=90000,
        hazardous_grams=20000,
        units_processed=40,
    )
    book_circuit_board_lot(
        store,
        registry,
        code="CB-1",
        facility_id=facility_id,
        label="Server boards",
        grade="server",
        grams=12000,
        contamination_bp=300,
        dismantle_batch_id=row_int(batch, "id"),
    )
    battery = create_record(
        store,
        registry,
        "battery-lot",
        {
            "code": "BAT-1",
            "facility_id": facility_id,
            "dismantle_batch_id": row_int(batch, "id"),
            "label": "Laptop packs",
            "chemistry": "lithium_ion",
            "units": 100,
            "grams": 45000,
            "damaged_units": 10,
            "state_of_charge_bp": 5000,
        },
    )
    classify_battery_lot(store, registry, row_int(battery, "id"))
    book_cable_lot(
        store,
        registry,
        code="CAB-1",
        facility_id=facility_id,
        label="Power leads",
        cable_type="copper",
        grams=30000,
        copper_bp=5500,
        insulation_bp=3500,
        dismantle_batch_id=row_int(batch, "id"),
    )
    return facility_id


def seed_outbound(store: Store, registry: SpecRegistry, facility_id: int) -> None:
    component = create_record(
        store,
        registry,
        "hazardous-component",
        {
            "code": "HAZ-1",
            "facility_id": facility_id,
            "label": "CRT tubes",
            "kind": "crt",
            "units": 12,
            "grams": 90000,
        },
    )
    manifest_hazardous_component(store, registry, row_int(component, "id"))
    shipment = create_record(
        store,
        registry,
        "ewaste-shipment",
        {
            "code": "EW-SH-1",
            "facility_id": facility_id,
            "label": "Boards to smelter",
            "destination": "Antwerp",
            "shipped_on": "2026-03-10",
            "grams": 12000,
            "value_cents": 17000,
            "freight_cents": 2000,
            "handling_bp": 250,
        },
    )
    dispatch_ewaste_shipment(store, registry, row_int(shipment, "id"))
    intake = create_record(
        store,
        registry,
        "device-intake",
        {
            "code": "IN-2",
            "facility_id": facility_id,
            "label": "Phone returns",
            "category": "phone",
            "received_on": "2026-03-05",
            "units": 200,
            "gross_grams": 40000,
            "data_bearing_units": 200,
        },
    )
    cert = create_record(
        store,
        registry,
        "data-destruction-cert",
        {
            "code": "CERT-1",
            "facility_id": facility_id,
            "device_intake_id": row_int(intake, "id"),
            "label": "Phone boards",
            "method": "shred",
            "units": 200,
            "destroyed_on": "2026-03-06",
        },
    )
    issue_destruction_cert(store, registry, row_int(cert, "id"))


def test_intake_and_dismantle_reports(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_plant(store, registry)
    seed_outbound(store, registry, facility_id)
    intakes = intakes_by_category(store)
    assert [(row["category"], row["status"]) for row in intakes] == [
        ("phone", "received"),
        ("server", "dismantled"),
    ]
    server = intakes[1]
    assert server["units"] == 40
    assert server["gross_grams"] == 800000
    assert server["expected_recovered_grams"] == 672000
    assert server["grams_per_unit"] == 20000
    assert server["total_cents"] == 120960
    summary = dismantle_summary(store)
    assert summary["batches"] == 1
    assert summary["input_grams"] == 800000
    assert summary["recovered_grams"] == 672000
    assert summary["loss_grams"] == 18000
    assert summary["yield_bp"] == 8400
    assert summary["residue_bp"] == 1125
    assert summary["hazardous_bp"] == 250
    waiting = open_intakes(store, on_date="2026-03-12")
    assert len(waiting) == 1
    assert waiting[0]["code"] == "IN-2"
    assert waiting[0]["days_waiting"] == 7
    with pytest.raises(ValidationError):
        open_intakes(store, on_date="12-03-2026")
