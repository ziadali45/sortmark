from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_planning import register_planning
from sortmark.errors import ConflictError, ValidationError
from sortmark.planning import (
    assert_plan_line_editable,
    breach_threshold_bp,
    coverage_bp,
    dates_overlap,
    effective_capacity_kg,
    forecast_bias_bp,
    forecast_error_bp,
    freeze_horizon,
    freeze_plan,
    headroom_kg,
    is_within_freeze,
    mape_bp,
    mean_bias_bp,
    plan_blockers,
    refresh_line_capacity,
    required_minutes,
    shortage_kg,
    utilisation_bp,
    variance_bp,
    variance_kg,
)
from sortmark.planning_reports import (
    approve_downtime_window,
    complete_plan,
    confirm_availability,
    forecast_accuracy,
    line_utilisation,
    material_coverage,
    open_variance_reviews,
    plan_summary,
    raise_variance_review,
    record_actual,
    reservation_conflicts,
    reserve_capacity,
    score_forecast,
    sweep_reservations,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.schema_planning import PLANNING_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_planning_specs import seed_base, seed_capacity, seed_plan, seed_plan_line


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


def test_variance_exact_values() -> None:
    assert variance_kg(80000, 72000) == -8000
    assert variance_kg(80000, 88000) == 8000
    assert variance_bp(80000, 72000) == -1000
    assert variance_bp(80000, 88000) == 1000
    assert variance_bp(80000, 80000) == 0
    assert variance_bp(30000, 20000) == -3333
    assert variance_bp(16000, 16001) == 1
    assert variance_bp(16000, 15999) == -1
    assert variance_bp(0, 0) == 0
    assert variance_bp(0, 5000) == 10000
    with pytest.raises(ValidationError):
        variance_bp(-1, 0)
    with pytest.raises(ValidationError):
        variance_kg(0, -1)


def test_utilisation_and_effective_capacity_exact() -> None:
    assert effective_capacity_kg(100000, 2400, 240) == 90000
    assert effective_capacity_kg(100000, 2400, 0) == 100000
    assert effective_capacity_kg(100000, 2400, 2400) == 0
    assert effective_capacity_kg(0, 0, 0) == 0
    assert effective_capacity_kg(100001, 3, 1) == 66667
    with pytest.raises(ValidationError, match="exceeds"):
        effective_capacity_kg(100000, 2400, 2401)
    assert utilisation_bp(80000, 90000) == 8888
    assert utilisation_bp(90000, 90000) == 10000
    assert utilisation_bp(99000, 90000) == 11000
    assert utilisation_bp(80000, 0) == 0
    assert headroom_kg(90000, 80000) == 10000
    assert headroom_kg(90000, 99000) == -9000


def test_forecast_error_and_mape_exact() -> None:
    assert forecast_error_bp(100000, 90000) == 1000
    assert forecast_error_bp(100000, 110000) == 1000
    assert forecast_bias_bp(100000, 90000) == -1000
    assert forecast_bias_bp(100000, 110000) == 1000
    assert forecast_error_bp(0, 0) == 0
    assert forecast_error_bp(0, 1000) == 10000
    pairs = [(100000, 90000), (50000, 55000)]
    assert mape_bp(pairs) == 1000
    assert mean_bias_bp(pairs) == 0
    # APEs 1/3 and 2/3 mean exactly 1/2 = 5000 bp.
    assert mape_bp([(30000, 20000), (30000, 10000)]) == 5000
    assert mean_bias_bp([(30000, 20000), (30000, 10000)]) == -5000
    # Single period 1/16000 = 0.625 bp rounds half-up to 1.
    assert mape_bp([(16000, 16001)]) == 1
    with pytest.raises(ValidationError, match="zero forecast"):
        mape_bp([(0, 1000)])
    with pytest.raises(ValidationError):
        mape_bp([])


def test_coverage_freeze_and_overlap_rules() -> None:
    assert coverage_bp(100000, 80000) == 12500
    assert coverage_bp(70000, 80000) == 8750
    assert coverage_bp(100000, 0) == 0
    assert shortage_kg(70000, 80000) == 10000
    assert shortage_kg(100000, 80000) == 0
    assert required_minutes(80000, 60000) == 80
    assert required_minutes(61000, 60000) == 61
    assert required_minutes(0, 60000) == 0
    with pytest.raises(ValidationError):
        required_minutes(80000, 0)
    assert dates_overlap("2027-01-04", "2027-01-10", "2027-01-10", "2027-01-12")
    assert not dates_overlap("2027-01-04", "2027-01-10", "2027-01-11", "2027-01-12")
    with pytest.raises(ValidationError):
        dates_overlap("2027-01-10", "2027-01-04", "2027-01-04", "2027-01-10")
    # Two-day freeze from Monday locks Monday and Tuesday.
    assert freeze_horizon("2027-01-04", 2) == "2027-01-05"
    assert is_within_freeze("2027-01-04", 2, "2027-01-05")
    assert not is_within_freeze("2027-01-04", 2, "2027-01-06")
    assert not is_within_freeze("2027-01-04", 0, "2027-01-04")
    assert breach_threshold_bp(-1000, 1000)
    assert breach_threshold_bp(1000, 1000)
    assert not breach_threshold_bp(999, 1000)
    assert not breach_threshold_bp(0, 0)


def seed_availability(
    store: Store,
    registry: SpecRegistry,
    ids: dict[str, int],
    code: str = "AV1",
    available_kg: int = 100000,
    committed_kg: int = 10000,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "material-availability",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
            "available_kg": available_kg,
            "committed_kg": committed_kg,
        },
    )


def seed_feasible_plan(
    store: Store, registry: SpecRegistry, ids: dict[str, int]
) -> tuple[int, int, int]:
    """Plan PLAN1, line PL1 80 t, capacity 90 t effective, 90 t free."""
    plan_id = row_int(seed_plan(store, registry, ids), "id")
    plan_line_id = row_int(seed_plan_line(store, registry, ids, plan_id), "id")
    capacity_id = row_int(seed_capacity(store, registry, ids), "id")
    seed_availability(store, registry, ids)
    return plan_id, plan_line_id, capacity_id


def test_plan_blockers_cover_each_gate(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id = row_int(seed_plan(store, registry, ids), "id")
    assert plan_blockers(store, registry, plan_id) == ("plan PLAN1 has no live plan lines",)
    seed_plan_line(store, registry, ids, plan_id, planned_kg=95000)
    assert plan_blockers(store, registry, plan_id) == (
        "line LINE1 has no capacity for the plan period",
        "material PET has no availability for the plan period",
    )
    seed_capacity(store, registry, ids)
    seed_availability(store, registry, ids, available_kg=100000, committed_kg=10000)
    # 95 t planned against 90 t effective capacity and 90 t free.
    assert plan_blockers(store, registry, plan_id) == (
        "line LINE1 planned 95000 kg exceeds effective capacity 90000 kg",
        "material PET planned 95000 kg exceeds available 90000 kg",
    )


def test_freeze_plan_schedules_lines_and_totals(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id, plan_line_id, capacity_id = seed_feasible_plan(store, registry, ids)
    assert plan_blockers(store, registry, plan_id) == ()
    refreshed = refresh_line_capacity(store, registry, capacity_id)
    assert refreshed["effective_capacity_kg"] == 90000
    assert refreshed["planned_kg"] == 80000
    assert refreshed["utilisation_bp"] == 8888
    frozen = freeze_plan(store, registry, plan_id, frozen_on="2027-01-02")
    assert frozen["status"] == "frozen"
    assert frozen["frozen_on"] == "2027-01-02"
    assert frozen["planned_kg"] == 80000
    assert frozen["actual_kg"] == 0
    assert get_record(store, registry, "plan-line", plan_line_id)["status"] == "scheduled"
    with pytest.raises(ConflictError, match="not draft"):
        freeze_plan(store, registry, plan_id, frozen_on="2027-01-03")


def test_freeze_refuses_infeasible_plan(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id = row_int(seed_plan(store, registry, ids), "id")
    seed_plan_line(store, registry, ids, plan_id, planned_kg=95000)
    seed_capacity(store, registry, ids)
    seed_availability(store, registry, ids)
    with pytest.raises(ConflictError, match="exceeds effective capacity"):
        freeze_plan(store, registry, plan_id, frozen_on="2027-01-02")
    plan = get_record(store, registry, "production-plan", plan_id)
    assert plan["status"] == "draft"
    assert plan["frozen_on"] == ""
    transition_record(store, registry, "production-plan", plan_id, "cancelled")
    assert plan_blockers(store, registry, plan_id)[0] == "plan PLAN1 is cancelled, not draft"


def test_reserve_capacity_and_conflicts(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id, plan_line_id, capacity_id = seed_feasible_plan(store, registry, ids)
    reservation = reserve_capacity(
        store,
        registry,
        code="RES1",
        plan_line_id=plan_line_id,
        reserved_minutes=80,
        reserved_kg=80000,
        starts_on="2027-01-04",
        ends_on="2027-01-10",
        capacity_id=capacity_id,
    )
    assert reservation["status"] == "held"
    assert reservation["line_id"] == ids["line_id"]
    assert get_record(store, registry, "plan-line", plan_line_id)["status"] == "scheduled"
    # Productive minutes are 2400 - 240 = 2160; 80 + 2081 overflows.
    conflicts = reservation_conflicts(
        store,
        registry,
        line_id=ids["line_id"],
        starts_on="2027-01-05",
        ends_on="2027-01-06",
        reserved_minutes=2081,
        capacity_id=capacity_id,
    )
    assert conflicts == ("line reservations 2161 minutes exceed productive capacity 2160 minutes",)
    with pytest.raises(ConflictError, match="exceed productive"):
        reserve_capacity(
            store,
            registry,
            code="RES2",
            plan_line_id=plan_line_id,
            reserved_minutes=2081,
            reserved_kg=1000,
            starts_on="2027-01-05",
            ends_on="2027-01-06",
            capacity_id=capacity_id,
        )
    assert store.scalar("SELECT COUNT(*) FROM capacity_reservations") == 1
    # Freezing confirms the held reservation.
    freeze_plan(store, registry, plan_id, frozen_on="2027-01-02")
    stored = get_record(store, registry, "capacity-reservation", row_int(reservation, "id"))
    assert stored["status"] == "confirmed"


def test_record_actual_and_variance_review(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id, plan_line_id, _ = seed_feasible_plan(store, registry, ids)
    with pytest.raises(ConflictError, match="not live"):
        record_actual(store, registry, plan_line_id, actual_kg=72000, on_date="2027-01-10")
    freeze_plan(store, registry, plan_id, frozen_on="2027-01-02")
    updated = record_actual(
        store, registry, plan_line_id, actual_kg=72000, on_date="2027-01-10", complete=True
    )
    assert updated["status"] == "completed"
    assert updated["actual_kg"] == 72000
    assert updated["variance_kg"] == -8000
    assert updated["variance_bp"] == -1000
    plan = get_record(store, registry, "production-plan", plan_id)
    assert plan["planned_kg"] == 80000
    assert plan["actual_kg"] == 72000
    review = raise_variance_review(
        store,
        registry,
        plan_line_id,
        code="VR1",
        reviewed_on="2027-01-11",
        cause="feedstock_shortage",
        action="Replan PET intake",
    )
    assert review is not None
    assert review["status"] == "open"
    assert review["variance_bp"] == -1000
    assert review["cause"] == "feedstock_shortage"


def test_variance_review_none_inside_threshold(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id, plan_line_id, _ = seed_feasible_plan(store, registry, ids)
    freeze_plan(store, registry, plan_id, frozen_on="2027-01-02")
    record_actual(store, registry, plan_line_id, actual_kg=76000, on_date="2027-01-10")
    # -4000/80000 = -500 bp, inside the 1000 bp threshold.
    assert (
        raise_variance_review(store, registry, plan_line_id, code="VR1", reviewed_on="2027-01-11")
        is None
    )
    assert store.scalar("SELECT COUNT(*) FROM plan_variance_reviews") == 0
    with pytest.raises(ValidationError):
        record_actual(store, registry, plan_line_id, actual_kg=-1, on_date="2027-01-10")


def test_freeze_window_guard(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id, plan_line_id, _ = seed_feasible_plan(store, registry, ids)
    editable = assert_plan_line_editable(store, registry, plan_line_id, on_date="2027-01-02")
    assert editable["code"] == "PL1"
    freeze_plan(store, registry, plan_id, frozen_on="2027-01-04")
    # Freeze window 4-5 Jan; the line starts 4 Jan, so locked.
    with pytest.raises(ConflictError, match="freeze window"):
        assert_plan_line_editable(store, registry, plan_line_id, on_date="2027-01-05")
    # After the window passes the guard releases.
    released = assert_plan_line_editable(store, registry, plan_line_id, on_date="2027-01-06")
    assert released["code"] == "PL1"


def seed_forecast(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str, forecast_kg: int
) -> int:
    forecast = create_record(
        store,
        registry,
        "material-forecast",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
            "forecast_kg": forecast_kg,
        },
    )
    forecast_id = row_int(forecast, "id")
    transition_record(store, registry, "material-forecast", forecast_id, "published")
    return forecast_id


def test_score_forecast_and_confirm_availability(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    forecast_id = seed_forecast(store, registry, ids, "FC1", 100000)
    scored = score_forecast(store, registry, forecast_id, actual_kg=90000)
    assert scored["status"] == "scored"
    assert scored["error_bp"] == 1000
    assert scored["bias_bp"] == -1000
    with pytest.raises(ConflictError, match="not published"):
        score_forecast(store, registry, forecast_id, actual_kg=90000)
    availability = create_record(
        store,
        registry,
        "material-availability",
        {
            "code": "AV1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "forecast_id": forecast_id,
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
            "available_kg": 70000,
            "committed_kg": 80000,
        },
    )
    confirmed = confirm_availability(store, registry, row_int(availability, "id"))
    assert confirmed["status"] == "confirmed"
    assert confirmed["shortage_kg"] == 10000
    assert confirmed["coverage_bp"] == 8750


def test_approve_downtime_window_exact_impact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    _, _, capacity_id = seed_feasible_plan(store, registry, ids)
    refresh_line_capacity(store, registry, capacity_id)
    window = create_record(
        store,
        registry,
        "downtime-window-plan",
        {
            "code": "DT1",
            "line_id": ids["line_id"],
            "capacity_id": capacity_id,
            "reason": "Baler service",
            "starts_on": "2027-01-06",
            "ends_on": "2027-01-06",
            "planned_minutes": 240,
        },
    )
    approved = approve_downtime_window(store, registry, row_int(window, "id"))
    assert approved["status"] == "approved"
    # Downtime 240 -> 480 of 2400: effective 90000 -> 80000.
    assert approved["capacity_impact_kg"] == 10000
    capacity = get_record(store, registry, "line-capacity", capacity_id)
    assert capacity["downtime_minutes"] == 480
    assert capacity["effective_capacity_kg"] == 80000
    assert capacity["utilisation_bp"] == 10000
    # Approved downtime now clashes with a new reservation.
    conflicts = reservation_conflicts(
        store,
        registry,
        line_id=ids["line_id"],
        starts_on="2027-01-06",
        ends_on="2027-01-06",
        reserved_minutes=60,
    )
    assert conflicts == ("approved downtime window DT1 overlaps the reservation",)


def test_complete_sweep_rollback_and_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    plan_id, plan_line_id, capacity_id = seed_feasible_plan(store, registry, ids)
    reserve_capacity(
        store,
        registry,
        code="RES1",
        plan_line_id=plan_line_id,
        reserved_minutes=80,
        reserved_kg=80000,
        starts_on="2027-01-04",
        ends_on="2027-01-10",
        capacity_id=capacity_id,
    )
    with pytest.raises(ConflictError):
        reserve_capacity(
            store,
            registry,
            code="RES1",
            plan_line_id=plan_line_id,
            reserved_minutes=10,
            reserved_kg=1000,
            starts_on="2027-01-04",
            ends_on="2027-01-10",
        )
    assert store.scalar("SELECT COUNT(*) FROM capacity_reservations") == 1
    freeze_plan(store, registry, plan_id, frozen_on="2027-01-02")
    transition_record(store, registry, "production-plan", plan_id, "active")
    with pytest.raises(ConflictError, match="open plan lines"):
        complete_plan(store, registry, plan_id)
    record_actual(
        store, registry, plan_line_id, actual_kg=72000, on_date="2027-01-10", complete=True
    )
    completed = complete_plan(store, registry, plan_id)
    assert completed["status"] == "completed"
    assert completed["actual_kg"] == 72000
    held = create_record(
        store,
        registry,
        "capacity-reservation",
        {
            "code": "RES9",
            "plan_line_id": plan_line_id,
            "line_id": ids["line_id"],
            "reserved_minutes": 10,
            "starts_on": "2027-01-04",
            "ends_on": "2027-01-10",
        },
    )
    swept = sweep_reservations(store, registry, on_date="2027-01-11")
    expired = swept["expired"]
    assert isinstance(expired, list)
    assert [row["code"] for row in expired] == ["RES9"]
    assert (
        get_record(store, registry, "capacity-reservation", row_int(held, "id"))["status"]
        == "expired"
    )
    refresh_line_capacity(store, registry, capacity_id)
    raise_variance_review(store, registry, plan_line_id, code="VR1", reviewed_on="2027-01-11")
    score_forecast(
        store, registry, seed_forecast(store, registry, ids, "FC1", 100000), actual_kg=90000
    )
    score_forecast(
        store, registry, seed_forecast(store, registry, ids, "FC2", 50000), actual_kg=55000
    )
    availability_id = row_int(get_record(store, registry, "material-availability", 1), "id")
    confirm_availability(store, registry, availability_id)
    assert plan_summary(store)[0]["variance_bp"] == -1000
    assert line_utilisation(store)[0]["utilisation_bp"] == 8888
    assert forecast_accuracy(store)[0]["mape_bp"] == 1000
    assert forecast_accuracy(store)[0]["bias_bp"] == 0
    assert material_coverage(store)[0]["coverage_bp"] == 100000
    assert [row["code"] for row in open_variance_reviews(store)] == ["VR1"]
