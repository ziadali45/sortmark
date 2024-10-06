"""Reduction projects, verification statements and carbon targets."""

import pytest

from carbon_seed import seed_facility, seed_factor, seed_inventory, seed_project
from sortmark.carbon import (
    close_carbon_target,
    close_ghg_inventory,
    issue_verification,
    record_carbon_activity,
    record_project_saving,
    set_carbon_target,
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


def test_issue_unqualified_verification_verifies_inventory(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_closed_inventory(store, registry, facility_id)
    statement_id = seed_statement(store, registry, inventory_id)
    result = issue_verification(
        store, registry, statement_id, verified_kg=33000, opinion="unqualified"
    )
    assert result["reported_kg"] == 33500
    assert result["verified_kg"] == 33000
    assert result["discrepancy_kg"] == 500
    assert result["discrepancy_bp"] == 149
    assert result["materiality_threshold_kg"] == 1675
    assert result["suggested_opinion"] == "unqualified"
    assert result["inventory_status"] == "verified"
    statement = get_record(store, registry, "verification-statement", statement_id)
    assert statement["status"] == "issued"
    assert statement["discrepancy_kg"] == 500
    inventory = get_record(store, registry, "ghg-inventory", inventory_id)
    assert inventory["status"] == "verified"
    with pytest.raises(ConflictError):
        issue_verification(store, registry, statement_id, verified_kg=33000, opinion="unqualified")


def test_issue_qualified_verification_still_verifies(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_closed_inventory(store, registry, facility_id)
    statement_id = seed_statement(store, registry, inventory_id)
    result = issue_verification(
        store, registry, statement_id, verified_kg=31000, opinion="qualified"
    )
    assert result["discrepancy_kg"] == 2500
    assert result["discrepancy_bp"] == 746
    assert result["suggested_opinion"] == "qualified"
    assert result["inventory_status"] == "verified"


def test_issue_adverse_verification_leaves_inventory_closed(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_closed_inventory(store, registry, facility_id)
    statement_id = seed_statement(store, registry, inventory_id)
    result = issue_verification(store, registry, statement_id, verified_kg=29000, opinion="adverse")
    assert result["discrepancy_kg"] == 4500
    assert result["discrepancy_bp"] == 1343
    assert result["suggested_opinion"] == "adverse"
    assert result["inventory_status"] == "closed"
    inventory = get_record(store, registry, "ghg-inventory", inventory_id)
    assert inventory["status"] == "closed"
    statement = get_record(store, registry, "verification-statement", statement_id)
    assert statement["status"] == "issued"
    assert statement["opinion"] == "adverse"


def test_issue_verification_refuses_open_inventory_and_bad_opinion(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id)
    statement_id = seed_statement(store, registry, inventory_id)
    with pytest.raises(ConflictError):
        issue_verification(store, registry, statement_id, verified_kg=33000, opinion="unqualified")
    with pytest.raises(ValidationError):
        issue_verification(store, registry, statement_id, verified_kg=33000, opinion="glowing")
    statement = get_record(store, registry, "verification-statement", statement_id)
    assert statement["status"] == "draft"
    assert statement["verified_kg"] == 0
    assert statement["discrepancy_kg"] == 0


def test_set_and_close_carbon_target_met(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    result = set_carbon_target(
        store,
        registry,
        code="TGT2030",
        facility_id=facility_id,
        label="42 percent cut",
        base_year=2025,
        base_kg=1_000_000,
        target_year=2030,
        reduction_bp=4200,
    )
    assert result["target_kg"] == 580000
    assert result["required_reduction_kg"] == 420000
    target = result["target"]
    assert isinstance(target, dict)
    assert target["current_kg"] == 1_000_000
    assert target["status"] == "active"
    closed = close_carbon_target(store, registry, row_int(target, "id"), current_kg=580000)
    assert closed["outcome"] == "met"
    assert closed["reduction_achieved_bp"] == 4200
    assert closed["progress_bp"] == 10000
    assert closed["standing"] == "met"
    stored = get_record(store, registry, "carbon-target", row_int(target, "id"))
    assert stored["status"] == "met"
    assert stored["current_kg"] == 580000
    with pytest.raises(ConflictError):
        close_carbon_target(store, registry, row_int(target, "id"), current_kg=500000)


def test_close_carbon_target_missed(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    result = set_carbon_target(
        store,
        registry,
        code="TGT2030",
        facility_id=facility_id,
        label="42 percent cut",
        base_year=2025,
        base_kg=1_000_000,
        target_year=2030,
        reduction_bp=4200,
    )
    target = result["target"]
    assert isinstance(target, dict)
    closed = close_carbon_target(store, registry, row_int(target, "id"), current_kg=790000)
    assert closed["outcome"] == "missed"
    assert closed["reduction_achieved_bp"] == 2100
    assert closed["progress_bp"] == 5000
    assert closed["standing"] == "on_track"
    stored = get_record(store, registry, "carbon-target", row_int(target, "id"))
    assert stored["status"] == "missed"


def test_set_carbon_target_refuses_bad_years(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        set_carbon_target(
            store,
            registry,
            code="TGT1",
            facility_id=facility_id,
            label="Backwards",
            base_year=2030,
            base_kg=1_000_000,
            target_year=2025,
            reduction_bp=4200,
        )
    with pytest.raises(ValidationError):
        set_carbon_target(
            store,
            registry,
            code="TGT2",
            facility_id=facility_id,
            label="Empty base",
            base_year=2025,
            base_kg=0,
            target_year=2030,
            reduction_bp=4200,
        )
    with pytest.raises(ValidationError):
        set_carbon_target(
            store,
            registry,
            code="TGT3",
            facility_id=facility_id,
            label="Too much",
            base_year=2025,
            base_kg=1_000_000,
            target_year=2030,
            reduction_bp=10001,
        )
