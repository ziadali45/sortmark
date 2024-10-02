"""Carbon reports aggregate in SQL and state exact figures."""

from carbon_seed import seed_credit, seed_facility, seed_factor, seed_inventory, seed_project
from sortmark.carbon import (
    close_ghg_inventory,
    issue_verification,
    record_carbon_activity,
    record_project_saving,
    retire_offsets,
    set_carbon_target,
)
from sortmark.carbon_reports import (
    emissions_by_category,
    emissions_by_facility,
    scope_totals,
)
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_report_scenario(store: Store, registry: SpecRegistry) -> int:
    """58600 kg gross, 40000 retired, project and target in flight."""
    facility_id = seed_facility(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id)
    diesel = seed_factor(store, registry)
    grid = seed_factor(
        store,
        registry,
        code="GRID",
        scope="scope2",
        category="electricity",
        unit="kwh",
        factor_milli=207,
    )
    haul = seed_factor(
        store,
        registry,
        code="HAUL",
        scope="scope3",
        category="haulage",
        unit="tonne_km",
        factor_milli=110,
    )
    for code, factor_id, quantity in (
        ("ACT1", diesel, 12_500_000),
        ("ACT2", grid, 100_000_000),
        ("ACT3", haul, 40_000_000),
    ):
        record_carbon_activity(
            store,
            registry,
            code=code,
            facility_id=facility_id,
            factor_id=factor_id,
            activity_on="2026-02-10",
            quantity_milliunits=quantity,
            inventory_id=inventory_id,
        )
    close_ghg_inventory(store, registry, inventory_id)
    credit_id = seed_credit(store, registry, facility_id)
    retire_offsets(
        store,
        registry,
        credit_id,
        code="RET1",
        retired_on="2026-03-01",
        quantity_kg=40000,
        beneficiary="North Plant",
        reason="2026 inventory",
        inventory_id=inventory_id,
    )
    project_id = seed_project(store, registry, facility_id)
    record_project_saving(store, registry, project_id, saving_kg=20000)
    set_carbon_target(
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
    statement = create_record(
        store,
        registry,
        "verification-statement",
        {
            "code": "VER1",
            "inventory_id": inventory_id,
            "verifier": "Assurance Ltd",
            "issued_on": "2027-02-01",
            "materiality_bp": 500,
        },
    )
    issue_verification(
        store,
        registry,
        row_int(statement, "id"),
        verified_kg=58000,
        opinion="unqualified",
    )
    return facility_id


def test_scope_category_and_facility_reports(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_report_scenario(store, registry)
    totals = scope_totals(store, registry)
    assert totals["gross_kg"] == 58600
    assert totals["scopes"] == [
        {"scope": "scope1", "activities": 1, "kg_co2e": 33500, "share_bp": 5716},
        {"scope": "scope2", "activities": 1, "kg_co2e": 20700, "share_bp": 3532},
        {"scope": "scope3", "activities": 1, "kg_co2e": 4400, "share_bp": 750},
    ]
    assert scope_totals(store, registry, facility_id=facility_id)["gross_kg"] == 58600
    assert scope_totals(store, registry, facility_id=9999)["gross_kg"] == 0
    categories = emissions_by_category(store, registry)
    assert categories[0] == {
        "category": "diesel",
        "scope": "scope1",
        "activities": 1,
        "quantity_milliunits": 12_500_000,
        "kg_co2e": 33500,
    }
    assert [row["category"] for row in categories] == ["diesel", "electricity", "haulage"]
    facilities = emissions_by_facility(store, registry)
    assert facilities == [
        {
            "facility_id": facility_id,
            "facility_code": "MRF1",
            "activities": 3,
            "scope1_kg": 33500,
            "scope2_kg": 20700,
            "scope3_kg": 4400,
            "gross_kg": 58600,
        }
    ]
