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
