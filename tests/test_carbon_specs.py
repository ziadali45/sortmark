"""Carbon entity specs, migrations and record-engine behaviour."""

import pytest

from carbon_seed import seed_credit, seed_facility, seed_factor, seed_inventory, seed_project
from sortmark.domain_carbon import CARBON_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import (
    create_record,
    get_by_code,
    get_record,
    list_records,
    row_int,
    transition_record,
    update_record,
)
from sortmark.schema_carbon import CARBON_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def test_carbon_specs_registered_with_migrations(store: Store, registry: SpecRegistry) -> None:
    assert [spec.name for spec in CARBON_SPECS] == [
        "emission-factor",
        "ghg-inventory",
        "carbon-activity",
        "offset-credit",
        "offset-retirement",
        "reduction-project",
        "verification-statement",
        "carbon-target",
    ]
    for spec in CARBON_SPECS:
        assert registry.get(spec.name) is spec
        assert spec.table in store.table_names()
    assert [version for version, _ in CARBON_MIGRATIONS] == [75, 76, 77]
    applied = store.applied_migrations()
    assert applied[74:77] == [75, 76, 77]
    assert applied[77:86] == [78, 79, 80, 81, 82, 83, 84, 85, 86]
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_factor_and_inventory_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    factor_id = seed_factor(store, registry, activate=False)
    factor = get_record(store, registry, "emission-factor", factor_id)
    assert factor["code"] == "DIESEL"
    assert factor["facility_id"] is None
    assert factor["scope"] == "scope1"
    assert factor["factor_milli_kg_per_unit"] == 2680
    assert factor["valid_to"] == ""
    assert factor["status"] == "draft"
    inventory_id = seed_inventory(store, registry, facility_id, open_it=False)
    inventory = get_by_code(store, registry, "ghg-inventory", "INV2026")
    assert row_int(inventory, "id") == inventory_id
    assert inventory["period_days"] == 365
    assert inventory["base_year"] == 2025
    assert inventory["scope1_kg"] == 0
    assert inventory["total_kg"] == 0
    assert inventory["status"] == "draft"


def test_activity_credit_and_retirement_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    factor_id = seed_factor(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id)
    activity = create_record(
        store,
        registry,
        "carbon-activity",
        {
            "code": "ACT1",
            "facility_id": facility_id,
            "factor_id": factor_id,
            "inventory_id": inventory_id,
            "activity_on": "2026-02-10",
            "scope": "scope1",
            "category": "diesel",
            "quantity_milliunits": 12_500_000,
            "factor_milli_kg_per_unit": 2680,
            "kg_co2e": 33500,
        },
    )
    assert activity["status"] == "recorded"
    assert activity["kg_co2e"] == 33500
    credit_id = seed_credit(store, registry, facility_id)
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["quantity_kg"] == 100000
    assert credit["retired_kg"] == 0
    assert credit["total_cost_cents"] == 250000
    assert credit["status"] == "held"
    retirement = create_record(
        store,
        registry,
        "offset-retirement",
        {
            "code": "RET1",
            "credit_id": credit_id,
            "inventory_id": inventory_id,
            "retired_on": "2026-03-01",
            "quantity_kg": 40000,
            "beneficiary": "North Plant",
            "reason": "2026 inventory",
        },
    )
    assert retirement["status"] == "recorded"
    assert retirement["quantity_kg"] == 40000


def test_project_statement_and_target_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id)
    project_id = seed_project(store, registry, facility_id, activate=False)
    project = get_record(store, registry, "reduction-project", project_id)
    assert project["kind"] == "energy_efficiency"
    assert project["expected_annual_saving_kg"] == 50000
    assert project["realised_saving_kg"] == 0
    assert project["lifetime_years"] == 10
    assert project["status"] == "proposed"
    statement = create_record(
        store,
        registry,
        "verification-statement",
        {
            "code": "VER1",
            "inventory_id": inventory_id,
            "verifier": "Assurance Ltd",
            "issued_on": "2027-02-01",
        },
    )
    assert statement["opinion"] == "unqualified"
    assert statement["materiality_bp"] == 500
    assert statement["status"] == "draft"
    target = create_record(
        store,
        registry,
        "carbon-target",
        {
            "code": "TGT2030",
            "facility_id": facility_id,
            "label": "42 percent cut",
            "base_year": 2025,
            "base_kg": 1_000_000,
            "target_year": 2030,
            "reduction_bp": 4200,
            "target_kg": 580000,
            "current_kg": 1_000_000,
        },
    )
    assert target["status"] == "active"
    assert target["target_kg"] == 580000
    listed = list_records(store, registry, "carbon-target", filters={"status": "active"})
    assert [row["code"] for row in listed] == ["TGT2030"]


def test_status_moves_only_via_transition(store: Store, registry: SpecRegistry) -> None:
    factor_id = seed_factor(store, registry, activate=False)
    with pytest.raises(TransitionError):
        update_record(store, registry, "emission-factor", factor_id, {"status": "active"})
    active = transition_record(store, registry, "emission-factor", factor_id, "active")
    assert active["status"] == "active"
    superseded = transition_record(store, registry, "emission-factor", factor_id, "superseded")
    assert superseded["status"] == "superseded"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "emission-factor", factor_id, "active")
    retired = transition_record(store, registry, "emission-factor", factor_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "emission-factor", factor_id, "active")


def test_create_cannot_skip_initial_status(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "ghg-inventory",
            {
                "code": "INVX",
                "facility_id": facility_id,
                "label": "Skipped",
                "period_start": "2026-01-01",
                "status": "closed",
            },
        )
    assert list_records(store, registry, "ghg-inventory") == []


def test_inventory_and_credit_transition_paths(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id, open_it=False)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "ghg-inventory", inventory_id, "closed")
    transition_record(store, registry, "ghg-inventory", inventory_id, "open")
    closed = transition_record(store, registry, "ghg-inventory", inventory_id, "closed")
    assert closed["status"] == "closed"
    reopened = transition_record(store, registry, "ghg-inventory", inventory_id, "open")
    assert reopened["status"] == "open"
    credit_id = seed_credit(store, registry, facility_id)
    partial = transition_record(store, registry, "offset-credit", credit_id, "partially_retired")
    assert partial["status"] == "partially_retired"
    held = transition_record(store, registry, "offset-credit", credit_id, "held")
    assert held["status"] == "held"
    cancelled = transition_record(store, registry, "offset-credit", credit_id, "cancelled")
    assert cancelled["status"] == "cancelled"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "offset-credit", credit_id, "held")


def test_field_validation_is_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        seed_factor(store, registry, code="BAD1", scope="scope4")
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "carbon-target",
            {
                "code": "TGTBAD",
                "facility_id": facility_id,
                "label": "Too much",
                "base_kg": 1000,
                "reduction_bp": 10001,
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "offset-credit",
            {
                "code": "OFFBAD",
                "facility_id": facility_id,
                "label": "Negative",
                "registry": "Registry A",
                "quantity_kg": -5,
                "purchased_on": "2026-02-01",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "carbon-activity",
            {
                "code": "ACTBAD",
                "facility_id": facility_id,
                "factor_id": 9999,
                "activity_on": "2026-02-10",
                "category": "diesel",
            },
        )


def test_duplicate_code_conflicts(store: Store, registry: SpecRegistry) -> None:
    seed_factor(store, registry)
    with pytest.raises(ConflictError):
        seed_factor(store, registry)
    factors = list_records(store, registry, "emission-factor")
    assert [row["code"] for row in factors] == ["DIESEL"]
