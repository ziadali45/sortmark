"""Shared seeding for tyre tests: facility, source, lot, shredding.

Helpers write through the record engine or a domain operation
and move status through transitions, as the CLI would."""

from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.tyres import receive_tyre_lot
from sortmark.tyres_ops import plan_rubber_shipment, set_tyre_target, shred_tyre_lot


def _record_id(result: dict[str, object], key: str) -> int:
    record = result[key]
    if not isinstance(record, dict):
        raise TypeError(f"{key} result must be a record")
    return row_int(record, "id")


def seed_facility(store: Store, registry: SpecRegistry, code: str = "MRF1") -> int:
    facility = create_record(
        store, registry, "facility", {"code": code, "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_source(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str = "GARAGE-A",
    source_kind: str = "garage",
    wear_limit_bp: int = 8500,
    activate: bool = True,
) -> int:
    """Garage source: wear limit 8500, purity floor 9200, prices 12/45/30/8."""
    source = create_record(
        store,
        registry,
        "tyre-source",
        {
            "code": code,
            "label": "City garages",
            "source_kind": source_kind,
            "wear_limit_bp": wear_limit_bp,
            "min_crumb_purity_bp": 9200,
            "lot_price_cents_per_kg": 12,
            "crumb_price_cents_per_kg": 45,
            "steel_price_cents_per_kg": 30,
            "fluff_price_cents_per_kg": 8,
        },
    )
    source_id = row_int(source, "id")
    if activate:
        transition_record(store, registry, "tyre-source", source_id, "active")
    return source_id


def seed_lot(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    source_id: int,
    *,
    code: str = "LOT1",
    tyre_count: int = 100,
    gross_grams: int = 1000000,
    wear_bp: int = 4000,
) -> int:
    """100 tyres, 1,000,000 g at 4000 bp wear: usable 600,000 g."""
    result = receive_tyre_lot(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-03-02",
        tyre_count=tyre_count,
        gross_grams=gross_grams,
        wear_bp=wear_bp,
    )
    return _record_id(result, "lot")


def seed_shredded(
    store: Store, registry: SpecRegistry, facility_id: int, source_id: int
) -> dict[str, object]:
    """Seeded lot shredded: 600k in, 360k crumb, 90k steel, 60k fluff."""
    lot_id = seed_lot(store, registry, facility_id, source_id)
    return shred_tyre_lot(
        store,
        registry,
        code="SHRED1",
        crumb_code="CRUMB1",
        steel_code="STEEL1",
        fluff_code="FLUFF1",
        facility_id=facility_id,
        tyre_lot_id=lot_id,
        shredded_on="2026-03-03",
        input_grams=600000,
        crumb_grams=360000,
        steel_grams=90000,
        fluff_grams=60000,
        minutes=120,
        mesh_size=40,
        crumb_purity_bp=9600,
        steel_purity_bp=9600,
        fluff_moisture_bp=1000,
    )


def seed_crumb_lot(store: Store, registry: SpecRegistry, facility_id: int, source_id: int) -> int:
    result = seed_shredded(store, registry, facility_id, source_id)
    return _record_id(result, "crumb_lot")


def seed_shipment(store: Store, registry: SpecRegistry, facility_id: int, source_id: int) -> int:
    """Planned shipment of the seeded crumb at 55 cents per kg."""
    crumb_id = seed_crumb_lot(store, registry, facility_id, source_id)
    result = plan_rubber_shipment(
        store,
        registry,
        code="SHIP1",
        facility_id=facility_id,
        planned_on="2026-03-04",
        weight_grams=360000,
        price_cents_per_kg=55,
        crumb_lot_id=crumb_id,
    )
    return _record_id(result, "shipment")


def seed_target(store: Store, registry: SpecRegistry, facility_id: int) -> int:
    """March target: 500,000 usable grams over 31 days."""
    result = set_tyre_target(
        store,
        registry,
        code="TARGET1",
        facility_id=facility_id,
        label="March recovery",
        period_start="2026-03-01",
        period_days=31,
        target_grams=500000,
    )
    return _record_id(result, "target")
