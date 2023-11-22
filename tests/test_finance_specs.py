import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.cli_finance import FINANCE_COMMAND_PERMISSIONS, add_finance_commands
from sortmark.domain_finance import FINANCE_SPECS, register_finance
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_finance import FINANCE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    if "cost-centre" not in built.names():
        register_finance(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "finance.db")
    known = {version for version, _ in all_migrations()}
    extra = [migration for migration in FINANCE_MIGRATIONS if migration[0] not in known]
    opened.migrate((*all_migrations(), *extra))
    yield opened
    opened.close()


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_centre(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "OPS1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "cost-centre",
        {
            "code": code,
            "facility_id": facility_id,
            "name": "Sorting operations",
            "kind": "operations",
            "manager_name": "Priya Shah",
            "allocation_weight_bp": 6000,
        },
    )


def seed_budget(
    store: Store, registry: SpecRegistry, centre_id: int, code: str = "BUD27"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "budget",
        {
            "code": code,
            "cost_centre_id": centre_id,
            "title": "Operations 2027",
            "fiscal_year": 2027,
            "period_start": "2027-01-01",
            "period_end": "2027-12-31",
            "total_cents": 1_200_000,
        },
    )


def seed_line(
    store: Store, registry: SpecRegistry, budget_id: int, code: str = "LINE1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "budget-line",
        {
            "code": code,
            "budget_id": budget_id,
            "category": "energy",
            "description": "Electricity",
            "planned_cents": 700_000,
        },
    )


def test_finance_specs_register_without_duplicates(registry: SpecRegistry) -> None:
    names = [spec.name for spec in FINANCE_SPECS]
    assert names == [
        "cost-centre",
        "budget",
        "budget-line",
        "accrual",
        "capex-project",
        "capex-spend",
        "fixed-asset",
        "depreciation-entry",
        "forecast-revision",
    ]
    for name in names:
        assert registry.names().count(name) == 1
        assert registry.get(name).status_field == "status"
    with pytest.raises(ValueError, match="duplicate entity spec cost-centre"):
        register_finance(registry)


def test_finance_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in FINANCE_MIGRATIONS] == [36, 37, 38]
    applied = store.applied_migrations()
    for version in (36, 37, 38):
        assert applied.count(version) == 1
    assert store.migrate(FINANCE_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "cost_centres",
        "budgets",
        "budget_lines",
        "accruals",
        "capex_projects",
        "capex_spends",
        "fixed_assets",
        "depreciation_entries",
        "forecast_revisions",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_cost_centre_defaults_and_lifecycle(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    centre = seed_centre(store, registry, facility_id)
    assert centre["status"] == "active"
    assert centre["allocation_weight_bp"] == 6000
    centre_id = row_int(centre, "id")
    assert get_by_code(store, registry, "cost-centre", "ops1")["id"] == centre_id
    inactive = transition_record(store, registry, "cost-centre", centre_id, "inactive")
    assert inactive["status"] == "inactive"
    active = transition_record(store, registry, "cost-centre", centre_id, "active")
    assert active["status"] == "active"
    closed = transition_record(store, registry, "cost-centre", centre_id, "closed")
    assert closed["status"] == "closed"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "cost-centre", centre_id, "active")
    with pytest.raises(TransitionError):
        update_record(store, registry, "cost-centre", centre_id, {"status": "active"})


def test_cost_centre_validation(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    base = {"code": "OPS9", "facility_id": facility_id, "name": "Maintenance"}
    with pytest.raises(ValidationError):
        create_record(store, registry, "cost-centre", {**base, "kind": "sales"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "cost-centre", {**base, "allocation_weight_bp": 10001})
    with pytest.raises(ValidationError):
        create_record(store, registry, "cost-centre", {**base, "facility_id": 9999})
    centre = create_record(store, registry, "cost-centre", base)
    assert centre["kind"] == "operations"
    assert centre["manager_name"] == ""
    assert centre["allocation_weight_bp"] == 0
    with pytest.raises(ConflictError):
        create_record(store, registry, "cost-centre", base)


def test_budget_and_line_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    centre = seed_centre(store, registry, facility_id)
    budget = seed_budget(store, registry, row_int(centre, "id"))
    assert budget["status"] == "draft"
    assert budget["total_cents"] == 1_200_000
    budget_id = row_int(budget, "id")
    line = seed_line(store, registry, budget_id)
    assert line["status"] == "draft"
    assert line["actual_cents"] == 0
    assert line["forecast_cents"] == 0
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
        },
    )
    listed = list_records(store, registry, "budget-line", filters={"budget_id": budget_id})
    assert [row["code"] for row in listed] == ["LINE1", "LINE2"]
    with pytest.raises(TransitionError):
        transition_record(store, registry, "budget", budget_id, "active")
    approved = transition_record(store, registry, "budget", budget_id, "approved")
    assert approved["status"] == "approved"
    active = transition_record(store, registry, "budget", budget_id, "active")
    assert active["status"] == "active"
    closed = transition_record(store, registry, "budget", budget_id, "closed")
    assert closed["status"] == "closed"
    line_id = row_int(line, "id")
    with pytest.raises(TransitionError):
        transition_record(store, registry, "budget-line", line_id, "frozen")
    transition_record(store, registry, "budget-line", line_id, "active")
    frozen = transition_record(store, registry, "budget-line", line_id, "frozen")
    assert frozen["status"] == "frozen"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "budget-line",
            {"code": "LINE9", "budget_id": 9999, "description": "Ghost"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "budget",
            {
                "code": "BUD99",
                "cost_centre_id": row_int(centre, "id"),
                "title": "Bad year",
                "fiscal_year": 1999,
                "period_start": "2027-01-01",
                "period_end": "2027-12-31",
            },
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
            "starts_on": "2027-02-01",
        },
    )


def test_accrual_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    centre = seed_centre(store, registry, facility_id)
    accrual = create_record(
        store,
        registry,
        "accrual",
        {
            "code": "ACC1",
            "cost_centre_id": row_int(centre, "id"),
            "description": "December electricity",
            "amount_cents": 84_250,
            "accrued_on": "2026-12-31",
            "reversal_on": "2027-01-31",
        },
    )
    assert accrual["status"] == "posted"
    assert accrual["kind"] == "expense"
    assert accrual["budget_line_id"] is None
    assert accrual["reversal_of_id"] is None
    assert accrual["reversed_on"] == ""
    accrual_id = row_int(accrual, "id")
    reversed_row = transition_record(store, registry, "accrual", accrual_id, "reversed")
    assert reversed_row["status"] == "reversed"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "accrual", accrual_id, "void")
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "accrual",
            {
                "code": "ACC9",
                "cost_centre_id": row_int(centre, "id"),
                "kind": "deferred",
                "description": "Bad kind",
                "accrued_on": "2027-01-01",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "accrual",
            {
                "code": "ACC8",
                "cost_centre_id": row_int(centre, "id"),
                "description": "Negative",
                "amount_cents": -1,
                "accrued_on": "2027-01-01",
            },
        )


def test_capex_project_and_spend_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    centre = seed_centre(store, registry, facility_id)
    project = seed_project(store, registry, row_int(centre, "id"))
    assert project["status"] == "proposed"
    assert project["approved_cents"] == 0
    assert project["spent_cents"] == 0
    assert project["contingency_bp"] == 1000
    assert project["approval_level"] == ""
    assert project["ends_on"] == ""
    project_id = row_int(project, "id")
    with pytest.raises(TransitionError):
        transition_record(store, registry, "capex-project", project_id, "approved")
    transition_record(store, registry, "capex-project", project_id, "under_review")
    transition_record(store, registry, "capex-project", project_id, "approved")
    transition_record(store, registry, "capex-project", project_id, "in_progress")
    spend = create_record(
        store,
        registry,
        "capex-spend",
        {
            "code": "SPD1",
            "project_id": project_id,
            "description": "Deposit",
            "amount_cents": 900_000,
            "spent_on": "2027-02-15",
            "supplier_name": "SortTech Ltd",
        },
    )
    assert spend["status"] == "recorded"
    spend_id = row_int(spend, "id")
    approved = transition_record(store, registry, "capex-spend", spend_id, "approved")
    assert approved["status"] == "approved"
    void = transition_record(store, registry, "capex-spend", spend_id, "void")
    assert void["status"] == "void"
    completed = transition_record(store, registry, "capex-project", project_id, "completed")
    assert completed["status"] == "completed"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "capex-spend",
            {
                "code": "SPD9",
                "project_id": 9999,
                "description": "Ghost",
                "spent_on": "2027-02-15",
            },
        )


def test_fixed_asset_and_depreciation_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    centre = seed_centre(store, registry, facility_id)
    asset = create_record(
        store,
        registry,
        "fixed-asset",
        {
            "code": "AST1",
            "cost_centre_id": row_int(centre, "id"),
            "name": "Balers line 2",
            "category": "plant",
            "acquired_on": "2027-03-01",
            "cost_cents": 3_600_001,
            "residual_cents": 1,
            "useful_life_months": 36,
        },
    )
    assert asset["status"] == "in_service"
    assert asset["capex_project_id"] is None
    assert asset["accumulated_cents"] == 0
    assert asset["months_depreciated"] == 0
    assert asset["disposal_proceeds_cents"] == 0
    assert asset["disposed_on"] == ""
    asset_id = row_int(asset, "id")
    entry = create_record(
        store,
        registry,
        "depreciation-entry",
        {
            "code": "DEP1",
            "asset_id": asset_id,
            "period_start": "2027-03-01",
            "period_end": "2027-03-31",
            "amount_cents": 100_000,
            "accumulated_after_cents": 100_000,
            "book_value_after_cents": 3_500_001,
        },
    )
    assert entry["status"] == "posted"
    assert entry["months"] == 1
    entry_id = row_int(entry, "id")
    void = transition_record(store, registry, "depreciation-entry", entry_id, "void")
    assert void["status"] == "void"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "depreciation-entry", entry_id, "posted")
    fully = transition_record(store, registry, "fixed-asset", asset_id, "fully_depreciated")
    assert fully["status"] == "fully_depreciated"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "fixed-asset", asset_id, "in_service")
    disposed = transition_record(store, registry, "fixed-asset", asset_id, "disposed")
    assert disposed["status"] == "disposed"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "fixed-asset",
            {
                "code": "AST9",
                "cost_centre_id": row_int(centre, "id"),
                "name": "No life",
                "acquired_on": "2027-03-01",
                "useful_life_months": 0,
            },
        )


def test_forecast_revision_spec(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    centre = seed_centre(store, registry, facility_id)
    budget = seed_budget(store, registry, row_int(centre, "id"))
    line = seed_line(store, registry, row_int(budget, "id"))
    revision = create_record(
        store,
        registry,
        "forecast-revision",
        {
            "code": "FCR1",
            "budget_id": row_int(budget, "id"),
            "budget_line_id": row_int(line, "id"),
            "revised_on": "2027-06-30",
            "reason": "Tariff rise",
            "previous_forecast_cents": 700_000,
            "new_forecast_cents": 770_000,
            "delta_cents": 70_000,
        },
    )
    assert revision["status"] == "draft"
    assert revision["delta_cents"] == 70_000
    revision_id = row_int(revision, "id")
    applied = transition_record(store, registry, "forecast-revision", revision_id, "applied")
    assert applied["status"] == "applied"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "forecast-revision", revision_id, "rejected")
    whole = create_record(
        store,
        registry,
        "forecast-revision",
        {
            "code": "FCR2",
            "budget_id": row_int(budget, "id"),
            "revised_on": "2027-07-31",
            "reason": "Whole budget restated",
            "previous_forecast_cents": 1_200_000,
            "new_forecast_cents": 1_150_000,
            "delta_cents": -50_000,
        },
    )
    assert whole["budget_line_id"] is None
    assert whole["delta_cents"] == -50_000
    rejected = transition_record(
        store, registry, "forecast-revision", row_int(whole, "id"), "rejected"
    )
    assert rejected["status"] == "rejected"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "forecast-revision",
            {
                "code": "FCR9",
                "budget_id": 9999,
                "revised_on": "2027-07-31",
                "reason": "Ghost",
            },
        )


def test_finance_cli_commands_and_permissions(store: Store, registry: SpecRegistry) -> None:
    assert len(FINANCE_COMMAND_PERMISSIONS) == 20
    writes = [name for name, perm in FINANCE_COMMAND_PERMISSIONS.items() if perm == "finance.write"]
    reads = [name for name, perm in FINANCE_COMMAND_PERMISSIONS.items() if perm == "report.view"]
    assert len(writes) == 16
    assert sorted(reads) == [
        "allocate-costs",
        "budget-blockers",
        "finance-report",
        "forecast-rollup",
    ]
    parser = argparse.ArgumentParser(prog="sortmark")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_finance_commands(subparsers)
    facility_id = seed_facility(store, registry)
    centre = seed_centre(store, registry, facility_id)
    budget = seed_budget(store, registry, row_int(centre, "id"))
    args = parser.parse_args(["budget-blockers", "--budget-id", str(budget["id"])])
    args.actor = "tester"
    assert args.handler(store, registry, args) == {"blockers": ["budget BUD27 has no lines"]}
    args = parser.parse_args(["allocate-costs", "--total-cents", "100001"])
    args.actor = "tester"
    result = args.handler(store, registry, args)
    assert result["allocations"][0]["share_cents"] == 100_001
    args = parser.parse_args(["finance-report", "--on", "2027-06-30"])
    args.actor = "tester"
    report = args.handler(store, registry, args)
    assert report["budgets"][0]["budget_code"] == "BUD27"
    assert report["budgets"][0]["variance_bp"] is None
    with pytest.raises(SystemExit):
        parser.parse_args(["approve-capex", "--project-id", "1"])
