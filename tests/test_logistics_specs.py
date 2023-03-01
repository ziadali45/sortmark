import pytest

from sortmark.app import build_registry
from sortmark.domain_logistics import LOGISTICS_SPECS, register_logistics
from sortmark.records import create_record
from sortmark.schema_logistics import LOGISTICS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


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
