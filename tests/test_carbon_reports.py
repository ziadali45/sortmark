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
    carbon_report,
    emissions_by_category,
    emissions_by_facility,
    factor_catalogue,
    inventory_standings,
    offset_portfolio,
    project_pipeline,
    retirements_by_year,
    scope_totals,
    target_standings,
    verification_summary,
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


def test_inventory_and_offset_reports(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_report_scenario(store, registry)
    inventories = inventory_standings(store, registry)
    assert len(inventories) == 1
    inventory = inventories[0]
    assert inventory["code"] == "INV2026"
    assert inventory["facility_id"] == facility_id
    assert inventory["status"] == "verified"
    assert inventory["activities"] == 3
    assert inventory["live_kg"] == 58600
    assert inventory["stored_scope1_kg"] == 33500
    assert inventory["stored_scope2_kg"] == 20700
    assert inventory["stored_scope3_kg"] == 4400
    assert inventory["stored_total_kg"] == 58600
    assert inventory["annualised_live_kg"] == 58600
    portfolio = offset_portfolio(store, registry)
    assert portfolio["by_status"] == [
        {
            "status": "partially_retired",
            "credits": 1,
            "quantity_kg": 100000,
            "retired_kg": 40000,
            "balance_kg": 60000,
            "total_cost_cents": 250000,
        }
    ]
    assert portfolio["quantity_kg"] == 100000
    assert portfolio["balance_kg"] == 60000
    assert portfolio["retirement_share_bp"] == 4000
    assert portfolio["total_cost_cents"] == 250000
    assert portfolio["live_retirements"] == 1
    assert portfolio["live_retired_kg"] == 40000
    assert portfolio["gross_kg"] == 58600
    assert portfolio["net_kg"] == 18600
    assert portfolio["offset_coverage_bp"] == 6825
    assert retirements_by_year(store, registry) == [{"year": "2026", "retirements": 1, "kg": 40000}]


def test_project_target_verification_and_factor_reports(
    store: Store, registry: SpecRegistry
) -> None:
    seed_report_scenario(store, registry)
    pipeline = project_pipeline(store, registry)
    assert pipeline["by_status"] == [
        {
            "status": "active",
            "projects": 1,
            "expected_annual_saving_kg": 50000,
            "realised_saving_kg": 20000,
            "saving_share_bp": 4000,
            "capex_cents": 1200000,
            "annual_saving_cents": 400000,
        }
    ]
    assert pipeline["by_kind"] == [
        {
            "kind": "energy_efficiency",
            "projects": 1,
            "expected_annual_saving_kg": 50000,
            "realised_saving_kg": 20000,
        }
    ]
    targets = target_standings(store, registry)
    assert len(targets) == 1
    assert targets[0]["code"] == "TGT2030"
    assert targets[0]["target_kg"] == 580000
    assert targets[0]["current_kg"] == 1_000_000
    assert targets[0]["headroom_kg"] == -420000
    assert targets[0]["progress_bp"] == 0
    assert targets[0]["standing"] == "behind"
    assert targets[0]["status"] == "active"
    verification = verification_summary(store, registry)
    assert verification == {
        "by_opinion": [
            {
                "opinion": "unqualified",
                "statements": 1,
                "verified_kg": 58000,
                "discrepancy_kg": 600,
            }
        ],
        "issued": 1,
        "discrepancy_kg": 600,
    }
    assert factor_catalogue(store, registry) == [
        {"scope": "scope1", "status": "active", "factors": 1},
        {"scope": "scope2", "status": "active", "factors": 1},
        {"scope": "scope3", "status": "active", "factors": 1},
    ]


def test_combined_carbon_report(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_report_scenario(store, registry)
    report = carbon_report(store, registry, facility_id=facility_id)
    assert report["facility_id"] == facility_id
    assert report["gross_kg"] == 58600
    assert report["net_kg"] == 18600
    scopes = report["scopes"]
    assert isinstance(scopes, list)
    assert [row["kg_co2e"] for row in scopes] == [33500, 20700, 4400]
    empty = carbon_report(store, registry, facility_id=9999)
    assert empty["gross_kg"] == 0
    assert empty["by_category"] == []
