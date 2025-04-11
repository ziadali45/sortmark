"""E-waste entity specs, schema migrations and record wiring."""

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_ewaste import EWASTE_SPECS
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_ewaste import EWASTE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_intake(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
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


def test_ewaste_specs_registered_with_migrations(store: Store) -> None:
    registry = build_registry()
    assert [spec.name for spec in EWASTE_SPECS] == [
        "device-intake",
        "dismantle-batch",
        "circuit-board-lot",
        "battery-lot",
        "cable-lot",
        "hazardous-component",
        "ewaste-shipment",
        "data-destruction-cert",
    ]
    for spec in EWASTE_SPECS:
        assert registry.get(spec.name).table == spec.table
    assert [version for version, _ in EWASTE_MIGRATIONS] == [93, 94, 95]
    versions = [version for version, _ in all_migrations()]
    assert versions == sorted(set(versions))
    assert store.applied_migrations()[-3:] == [93, 94, 95]
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_intake_and_batch_defaults_and_transitions(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    intake = seed_intake(store, registry, facility_id)
    assert intake["status"] == "received"
    assert intake["party_id"] is None
    assert row_int(intake, "expected_recovered_grams") == 0
    assert get_by_code(store, registry, "device-intake", "IN-1")["label"] == "Server refresh"
    for target in ("accepted", "dismantled", "closed"):
        moved = transition_record(store, registry, "device-intake", row_int(intake, "id"), target)
        assert moved["status"] == target
    with pytest.raises(TransitionError):
        transition_record(store, registry, "device-intake", row_int(intake, "id"), "accepted")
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
    assert batch["status"] == "planned"
    updated = update_record(
        store, registry, "dismantle-batch", row_int(batch, "id"), {"recovered_grams": 10}
    )
    assert row_int(updated, "recovered_grams") == 10
    assert [row["code"] for row in list_records(store, registry, "dismantle-batch")] == ["DB-1"]


def test_lot_records_and_transitions(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    board = create_record(
        store,
        registry,
        "circuit-board-lot",
        {
            "code": "CB-1",
            "facility_id": facility_id,
            "label": "Server boards",
            "grade": "server",
            "grams": 12000,
            "contamination_bp": 300,
        },
    )
    assert board["status"] == "stored"
    assert board["dismantle_batch_id"] is None
    for target in ("reserved", "shipped"):
        moved = transition_record(
            store, registry, "circuit-board-lot", row_int(board, "id"), target
        )
        assert moved["status"] == target
    battery = create_record(
        store,
        registry,
        "battery-lot",
        {
            "code": "BAT-1",
            "facility_id": facility_id,
            "label": "Laptop packs",
            "chemistry": "lithium_ion",
            "units": 100,
            "grams": 45000,
            "damaged_units": 4,
            "state_of_charge_bp": 3000,
        },
    )
    assert battery["hazard_class"] == "low"
    assert battery["status"] == "stored"
    quarantined = transition_record(
        store, registry, "battery-lot", row_int(battery, "id"), "quarantined"
    )
    assert quarantined["status"] == "quarantined"
    cable = create_record(
        store,
        registry,
        "cable-lot",
        {
            "code": "CAB-1",
            "facility_id": facility_id,
            "label": "Power leads",
            "cable_type": "copper",
            "grams": 30000,
            "copper_bp": 5500,
            "insulation_bp": 3500,
        },
    )
    assert cable["status"] == "stored"
    assert row_int(cable, "copper_bp") == 5500


def test_hazardous_shipment_cert_and_validation(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    intake_id = row_int(seed_intake(store, registry, facility_id), "id")
    hazardous = create_record(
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
    assert hazardous["status"] == "stored"
    for target in ("manifested", "disposed"):
        moved = transition_record(
            store, registry, "hazardous-component", row_int(hazardous, "id"), target
        )
        assert moved["status"] == target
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
    assert shipment["status"] == "planned"
    cert = create_record(
        store,
        registry,
        "data-destruction-cert",
        {
            "code": "CERT-1",
            "facility_id": facility_id,
            "device_intake_id": intake_id,
            "label": "Server drives",
            "method": "shred",
            "units": 40,
            "destroyed_on": "2026-03-04",
        },
    )
    assert cert["status"] == "draft"
    issued = transition_record(
        store, registry, "data-destruction-cert", row_int(cert, "id"), "issued"
    )
    assert issued["status"] == "issued"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "device-intake",
            {
                "code": "IN-BAD",
                "facility_id": facility_id,
                "label": "Bad category",
                "category": "toaster",
                "received_on": "2026-03-02",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "data-destruction-cert",
            {
                "code": "CERT-BAD",
                "facility_id": facility_id,
                "device_intake_id": 999,
                "label": "Missing intake",
                "destroyed_on": "2026-03-04",
            },
        )
