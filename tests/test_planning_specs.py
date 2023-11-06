from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_planning import PLANNING_SPECS, register_planning
from sortmark.records import create_record, row_int
from sortmark.schema_planning import PLANNING_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    if "production-plan" not in built.names():
        register_planning(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "planning.db")
    opened.migrate(all_migrations())
    if 42 not in opened.applied_migrations():
        opened.migrate(PLANNING_MIGRATIONS)
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Facility, PET material and one sorting line rated 60 t/h."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    line = create_record(
        store,
        registry,
        "line",
        {
            "code": "LINE1",
            "facility_id": row_int(facility, "id"),
            "name": "Main sorting line",
            "capacity_kg_per_hour": 60000,
        },
    )
    return {
        "facility_id": row_int(facility, "id"),
        "material_id": row_int(material, "id"),
        "line_id": row_int(line, "id"),
    }


def seed_plan(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "PLAN1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "production-plan",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "title": "Week 2 PET plan",
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
        },
    )


def seed_plan_line(
    store: Store,
    registry: SpecRegistry,
    ids: dict[str, int],
    plan_id: int,
    code: str = "PL1",
    planned_kg: int = 80000,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "plan-line",
        {
            "code": code,
            "plan_id": plan_id,
            "line_id": ids["line_id"],
            "material_id": ids["material_id"],
            "planned_kg": planned_kg,
            "planned_minutes": 80,
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
        },
    )


def test_planning_specs_register_without_duplicates(registry: SpecRegistry) -> None:
    names = [spec.name for spec in PLANNING_SPECS]
    assert names == [
        "production-plan",
        "plan-line",
        "line-capacity",
        "material-forecast",
        "material-availability",
        "capacity-reservation",
        "downtime-window-plan",
        "plan-variance-review",
    ]
    for name in names:
        assert registry.names().count(name) == 1
    with pytest.raises(ValueError, match="duplicate entity spec production-plan"):
        register_planning(registry)


def test_planning_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in PLANNING_MIGRATIONS] == [42, 43, 44]
    applied = store.applied_migrations()
    assert applied[-3:] == [42, 43, 44]
    assert store.migrate(PLANNING_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "production_plans",
        "plan_lines",
        "line_capacities",
        "material_forecasts",
        "material_availabilities",
        "capacity_reservations",
        "downtime_window_plans",
        "plan_variance_reviews",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
