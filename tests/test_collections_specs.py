"""Collections entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_collections import COLLECTIONS_SPECS, register_collections
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_collections import COLLECTIONS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def collections_registry() -> SpecRegistry:
    """App registry plus collections, exactly once either way."""
    registry = build_registry()
    if "collection-round" not in registry.names():
        register_collections(registry)
    return registry


def collections_store(path: Path) -> Store:
    """Store migrated with app migrations plus 60-62, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in COLLECTIONS_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return collections_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = collections_store(tmp_path / "collections.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility, one material and one council party."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    council = create_record(
        store, registry, "party", {"code": "CITY", "name": "City Council", "kind": "council"}
    )
    return {
        "facility_id": row_int(facility, "id"),
        "material_id": row_int(material, "id"),
        "party_id": row_int(council, "id"),
    }


def seed_round(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "ROUND-1"
) -> dict[str, object]:
    """Council round planned for four stops and 2,000 kg."""
    return create_record(
        store,
        registry,
        "collection-round",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "material_id": ids["material_id"],
            "round_on": "2027-01-06",
            "driver": "Sam Driver",
            "planned_stops": 4,
            "planned_kg": 2000,
        },
    )


def test_migration_versions_are_60_to_62() -> None:
    assert [version for version, _ in COLLECTIONS_MIGRATIONS] == [60, 61, 62]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in COLLECTIONS_SPECS] == [
        "collection-round",
        "collection-stop",
        "container-asset",
        "container-delivery",
        "missed-collection",
        "collection-crew",
        "round-weighing",
        "service-point",
    ]
    assert [spec.table for spec in COLLECTIONS_SPECS] == [
        "collection_rounds",
        "collection_stops",
        "container_assets",
        "container_deliveries",
        "missed_collections",
        "collection_crews",
        "round_weighings",
        "service_points",
    ]


def test_registry_registers_collections_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in COLLECTIONS_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in COLLECTIONS_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_round_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = create_record(
        store,
        registry,
        "collection-round",
        {
            "code": "round-9",
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "round_on": "2027-01-07",
            "driver": "Jo Driver",
        },
    )
    assert round_row["code"] == "ROUND-9"
    assert round_row["material_id"] is None
    assert round_row["vehicle_id"] is None
    assert round_row["planned_stops"] == 0
    assert round_row["status"] == "planned"
    assert get_by_code(store, registry, "collection-round", "ROUND-9")["id"] == round_row["id"]


def test_round_rejects_negative_plan(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base = {
        "code": "ROUND-X",
        "facility_id": ids["facility_id"],
        "party_id": ids["party_id"],
        "round_on": "2027-01-06",
        "driver": "Sam Driver",
    }
    with pytest.raises(ValidationError):
        create_record(store, registry, "collection-round", {**base, "planned_stops": -1})
    with pytest.raises(ValidationError):
        create_record(store, registry, "collection-round", {**base, "planned_kg": -5})
    assert list_records(store, registry, "collection-round") == []


def test_stop_container_delivery_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = seed_round(store, registry, ids)
    stop = create_record(
        store,
        registry,
        "collection-stop",
        {
            "code": "STOP-1",
            "round_id": row_int(round_row, "id"),
            "customer": "Bakery",
            "address": "1 High Street",
            "sequence": 1,
            "expected_kg": 500,
        },
    )
    assert stop["status"] == "pending"
    assert stop["collected_kg"] == 0
    container = create_record(
        store,
        registry,
        "container-asset",
        {
            "code": "SKIP-1",
            "facility_id": ids["facility_id"],
            "kind": "skip",
            "capacity_kg": 8000,
            "location": "Yard",
        },
    )
    assert container["status"] == "available"
    assert container["party_id"] is None
    delivery = create_record(
        store,
        registry,
        "container-delivery",
        {
            "code": "DEL-1",
            "container_id": row_int(container, "id"),
            "party_id": ids["party_id"],
            "delivered_on": "2027-01-07",
        },
    )
    assert delivery["action"] == "deliver"
    assert delivery["status"] == "scheduled"
    with pytest.raises(TransitionError):
        update_record(
            store, registry, "collection-stop", row_int(stop, "id"), {"status": "collected"}
        )


def test_missed_crew_weighing_point_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    round_row = seed_round(store, registry, ids)
    missed = create_record(
        store,
        registry,
        "missed-collection",
        {
            "code": "MISS-1",
            "round_id": row_int(round_row, "id"),
            "party_id": ids["party_id"],
            "reported_on": "2027-01-06",
            "reason": "blocked",
        },
    )
    assert missed["status"] == "reported"
    assert missed["stop_id"] is None
    crew = create_record(
        store,
        registry,
        "collection-crew",
        {
            "code": "CREW-1",
            "facility_id": ids["facility_id"],
            "round_id": row_int(round_row, "id"),
            "member": "Alex Loader",
            "shift_on": "2027-01-06",
        },
    )
    assert crew["role"] == "loader"
    assert crew["status"] == "rostered"
    weighing = create_record(
        store,
        registry,
        "round-weighing",
        {
            "code": "WEIGH-1",
            "round_id": row_int(round_row, "id"),
            "weighed_on": "2027-01-06",
            "gross_kg": 18000,
            "tare_kg": 16000,
            "net_kg": 2000,
        },
    )
    assert weighing["status"] == "recorded"
    point = create_record(
        store,
        registry,
        "service-point",
        {
            "code": "POINT-1",
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "label": "Bakery rear",
            "material_id": ids["material_id"],
        },
    )
    assert point["containers"] == 1
    assert point["frequency_days"] == 7
    assert point["status"] == "active"
    worked = transition_record(store, registry, "collection-crew", row_int(crew, "id"), "worked")
    assert worked["status"] == "worked"
    with pytest.raises(ConflictError):
        seed_round(store, registry, ids)
