"""Reduction projects, verification statements and carbon targets."""

import pytest

from carbon_seed import seed_facility, seed_factor, seed_inventory, seed_project
from sortmark.carbon import (
    close_ghg_inventory,
    record_carbon_activity,
    record_project_saving,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def test_record_project_saving_accumulates_and_completes(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    project_id = seed_project(store, registry, facility_id)
    first = record_project_saving(store, registry, project_id, saving_kg=20000)
    assert first["realised_saving_kg"] == 20000
    assert first["expected_annual_saving_kg"] == 50000
    assert first["saving_share_bp"] == 4000
    assert first["completed"] is False
    # 1,200,000 cents capex at 400,000 a year pays back in 36.
    assert first["payback_months"] == 36
    assert first["abatement_cost_cents_per_tonne"] == 0
    project = get_record(store, registry, "reduction-project", project_id)
    assert project["status"] == "active"
    second = record_project_saving(store, registry, project_id, saving_kg=35000)
    assert second["realised_saving_kg"] == 55000
    assert second["saving_share_bp"] == 11000
    assert second["completed"] is True
    project = get_record(store, registry, "reduction-project", project_id)
    assert project["status"] == "completed"
    assert project["realised_saving_kg"] == 55000
    with pytest.raises(ConflictError):
        record_project_saving(store, registry, project_id, saving_kg=1000)


def test_record_project_saving_refuses_inactive_project(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    project_id = seed_project(store, registry, facility_id, activate=False)
    with pytest.raises(ConflictError):
        record_project_saving(store, registry, project_id, saving_kg=1000)
    transition_record(store, registry, "reduction-project", project_id, "approved")
    with pytest.raises(ConflictError):
        record_project_saving(store, registry, project_id, saving_kg=1000)
    project = get_record(store, registry, "reduction-project", project_id)
    assert project["realised_saving_kg"] == 0
    assert project["status"] == "approved"
    with pytest.raises(ValidationError):
        record_project_saving(store, registry, project_id, saving_kg=0)


def seed_closed_inventory(store: Store, registry: SpecRegistry, facility_id: int) -> int:
    """An inventory closed on 33,500 kg of diesel activity."""
    inventory_id = seed_inventory(store, registry, facility_id)
    factor_id = seed_factor(store, registry)
    record_carbon_activity(
        store,
        registry,
        code="ACT1",
        facility_id=facility_id,
        factor_id=factor_id,
        activity_on="2026-02-10",
        quantity_milliunits=12_500_000,
        inventory_id=inventory_id,
    )
    result = close_ghg_inventory(store, registry, inventory_id)
    assert result["total_kg"] == 33500
    return inventory_id


def seed_statement(
    store: Store, registry: SpecRegistry, inventory_id: int, code: str = "VER1"
) -> int:
    statement = create_record(
        store,
        registry,
        "verification-statement",
        {
            "code": code,
            "inventory_id": inventory_id,
            "verifier": "Assurance Ltd",
            "issued_on": "2027-02-01",
            "materiality_bp": 500,
        },
    )
    return row_int(statement, "id")
