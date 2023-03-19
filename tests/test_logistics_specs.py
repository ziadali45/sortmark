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


def seed_booking(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    carrier = seed_carrier(store, registry, ids)
    return create_record(
        store,
        registry,
        "dispatch-booking",
        {
            "code": "BOOK1",
            "shipment_id": ids["shipment_id"],
            "carrier_id": int(str(carrier["id"])),
            "facility_id": ids["facility_id"],
            "destination": "Rotterdam",
            "destination_country": "NL",
            "export_flag": "export",
            "planned_on": "2026-12-28",
            "distance_km": 640,
            "capacity_kg": 28000,
        },
    )


def test_dispatch_booking_and_booking_bale_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    booking = seed_booking(store, registry, ids)
    assert booking["status"] == "draft"
    assert booking["booked_kg"] == 0
    assert booking["rate_id"] is None
    assert booking["unit_id"] is None
    bid = int(str(booking["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "dispatch-booking", bid, "dispatched")
    assert transition_record(store, registry, "dispatch-booking", bid, "booked")["status"] == (
        "booked"
    )
    allocation = create_record(
        store,
        registry,
        "booking-bale",
        {
            "code": "BB1",
            "booking_id": bid,
            "bale_id": ids["bale_id"],
            "weight_kg": 12000,
        },
    )
    assert allocation["status"] == "allocated"
    aid = int(str(allocation["id"]))
    assert transition_record(store, registry, "booking-bale", aid, "loaded")["status"] == "loaded"
    assert transition_record(store, registry, "booking-bale", aid, "shipped")["status"] == (
        "shipped"
    )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "dispatch-booking",
            {
                "code": "BOOK2",
                "shipment_id": ids["shipment_id"],
                "carrier_id": int(str(booking["carrier_id"])),
                "facility_id": ids["facility_id"],
                "destination": "Hull",
                "export_flag": "smuggled",
                "planned_on": "2026-12-29",
            },
        )


def test_unit_movement_and_export_document_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    booking = seed_booking(store, registry, ids)
    unit = create_record(
        store,
        registry,
        "transport-unit",
        {"code": "CONT1", "kind": "container", "capacity_kg": 26000},
    )
    movement = create_record(
        store,
        registry,
        "unit-movement",
        {
            "code": "MOV1",
            "unit_id": int(str(unit["id"])),
            "booking_id": int(str(booking["id"])),
            "from_location": "Leeds",
            "to_location": "Rotterdam",
            "moved_on": "2026-12-28",
            "distance_km": 640,
        },
    )
    assert movement["status"] == "planned"
    mid = int(str(movement["id"]))
    transit = transition_record(store, registry, "unit-movement", mid, "in_transit")
    assert transit["status"] == "in_transit"
    assert transition_record(store, registry, "unit-movement", mid, "arrived")["status"] == (
        "arrived"
    )
    document = create_record(
        store,
        registry,
        "export-document",
        {
            "code": "DOC1",
            "shipment_id": ids["shipment_id"],
            "booking_id": int(str(booking["id"])),
            "doc_type": "customs_declaration",
        },
    )
    assert document["requirement"] == "required"
    assert document["status"] == "pending"
    did = int(str(document["id"]))
    prepared = transition_record(store, registry, "export-document", did, "prepared")
    assert prepared["status"] == "prepared"
    verified = transition_record(store, registry, "export-document", did, "verified")
    assert verified["status"] == "verified"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "export-document",
            {
                "code": "DOC2",
                "shipment_id": ids["shipment_id"],
                "doc_type": "passport",
            },
        )
