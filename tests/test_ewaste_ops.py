"""E-waste operations: gate, dismantle, lots, shipments, certs."""

import pytest

from sortmark.errors import ConflictError, ValidationError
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
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry, code: str = "MRF1") -> int:
    facility = create_record(
        store, registry, "facility", {"code": code, "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_intake(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "IN-1",
    hazardous_bp: int = 400,
    contamination_bp: int = 200,
    data_bearing_units: int = 40,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "device-intake",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "Server refresh",
            "category": "server",
            "received_on": "2026-03-02",
            "units": 40,
            "gross_grams": 800000,
            "data_bearing_units": data_bearing_units,
            "battery_units": 8,
            "hazardous_bp": hazardous_bp,
            "contamination_bp": contamination_bp,
        },
    )


def seed_batch(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    intake_id: int | None,
    *,
    code: str = "DB-1",
    input_grams: int = 800000,
) -> dict[str, object]:
    values: dict[str, object] = {
        "code": code,
        "facility_id": facility_id,
        "label": "March servers",
        "started_on": "2026-03-03",
        "operator": "Jo",
        "input_grams": input_grams,
    }
    if intake_id is not None:
        values["device_intake_id"] = intake_id
    return create_record(store, registry, "dismantle-batch", values)


def test_accept_intake_values_and_gates(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    intake = seed_intake(store, registry, facility_id)
    result = accept_device_intake(store, registry, row_int(intake, "id"))
    assert result["verdict"] == "accept"
    assert result["expected_recovered_grams"] == 672000
    assert result["total_cents"] == 120960
    assert result["grams_per_unit"] == 20000
    assert result["data_bearing_share_bp"] == 10000
    stored = get_record(store, registry, "device-intake", row_int(intake, "id"))
    assert stored["status"] == "accepted"
    assert row_int(stored, "total_cents") == 120960
    with pytest.raises(ConflictError):
        accept_device_intake(store, registry, row_int(intake, "id"))


def test_accept_intake_quarantine_reject_and_rollback(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    dirty = seed_intake(store, registry, facility_id, code="IN-2", hazardous_bp=1500)
    result = accept_device_intake(store, registry, row_int(dirty, "id"))
    assert result["verdict"] == "quarantine"
    stored = get_record(store, registry, "device-intake", row_int(dirty, "id"))
    assert stored["status"] == "quarantined"
    again = accept_device_intake(store, registry, row_int(dirty, "id"))
    assert again["verdict"] == "quarantine"
    toxic = seed_intake(store, registry, facility_id, code="IN-3", hazardous_bp=3000)
    rejected = accept_device_intake(store, registry, row_int(toxic, "id"))
    assert rejected["verdict"] == "reject"
    assert get_record(store, registry, "device-intake", row_int(toxic, "id"))["status"] == (
        "rejected"
    )
    broken = seed_intake(
        store, registry, facility_id, code="IN-4", data_bearing_units=41
    )
    with pytest.raises(ValidationError):
        accept_device_intake(store, registry, row_int(broken, "id"))
    stored_broken = get_record(store, registry, "device-intake", row_int(broken, "id"))
    assert stored_broken["status"] == "received"
    assert row_int(stored_broken, "total_cents") == 0
