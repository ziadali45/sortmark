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
