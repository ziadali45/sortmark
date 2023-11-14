import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.cli_planning import PLANNING_COMMAND_PERMISSIONS, add_planning_commands
from sortmark.domain_planning import PLANNING_SPECS, register_planning
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_planning import PLANNING_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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


def test_plan_defaults_and_lifecycle(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan = seed_plan(store, registry, ids)
    assert plan["status"] == "draft"
    assert plan["horizon"] == "weekly"
    assert plan["freeze_days"] == 2
    assert plan["variance_threshold_bp"] == 1000
    assert plan["planned_kg"] == 0
    assert plan["actual_kg"] == 0
    assert plan["frozen_on"] == ""
    plan_id = row_int(plan, "id")
    with pytest.raises(TransitionError):
        transition_record(store, registry, "production-plan", plan_id, "active")
    frozen = transition_record(store, registry, "production-plan", plan_id, "frozen")
    assert frozen["status"] == "frozen"
    active = transition_record(store, registry, "production-plan", plan_id, "active")
    assert active["status"] == "active"
    assert get_by_code(store, registry, "production-plan", "plan1")["id"] == plan_id
    with pytest.raises(TransitionError):
        update_record(store, registry, "production-plan", plan_id, {"status": "completed"})


def test_plan_validation_rejects_bad_values(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base = {
        "code": "PLAN9",
        "facility_id": ids["facility_id"],
        "title": "Bad plan",
        "starts_on": "2027-01-04",
        "ends_on": "2027-01-10",
    }
    with pytest.raises(ValidationError):
        create_record(store, registry, "production-plan", {**base, "horizon": "yearly"})
    with pytest.raises(ValidationError):
        create_record(
            store, registry, "production-plan", {**base, "variance_threshold_bp": 10001}
        )
    with pytest.raises(ValidationError):
        create_record(store, registry, "production-plan", {**base, "freeze_days": -1})
    with pytest.raises(ValidationError):
        create_record(store, registry, "production-plan", {**base, "facility_id": 9999})
    with pytest.raises(ValidationError):
        create_record(store, registry, "production-plan", {**base, "starts_on": "04-01-2027"})


def test_plan_line_defaults_ordering_and_transitions(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    plan_id = row_int(seed_plan(store, registry, ids), "id")
    second = seed_plan_line(store, registry, ids, plan_id, code="PL2", planned_kg=20000)
    assert second["status"] == "planned"
    assert second["actual_kg"] == 0
    assert second["variance_kg"] == 0
    assert second["variance_bp"] == 0
    assert second["sequence_no"] == 1
    assert second["priority"] == 3
    create_record(
        store,
        registry,
        "plan-line",
        {
            "code": "PL1",
            "plan_id": plan_id,
            "line_id": ids["line_id"],
            "material_id": ids["material_id"],
            "planned_kg": 80000,
            "sequence_no": 2,
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
        },
    )
    listed = list_records(store, registry, "plan-line", filters={"plan_id": plan_id})
    assert [row["code"] for row in listed] == ["PL2", "PL1"]
    line_id = row_int(second, "id")
    with pytest.raises(TransitionError):
        transition_record(store, registry, "plan-line", line_id, "completed")
    scheduled = transition_record(store, registry, "plan-line", line_id, "scheduled")
    assert scheduled["status"] == "scheduled"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "plan-line",
            {
                "code": "PL9",
                "plan_id": 9999,
                "line_id": ids["line_id"],
                "material_id": ids["material_id"],
                "starts_on": "2027-01-04",
                "ends_on": "2027-01-10",
            },
        )


def seed_capacity(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "CAP1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "line-capacity",
        {
            "code": code,
            "line_id": ids["line_id"],
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
            "available_minutes": 2400,
            "downtime_minutes": 240,
            "capacity_kg": 100000,
        },
    )


def test_capacity_forecast_and_availability_specs(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    capacity = seed_capacity(store, registry, ids)
    assert capacity["status"] == "draft"
    assert capacity["effective_capacity_kg"] == 0
    assert capacity["utilisation_bp"] == 0
    capacity_id = row_int(capacity, "id")
    confirmed = transition_record(store, registry, "line-capacity", capacity_id, "confirmed")
    assert confirmed["status"] == "confirmed"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "line-capacity", capacity_id, "draft")
    forecast = create_record(
        store,
        registry,
        "material-forecast",
        {
            "code": "FC1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
            "forecast_kg": 100000,
        },
    )
    assert forecast["status"] == "draft"
    assert forecast["method"] == "rolling_average"
    assert forecast["confidence_bp"] == 7000
    assert forecast["error_bp"] == 0
    assert forecast["bias_bp"] == 0
    availability = create_record(
        store,
        registry,
        "material-availability",
        {
            "code": "AV1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "forecast_id": row_int(forecast, "id"),
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
            "available_kg": 100000,
            "committed_kg": 10000,
        },
    )
    assert availability["status"] == "draft"
    assert availability["shortage_kg"] == 0
    assert availability["coverage_bp"] == 0
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "material-forecast",
            {
                "code": "FC9",
                "facility_id": ids["facility_id"],
                "material_id": ids["material_id"],
                "starts_on": "2027-01-04",
                "ends_on": "2027-01-10",
                "method": "guesswork",
            },
        )


def test_reservation_downtime_and_review_specs(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    plan_id = row_int(seed_plan(store, registry, ids), "id")
    plan_line = seed_plan_line(store, registry, ids, plan_id)
    capacity = seed_capacity(store, registry, ids)
    reservation = create_record(
        store,
        registry,
        "capacity-reservation",
        {
            "code": "RES1",
            "plan_line_id": row_int(plan_line, "id"),
            "line_id": ids["line_id"],
            "capacity_id": row_int(capacity, "id"),
            "reserved_minutes": 80,
            "reserved_kg": 80000,
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
        },
    )
    assert reservation["status"] == "held"
    reservation_id = row_int(reservation, "id")
    with pytest.raises(TransitionError):
        transition_record(store, registry, "capacity-reservation", reservation_id, "held")
    window = create_record(
        store,
        registry,
        "downtime-window-plan",
        {
            "code": "DT1",
            "line_id": ids["line_id"],
            "capacity_id": row_int(capacity, "id"),
            "reason": "Baler service",
            "starts_on": "2027-01-06",
            "ends_on": "2027-01-06",
            "planned_minutes": 240,
        },
    )
    assert window["status"] == "proposed"
    assert window["kind"] == "planned_maintenance"
    assert window["capacity_impact_kg"] == 0
    review = create_record(
        store,
        registry,
        "plan-variance-review",
        {
            "code": "VR1",
            "plan_id": plan_id,
            "plan_line_id": row_int(plan_line, "id"),
            "reviewed_on": "2027-01-11",
            "planned_kg": 80000,
            "actual_kg": 72000,
            "variance_kg": -8000,
            "variance_bp": -1000,
            "cause": "feedstock_shortage",
        },
    )
    assert review["status"] == "open"
    assert review["action"] == ""
    review_id = row_int(review, "id")
    actioned = transition_record(store, registry, "plan-variance-review", review_id, "actioned")
    assert actioned["status"] == "actioned"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "plan-variance-review", review_id, "open")


def run_cli(store: Store, registry: SpecRegistry, argv: list[str]) -> object:
    parser = argparse.ArgumentParser()
    parser.add_argument("--actor", default="cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_planning_commands(subparsers)
    args = parser.parse_args(argv)
    return args.handler(store, registry, args)


def test_cli_permissions_fragment() -> None:
    assert PLANNING_COMMAND_PERMISSIONS["freeze-plan"] == "planning.write"
    assert PLANNING_COMMAND_PERMISSIONS["reserve-capacity"] == "planning.write"
    assert PLANNING_COMMAND_PERMISSIONS["record-plan-actual"] == "planning.write"
    assert PLANNING_COMMAND_PERMISSIONS["planning-report"] == "report.view"
    assert PLANNING_COMMAND_PERMISSIONS["plan-blockers"] == "report.view"
    assert len(PLANNING_COMMAND_PERMISSIONS) == 13


def test_cli_freeze_actual_and_report_flow(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    plan_id = row_int(seed_plan(store, registry, ids), "id")
    plan_line_id = row_int(seed_plan_line(store, registry, ids, plan_id), "id")
    seed_capacity(store, registry, ids)
    create_record(
        store,
        registry,
        "material-availability",
        {
            "code": "AV1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
            "available_kg": 100000,
            "committed_kg": 10000,
        },
    )
    blockers = run_cli(store, registry, ["plan-blockers", "--plan-id", str(plan_id)])
    assert blockers == {"blockers": []}
    frozen = run_cli(
        store,
        registry,
        ["freeze-plan", "--plan-id", str(plan_id), "--frozen-on", "2027-01-02"],
    )
    assert isinstance(frozen, dict)
    assert frozen["status"] == "frozen"
    assert frozen["planned_kg"] == 80000
    actual = run_cli(
        store,
        registry,
        [
            "record-plan-actual",
            "--plan-line-id",
            str(plan_line_id),
            "--actual-kg",
            "72000",
            "--on",
            "2027-01-10",
            "--complete",
        ],
    )
    assert isinstance(actual, dict)
    assert actual["variance_bp"] == -1000
    report = run_cli(store, registry, ["planning-report"])
    assert isinstance(report, dict)
    assert set(report) == {
        "plans",
        "line_utilisation",
        "forecast_accuracy",
        "open_variance_reviews",
        "material_coverage",
    }
    plans = report["plans"]
    assert isinstance(plans, list)
    assert plans[0]["variance_kg"] == -8000
