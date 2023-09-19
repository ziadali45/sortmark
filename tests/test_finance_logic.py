import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.cli_finance import FINANCE_COMMAND_PERMISSIONS, add_finance_commands
from sortmark.domain_finance import register_finance
from sortmark.errors import ConflictError, ValidationError
from sortmark.finance import (
    activate_budget,
    allocate_to_cost_centres,
    allocation_shares,
    apply_forecast_revision,
    approval_covers,
    approve_budget,
    book_value_cents,
    budget_blockers,
    budget_variance,
    capex_ceiling_cents,
    depreciation_for_months,
    forecast_rollup,
    net_accrual_cents,
    post_accrual,
    record_actual,
    required_approval_level,
    reverse_accrual,
    straight_line_schedule,
)
from sortmark.finance_reports import (
    accrual_summary,
    approve_capex,
    asset_register,
    budget_variance_report,
    capitalise_capex,
    capex_pipeline,
    capex_project_report,
    complete_capex,
    cost_centre_totals,
    depreciation_totals,
    dispose_asset,
    finance_summary,
    overdue_reversals,
    record_capex_spend,
    reject_capex,
    run_depreciation,
    start_capex,
    submit_capex,
    void_capex_spend,
)
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.schema_finance import FINANCE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    if "cost-centre" not in built.names():
        register_finance(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "finance-logic.db")
    known = {version for version, _ in all_migrations()}
    extra = [migration for migration in FINANCE_MIGRATIONS if migration[0] not in known]
    opened.migrate((*all_migrations(), *extra))
    yield opened
    opened.close()


def seed_centre(
    store: Store, registry: SpecRegistry, code: str = "OPS1", weight_bp: int = 6000
) -> dict[str, object]:
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": f"F-{code}", "name": "North Plant", "city": "Leeds"},
    )
    return create_record(
        store,
        registry,
        "cost-centre",
        {
            "code": code,
            "facility_id": row_int(facility, "id"),
            "name": f"Centre {code}",
            "allocation_weight_bp": weight_bp,
        },
    )


def seed_active_budget(
    store: Store, registry: SpecRegistry, centre_id: int
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    budget = create_record(
        store,
        registry,
        "budget",
        {
            "code": "BUD27",
            "cost_centre_id": centre_id,
            "title": "Operations 2027",
            "fiscal_year": 2027,
            "period_start": "2027-01-01",
            "period_end": "2027-12-31",
            "total_cents": 1_200_000,
        },
    )
    energy = create_record(
        store,
        registry,
        "budget-line",
        {
            "code": "LINE1",
            "budget_id": row_int(budget, "id"),
            "category": "energy",
            "description": "Electricity",
            "planned_cents": 700_000,
        },
    )
    labour = create_record(
        store,
        registry,
        "budget-line",
        {
            "code": "LINE2",
            "budget_id": row_int(budget, "id"),
            "category": "labour",
            "description": "Sorters",
            "planned_cents": 500_000,
            "forecast_cents": 480_000,
        },
    )
    approve_budget(store, registry, row_int(budget, "id"))
    activate_budget(store, registry, row_int(budget, "id"))
    return (
        get_record(store, registry, "budget", row_int(budget, "id")),
        get_record(store, registry, "budget-line", row_int(energy, "id")),
        get_record(store, registry, "budget-line", row_int(labour, "id")),
    )


def test_budget_variance_exact_cents_and_bp() -> None:
    over = budget_variance(700_000, 770_000)
    assert over.variance_cents == 70_000
    assert over.variance_bp == 1000
    assert over.spent_bp == 11_000
    under = budget_variance(800, 700)
    assert under.variance_cents == -100
    assert under.variance_bp == -1250
    assert under.spent_bp == 8750
    third = budget_variance(300, 301)
    assert third.variance_cents == 1
    assert third.variance_bp == 33
    assert third.spent_bp == 10_033
    half = budget_variance(320, 310)
    assert half.variance_cents == -10
    assert half.variance_bp == -313
    assert half.spent_bp == 9687
    exact = budget_variance(500_000, 500_000)
    assert exact.variance_cents == 0
    assert exact.variance_bp == 0
    assert exact.spent_bp == 10_000
    with pytest.raises(ValidationError):
        budget_variance(0, 100)
    with pytest.raises(ValidationError):
        budget_variance(100, -1)


def test_allocation_shares_sum_exactly() -> None:
    assert allocation_shares(100_001, (6000, 4000)) == (60_001, 40_000)
    assert allocation_shares(100, (3333, 3333, 3334)) == (33, 33, 34)
    assert allocation_shares(10, (1, 1, 1)) == (4, 3, 3)
    assert allocation_shares(999, (10_000, 0)) == (999, 0)
    assert allocation_shares(0, (6000, 4000)) == (0, 0)
    assert allocation_shares(7, (2500, 2500, 2500, 2500)) == (2, 2, 2, 1)
    shares = allocation_shares(123_457, (1234, 2345, 3456, 2965))
    assert sum(shares) == 123_457
    with pytest.raises(ValidationError):
        allocation_shares(100, ())
    with pytest.raises(ValidationError):
        allocation_shares(100, (0, 0))
    with pytest.raises(ValidationError):
        allocation_shares(-1, (5000, 5000))
    with pytest.raises(ValidationError):
        allocation_shares(100, (10_001,))


def test_straight_line_depreciation_exact_remainder() -> None:
    schedule = straight_line_schedule(100_003, 3, 7)
    assert schedule == (14_285, 14_285, 14_285, 14_285, 14_285, 14_285, 14_290)
    assert sum(schedule) == 100_000
    even = straight_line_schedule(3_600_001, 1, 36)
    assert even == (100_000,) * 36
    assert straight_line_schedule(5000, 0, 1) == (5000,)
    assert straight_line_schedule(5000, 5000, 4) == (0, 0, 0, 0)
    assert depreciation_for_months(100_003, 3, 7, months_elapsed=0, months=3) == 42_855
    assert depreciation_for_months(100_003, 3, 7, months_elapsed=6, months=3) == 14_290
    assert depreciation_for_months(100_003, 3, 7, months_elapsed=7, months=1) == 0
    assert book_value_cents(100_003, 42_855) == 57_148
    with pytest.raises(ValidationError):
        straight_line_schedule(100, 101, 12)
    with pytest.raises(ValidationError):
        straight_line_schedule(100, 0, 0)
    with pytest.raises(ValidationError):
        book_value_cents(100, 101)


def test_capex_approval_gates_by_threshold() -> None:
    assert required_approval_level(0) == "manager"
    assert required_approval_level(500_000) == "manager"
    assert required_approval_level(500_001) == "director"
    assert required_approval_level(5_000_000) == "director"
    assert required_approval_level(5_000_001) == "board"
    assert approval_covers("manager", 500_000) is True
    assert approval_covers("manager", 500_001) is False
    assert approval_covers("director", 5_000_000) is True
    assert approval_covers("board", 99_000_000) is True
    assert capex_ceiling_cents(4_500_000, 1000) == 4_950_000
    assert capex_ceiling_cents(999, 333) == 1032
    assert capex_ceiling_cents(5, 1000) == 6
    assert capex_ceiling_cents(100_000, 0) == 100_000
    with pytest.raises(ValidationError):
        approval_covers("chief", 100)
    with pytest.raises(ValidationError):
        capex_ceiling_cents(100, 10_001)


def test_budget_approval_blockers_and_activation(
    store: Store, registry: SpecRegistry
) -> None:
    centre = seed_centre(store, registry)
    centre_id = row_int(centre, "id")
    budget = create_record(
        store,
        registry,
        "budget",
        {
            "code": "BUD27",
            "cost_centre_id": centre_id,
            "title": "Operations 2027",
            "period_start": "2027-01-01",
            "period_end": "2027-12-31",
            "total_cents": 1_200_000,
        },
    )
    budget_id = row_int(budget, "id")
    assert budget_blockers(store, registry, budget_id) == ("budget BUD27 has no lines",)
    create_record(
        store,
        registry,
        "budget-line",
        {
            "code": "LINE1",
            "budget_id": budget_id,
            "category": "energy",
            "description": "Electricity",
            "planned_cents": 700_000,
        },
    )
    blockers = budget_blockers(store, registry, budget_id)
    assert blockers == ("budget BUD27 lines plan 700000 cents, total is 1200000 cents",)
    with pytest.raises(ConflictError, match="lines plan 700000"):
        approve_budget(store, registry, budget_id)
    assert get_record(store, registry, "budget", budget_id)["status"] == "draft"
    create_record(
        store,
        registry,
        "budget-line",
        {
            "code": "LINE2",
            "budget_id": budget_id,
            "category": "labour",
            "description": "Sorters",
            "planned_cents": 500_000,
            "forecast_cents": 480_000,
        },
    )
    assert budget_blockers(store, registry, budget_id) == ()
    approved = approve_budget(store, registry, budget_id, actor="finance-lead")
    assert approved["status"] == "approved"
    lines = list_records(store, registry, "budget-line", filters={"budget_id": budget_id})
    assert [line["status"] for line in lines] == ["active", "active"]
    assert [line["forecast_cents"] for line in lines] == [700_000, 480_000]
    active = activate_budget(store, registry, budget_id)
    assert active["status"] == "active"


def test_record_actual_and_forecast_revision(store: Store, registry: SpecRegistry) -> None:
    centre = seed_centre(store, registry)
    budget, energy, labour = seed_active_budget(store, registry, row_int(centre, "id"))
    energy_id = row_int(energy, "id")
    updated = record_actual(store, registry, energy_id, amount_cents=770_000)
    assert updated["actual_cents"] == 770_000
    updated = record_actual(store, registry, energy_id, amount_cents=30_000)
    assert updated["actual_cents"] == 800_000
    with pytest.raises(ValidationError):
        record_actual(store, registry, energy_id, amount_cents=0)
    transition_record(store, registry, "budget-line", row_int(labour, "id"), "frozen")
    with pytest.raises(ConflictError, match="not active"):
        record_actual(store, registry, row_int(labour, "id"), amount_cents=100)
    with pytest.raises(ValidationError, match="below actual"):
        apply_forecast_revision(
            store,
            registry,
            code="FCR0",
            line_id=energy_id,
            revised_on="2027-06-30",
            reason="Too low",
            new_forecast_cents=799_999,
        )
    revision = apply_forecast_revision(
        store,
        registry,
        code="FCR1",
        line_id=energy_id,
        revised_on="2027-06-30",
        reason="Tariff rise",
        new_forecast_cents=880_000,
    )
    assert revision["status"] == "applied"
    assert revision["previous_forecast_cents"] == 700_000
    assert revision["new_forecast_cents"] == 880_000
    assert revision["delta_cents"] == 180_000
    assert revision["budget_id"] == budget["id"]
    line = get_record(store, registry, "budget-line", energy_id)
    assert line["forecast_cents"] == 880_000
    with pytest.raises(ConflictError):
        apply_forecast_revision(
            store,
            registry,
            code="FCR1",
            line_id=energy_id,
            revised_on="2027-07-31",
            reason="Duplicate code rolls back",
            new_forecast_cents=900_000,
        )
    line = get_record(store, registry, "budget-line", energy_id)
    assert line["forecast_cents"] == 880_000
    rollup = forecast_rollup(store, registry, row_int(budget, "id"))
    assert rollup["planned_cents"] == 1_200_000
    assert rollup["actual_cents"] == 800_000
    assert rollup["forecast_cents"] == 1_360_000
    assert rollup["remaining_cents"] == 560_000
    assert rollup["forecast_variance_cents"] == 160_000
    assert rollup["forecast_variance_bp"] == 1333
    assert rollup["lines"] == 2


def test_allocate_to_cost_centres_exact(store: Store, registry: SpecRegistry) -> None:
    seed_centre(store, registry, "OPS1", 6000)
    seed_centre(store, registry, "MNT1", 4000)
    closed = seed_centre(store, registry, "OLD1", 10_000)
    transition_record(store, registry, "cost-centre", row_int(closed, "id"), "closed")
    allocations = allocate_to_cost_centres(store, registry, total_cents=100_001)
    assert [row["cost_centre_code"] for row in allocations] == ["MNT1", "OPS1"]
    by_code = {str(row["cost_centre_code"]): row["share_cents"] for row in allocations}
    assert by_code == {"MNT1": 40_000, "OPS1": 60_001}
    assert sum(row_int(row, "share_cents") for row in allocations) == 100_001


def test_accrual_posting_and_exact_reversal(store: Store, registry: SpecRegistry) -> None:
    centre = seed_centre(store, registry)
    centre_id = row_int(centre, "id")
    _budget, energy, _labour = seed_active_budget(store, registry, centre_id)
    other = seed_centre(store, registry, "MNT1", 4000)
    with pytest.raises(ConflictError, match="another cost centre"):
        post_accrual(
            store,
            registry,
            code="ACC0",
            cost_centre_id=row_int(other, "id"),
            description="Wrong centre",
            amount_cents=100,
            accrued_on="2026-12-31",
            budget_line_id=row_int(energy, "id"),
        )
    accrual = post_accrual(
        store,
        registry,
        code="ACC1",
        cost_centre_id=centre_id,
        description="December electricity",
        amount_cents=84_250,
        accrued_on="2026-12-31",
        budget_line_id=row_int(energy, "id"),
        reversal_on="2027-01-31",
    )
    assert accrual["status"] == "posted"
    rows = list_records(store, registry, "accrual")
    assert net_accrual_cents(rows) == 84_250
    assert accrual_summary(store) == [
        {"kind": "expense", "entries": 1, "net_cents": 84_250}
    ]
    overdue = overdue_reversals(store, on_date="2027-02-15")
    assert len(overdue) == 1
    assert overdue[0]["code"] == "ACC1"
    assert overdue[0]["days_overdue"] == 15
    with pytest.raises(ConflictError):
        reverse_accrual(
            store,
            registry,
            row_int(accrual, "id"),
            reversal_code="ACC1",
            reversed_on="2027-01-31",
        )
    still = get_record(store, registry, "accrual", row_int(accrual, "id"))
    assert still["status"] == "posted"
    assert still["reversed_on"] == ""
    result = reverse_accrual(
        store,
        registry,
        row_int(accrual, "id"),
        reversal_code="ACC1R",
        reversed_on="2027-01-31",
    )
    original = result["accrual"]
    reversal = result["reversal"]
    assert isinstance(original, dict) and isinstance(reversal, dict)
    assert original["status"] == "reversed"
    assert original["reversed_on"] == "2027-01-31"
    assert reversal["status"] == "posted"
    assert reversal["amount_cents"] == 84_250
    assert reversal["reversal_of_id"] == accrual["id"]
    assert reversal["budget_line_id"] == energy["id"]
    rows = list_records(store, registry, "accrual")
    assert net_accrual_cents(rows) == 0
    assert accrual_summary(store) == [{"kind": "expense", "entries": 2, "net_cents": 0}]
    assert overdue_reversals(store, on_date="2027-02-15") == []
    with pytest.raises(ConflictError, match="itself a reversal"):
        reverse_accrual(
            store,
            registry,
            row_int(reversal, "id"),
            reversal_code="ACC1RR",
            reversed_on="2027-02-01",
        )
    with pytest.raises(ConflictError, match="not posted"):
        reverse_accrual(
            store,
            registry,
            row_int(accrual, "id"),
            reversal_code="ACC1R2",
            reversed_on="2027-02-01",
        )


def seed_project(
    store: Store, registry: SpecRegistry, centre_id: int, code: str = "CAP1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "capex-project",
        {
            "code": code,
            "cost_centre_id": centre_id,
            "title": "Optical sorter",
            "category": "equipment",
            "requested_cents": 4_500_000,
            "contingency_bp": 1000,
            "starts_on": "2027-02-01",
        },
    )


def test_capex_gates_spend_and_completion(store: Store, registry: SpecRegistry) -> None:
    centre = seed_centre(store, registry)
    centre_id = row_int(centre, "id")
    project = seed_project(store, registry, centre_id)
    project_id = row_int(project, "id")
    with pytest.raises(ConflictError, match="not under_review"):
        approve_capex(
            store, registry, project_id, approved_cents=4_500_000, approval_level="director"
        )
    submitted = submit_capex(store, registry, project_id)
    assert submitted["status"] == "under_review"
    with pytest.raises(ConflictError, match="exceeds ceiling 4950000"):
        approve_capex(
            store, registry, project_id, approved_cents=4_950_001, approval_level="board"
        )
    with pytest.raises(ConflictError, match="needs director"):
        approve_capex(
            store, registry, project_id, approved_cents=4_950_000, approval_level="manager"
        )
    still = get_record(store, registry, "capex-project", project_id)
    assert still["status"] == "under_review"
    assert still["approved_cents"] == 0
    approved = approve_capex(
        store, registry, project_id, approved_cents=4_950_000, approval_level="director"
    )
    assert approved["status"] == "approved"
    assert approved["approved_cents"] == 4_950_000
    assert approved["approval_level"] == "director"
    with pytest.raises(ConflictError, match="not in_progress"):
        record_capex_spend(
            store,
            registry,
            code="SPD0",
            project_id=project_id,
            description="Too early",
            amount_cents=100,
            spent_on="2027-02-10",
        )
    started = start_capex(store, registry, project_id)
    assert started["status"] == "in_progress"
    spend = record_capex_spend(
        store,
        registry,
        code="SPD1",
        project_id=project_id,
        description="Deposit",
        amount_cents=900_000,
        spent_on="2027-02-15",
        supplier_name="SortTech Ltd",
    )
    assert spend["status"] == "recorded"
    project = get_record(store, registry, "capex-project", project_id)
    assert project["spent_cents"] == 900_000
    with pytest.raises(ConflictError, match="past approved 4950000"):
        record_capex_spend(
            store,
            registry,
            code="SPD2",
            project_id=project_id,
            description="Too much",
            amount_cents=4_050_001,
            spent_on="2027-03-01",
        )
    project = get_record(store, registry, "capex-project", project_id)
    assert project["spent_cents"] == 900_000
    assert list_records(store, registry, "capex-spend") == [spend]
    voided = void_capex_spend(store, registry, row_int(spend, "id"))
    assert voided["status"] == "void"
    project = get_record(store, registry, "capex-project", project_id)
    assert project["spent_cents"] == 0
    with pytest.raises(ConflictError, match="spent nothing"):
        complete_capex(store, registry, project_id, ends_on="2027-04-30")
    record_capex_spend(
        store,
        registry,
        code="SPD3",
        project_id=project_id,
        description="Full payment",
        amount_cents=4_950_000,
        spent_on="2027-04-15",
    )
    completed = complete_capex(store, registry, project_id, ends_on="2027-04-30")
    assert completed["status"] == "completed"
    assert completed["ends_on"] == "2027-04-30"
    assert completed["spent_cents"] == 4_950_000


def test_capex_reject_and_zero_request(store: Store, registry: SpecRegistry) -> None:
    centre = seed_centre(store, registry)
    centre_id = row_int(centre, "id")
    empty = create_record(
        store,
        registry,
        "capex-project",
        {
            "code": "CAP0",
            "cost_centre_id": centre_id,
            "title": "Unfunded",
            "starts_on": "2027-02-01",
        },
    )
    with pytest.raises(ValidationError, match="requests no funding"):
        submit_capex(store, registry, row_int(empty, "id"))
    project = seed_project(store, registry, centre_id, "CAP2")
    submit_capex(store, registry, row_int(project, "id"))
    rejected = reject_capex(store, registry, row_int(project, "id"))
    assert rejected["status"] == "rejected"
    pipeline = capex_pipeline(store)
    by_status = {str(row["status"]): row for row in pipeline}
    assert by_status["proposed"]["projects"] == 1
    assert by_status["rejected"]["projects"] == 1
    assert by_status["rejected"]["requested_cents"] == 4_500_000
