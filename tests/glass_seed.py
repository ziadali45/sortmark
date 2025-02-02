"""Shared glass seed records for logic, report and CLI tests."""

from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_source(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "cullet-source",
        {
            "code": "SRC-1",
            "facility_id": facility_id,
            "label": "Kerbside clear",
            "kind": "kerbside",
            "colour": "clear",
            "expected_kg_per_day": 20000,
            "contamination_limit_bp": 500,
            "purchase_cents_per_tonne": 1200,
        },
    )


def seed_bunker(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "BNK-CLR",
    colour: str = "clear",
    capacity_kg: int = 100000,
    stock_kg: int = 0,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "cullet-bunker",
        {
            "code": code,
            "facility_id": facility_id,
            "label": f"{colour} bunker",
            "colour": colour,
            "capacity_kg": capacity_kg,
            "stock_kg": stock_kg,
        },
    )


def seed_base(store: Store, registry: SpecRegistry) -> tuple[int, int, int]:
    """Facility, source and clear bunker ids for logic tests."""
    facility_id = seed_facility(store, registry)
    source = seed_source(store, registry, facility_id)
    bunker = seed_bunker(store, registry, facility_id)
    return facility_id, row_int(source, "id"), row_int(bunker, "id")
