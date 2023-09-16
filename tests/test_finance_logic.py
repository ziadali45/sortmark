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
