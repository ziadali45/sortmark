import pytest

from sortmark.bales import grade_bale, grade_for, price_shipment, shipment_value_cents
from sortmark.errors import ValidationError
from sortmark.loads import acceptance_decision, net_weight_kg, process_load, receive_load
from sortmark.records import create_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {
            "code": "PET",
            "name": "PET bottles",
            "category": "plastic",
            "target_contamination_bp": 500,
            "reject_contamination_bp": 2500,
            "price_cents_per_tonne": 12000,
        },
    )
    party = create_record(
        store, registry, "party", {"code": "COUNCIL1", "name": "City", "kind": "council"}
    )
    return {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "party_id": int(str(party["id"])),
    }


def test_net_weight_exact() -> None:
    assert net_weight_kg(26000, 14000) == 12000
    with pytest.raises(ValidationError):
        net_weight_kg(14000, 14000)


def test_acceptance_threshold_boundary() -> None:
    assert acceptance_decision(2500, 2500) == "accepted"
    assert acceptance_decision(2501, 2500) == "rejected"


def test_receive_load_accepts_and_processes(store: Store, registry: SpecRegistry) -> None:
    ids = seed(store, registry)
    load = receive_load(
        store,
        registry,
        {
            "code": "LOAD1",
            **ids,
            "gross_kg": 26000,
            "tare_kg": 14000,
            "contamination_bp": 800,
            "arrived_on": "2026-12-25",
        },
    )
    assert load["net_kg"] == 12000
    assert load["status"] == "accepted"
    processed = process_load(store, registry, int(str(load["id"])))
    assert processed["status"] == "processed"


def test_receive_load_rejects_dirty(store: Store, registry: SpecRegistry) -> None:
    ids = seed(store, registry)
    load = receive_load(
        store,
        registry,
        {
            "code": "LOAD2",
            **ids,
            "gross_kg": 20000,
            "tare_kg": 14000,
            "contamination_bp": 4000,
            "arrived_on": "2026-12-25",
        },
    )
    assert load["status"] == "rejected"
    assert load["net_kg"] == 6000


def test_grade_bands_exact() -> None:
    assert grade_for(500, 500, 2500) == "a"
    assert grade_for(501, 500, 2500) == "b"
    assert grade_for(1000, 500, 2500) == "b"
    assert grade_for(1001, 500, 2500) == "c"
    assert grade_for(2500, 500, 2500) == "c"
    assert grade_for(2501, 500, 2500) == "reject"


def test_grade_bale_and_reject(store: Store, registry: SpecRegistry) -> None:
    ids = seed(store, registry)
    bale = create_record(
        store,
        registry,
        "bale",
        {
            "code": "BALE1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "weight_kg": 420,
            "contamination_bp": 9000,
            "produced_on": "2026-12-25",
        },
    )
    graded = grade_bale(store, registry, int(str(bale["id"])))
    assert graded["grade"] == "reject"
    assert graded["status"] == "rejected"


def test_shipment_value_rounding() -> None:
    assert shipment_value_cents(12000, 12000) == 144000
    assert shipment_value_cents(1, 500) == 1  # half cent rounds up
    assert shipment_value_cents(1, 499) == 0
    assert shipment_value_cents(0, 12000) == 0


def test_price_shipment(store: Store, registry: SpecRegistry) -> None:
    ids = seed(store, registry)
    shipment = create_record(
        store,
        registry,
        "shipment",
        {
            "code": "SHIP1",
            **ids,
            "bale_count": 28,
            "total_kg": 12000,
            "price_cents_per_tonne": 12000,
        },
    )
    priced = price_shipment(store, registry, int(str(shipment["id"])))
    assert priced["total_cents"] == 144000
