import pytest

from sortmark.app import build_registry
from sortmark.domain_logistics import LOGISTICS_SPECS, register_logistics
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records
from sortmark.schema_logistics import LOGISTICS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Facility, material, buyer, haulier party, shipment and bale."""
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    buyer = create_record(
        store,
        registry,
        "party",
        {"code": "BUYER1", "name": "Repro Ltd", "kind": "buyer"},
    )
    haulier = create_record(
        store,
        registry,
        "party",
        {"code": "HAUL1", "name": "Swift Haulage", "kind": "haulier"},
    )
    shipment = create_record(
        store,
        registry,
        "shipment",
        {
            "code": "SHIP1",
            "facility_id": int(str(facility["id"])),
            "party_id": int(str(buyer["id"])),
            "material_id": int(str(material["id"])),
            "bale_count": 2,
            "total_kg": 24000,
            "price_cents_per_tonne": 13200,
        },
    )
    bale = create_record(
        store,
        registry,
        "bale",
        {
            "code": "BALE1",
            "facility_id": int(str(facility["id"])),
            "material_id": int(str(material["id"])),
            "weight_kg": 12000,
            "produced_on": "2026-12-20",
        },
    )
    return {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "buyer_id": int(str(buyer["id"])),
        "haulier_id": int(str(haulier["id"])),
        "shipment_id": int(str(shipment["id"])),
        "bale_id": int(str(bale["id"])),
    }


def seed_carrier(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "carrier",
        {
            "code": "CAR1",
            "party_id": ids["haulier_id"],
            "licence_ref": "LIC-88",
            "licence_expires_on": "2027-06-30",
            "insurance_expires_on": "2027-03-31",
            "max_payload_kg": 29000,
        },
    )


def test_migration_versions_are_21_22_23(store: Store) -> None:
    assert [version for version, _ in LOGISTICS_MIGRATIONS] == [21, 22, 23]
    assert store.migrate(LOGISTICS_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "carriers",
        "haulage_rates",
        "transport_units",
        "dispatch_bookings",
        "booking_bales",
        "unit_movements",
        "export_documents",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_logistics_adds_seven_entities(registry: SpecRegistry) -> None:
    names = registry.names()
    for name in (
        "carrier",
        "haulage-rate",
        "transport-unit",
        "dispatch-booking",
        "booking-bale",
        "unit-movement",
        "export-document",
    ):
        assert name in names
    assert [spec.name for spec in LOGISTICS_SPECS] == [
        "carrier",
        "haulage-rate",
        "transport-unit",
        "dispatch-booking",
        "booking-bale",
        "unit-movement",
        "export-document",
    ]
    with pytest.raises(ValueError):
        register_logistics(registry)
    assert build_registry().names()[-7:] == registry.names()[-7:]


def test_carrier_defaults_lifecycle_and_bad_values(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    assert carrier["mode"] == "road"
    assert carrier["status"] == "active"
    assert carrier["max_payload_kg"] == 29000
    cid = int(str(carrier["id"]))
    assert get_by_code(store, registry, "carrier", "car1")["id"] == cid
    suspended = transition_record(store, registry, "carrier", cid, "suspended")
    assert suspended["status"] == "suspended"
    assert transition_record(store, registry, "carrier", cid, "active")["status"] == "active"
    with pytest.raises(TransitionError):
        update_record(store, registry, "carrier", cid, {"status": "retired"})
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "carrier",
            {"code": "CAR2", "party_id": ids["haulier_id"], "mode": "air"},
        )
    with pytest.raises(ValidationError):
        create_record(store, registry, "carrier", {"code": "CAR3", "party_id": 9999})


def test_haulage_rate_and_transport_unit_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    rate = create_record(
        store,
        registry,
        "haulage-rate",
        {
            "code": "RATE1",
            "carrier_id": int(str(carrier["id"])),
            "facility_id": ids["facility_id"],
            "origin": "Leeds",
            "destination": "Rotterdam",
            "distance_km": 640,
            "rate_cents_per_tonne_km": 12,
            "min_charge_cents": 45000,
            "fuel_surcharge_bp": 850,
            "valid_from": "2026-12-01",
            "valid_to": "2027-03-31",
        },
    )
    assert rate["status"] == "draft"
    assert rate["rate_cents_per_tonne_km"] == 12
    rid = int(str(rate["id"]))
    assert transition_record(store, registry, "haulage-rate", rid, "active")["status"] == "active"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "haulage-rate",
            {
                "code": "RATE2",
                "carrier_id": int(str(carrier["id"])),
                "origin": "Leeds",
                "destination": "Hull",
                "distance_km": 0,
                "valid_from": "2026-12-01",
                "valid_to": "2027-03-31",
            },
        )
    unit = create_record(
        store,
        registry,
        "transport-unit",
        {
            "code": "TRL1",
            "carrier_id": int(str(carrier["id"])),
            "facility_id": ids["facility_id"],
            "capacity_kg": 28000,
            "tare_kg": 6500,
        },
    )
    assert unit["kind"] == "trailer"
    assert unit["status"] == "available"
    uid = int(str(unit["id"]))
    assert transition_record(store, registry, "transport-unit", uid, "loading")["status"] == (
        "loading"
    )
    moved = transition_record(store, registry, "transport-unit", uid, "in_transit")
    assert moved["status"] == "in_transit"
    assert len(list_records(store, registry, "transport-unit")) == 1
