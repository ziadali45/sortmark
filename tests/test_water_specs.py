"""Water entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_water import WATER_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_water import WATER_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "water.db")
    opened.migrate(all_migrations())
    yield opened
    opened.close()


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_source(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "water-source",
        {
            "code": "SRC-1",
            "facility_id": facility_id,
            "label": "Borehole",
            "kind": "borehole",
            "daily_limit_litres": 50000,
            "cost_cents_per_kilolitre": 120,
        },
    )


def seed_tank(
    store: Store, registry: SpecRegistry, facility_id: int, source_id: int
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "water-tank",
        {
            "code": "TNK-1",
            "facility_id": facility_id,
            "source_id": source_id,
            "label": "Dust tank",
            "capacity_litres": 20000,
            "current_litres": 12000,
            "low_level_litres": 2000,
            "cleaned_on": "2026-01-05",
        },
    )


def test_water_specs_registered_with_migrations() -> None:
    registry = build_registry()
    assert [spec.name for spec in WATER_SPECS] == [
        "water-source",
        "water-tank",
        "tank-reading",
        "dust-suppression-run",
        "washdown-event",
        "water-quality-test",
        "leak-report",
        "water-target",
    ]
    for spec in WATER_SPECS:
        assert spec.name in registry.names()
    assert [version for version, _ in WATER_MIGRATIONS] == [66, 67, 68]
    versions = [version for version, _ in all_migrations()]
    assert versions == sorted(versions)
    assert versions[-1] == 104


def test_source_and_tank_defaults_and_refs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source = seed_source(store, registry, facility_id)
    assert source["status"] == "active"
    assert source["daily_limit_litres"] == 50000
    tank = seed_tank(store, registry, facility_id, row_int(source, "id"))
    assert tank["status"] == "in_service"
    assert tank["current_litres"] == 12000
    assert get_by_code(store, registry, "water-tank", "TNK-1")["label"] == "Dust tank"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "water-tank",
            {
                "code": "TNK-2",
                "facility_id": facility_id,
                "source_id": 9999,
                "label": "Ghost",
                "cleaned_on": "2026-01-05",
            },
        )


def test_source_kind_choice_and_status_bypass_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "water-source",
            {"code": "SRC-X", "facility_id": facility_id, "label": "River", "kind": "river"},
        )
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "water-source",
            {
                "code": "SRC-Y",
                "facility_id": facility_id,
                "label": "Mains",
                "status": "restricted",
            },
        )


def test_tank_transitions_and_update_guard(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source = seed_source(store, registry, facility_id)
    tank = seed_tank(store, registry, facility_id, row_int(source, "id"))
    tank_id = row_int(tank, "id")
    with pytest.raises(TransitionError):
        transition_record(store, registry, "water-tank", tank_id, "in_service")
    cleaned = transition_record(store, registry, "water-tank", tank_id, "cleaning")
    assert cleaned["status"] == "cleaning"
    with pytest.raises(TransitionError):
        update_record(store, registry, "water-tank", tank_id, {"status": "retired"})
    back = transition_record(store, registry, "water-tank", tank_id, "in_service")
    assert back["status"] == "in_service"
    listed = list_records(store, registry, "water-tank", filters={"status": "in_service"})
    assert [row["code"] for row in listed] == ["TNK-1"]
    with pytest.raises(ConflictError):
        create_record(
            store,
            registry,
            "water-tank",
            {
                "code": "TNK-1",
                "facility_id": facility_id,
                "label": "Duplicate",
                "cleaned_on": "2026-01-05",
            },
        )
