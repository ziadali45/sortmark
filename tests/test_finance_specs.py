from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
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
