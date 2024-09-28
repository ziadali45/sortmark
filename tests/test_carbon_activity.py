"""Carbon activity recording and inventory closing, exact values."""

import pytest

from carbon_seed import seed_facility, seed_factor, seed_inventory
from sortmark.carbon import close_ghg_inventory, inventory_scope_totals, record_carbon_activity
from sortmark.errors import ConflictError
from sortmark.records import get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def seed_three_scopes(store: Store, registry: SpecRegistry) -> tuple[int, int, dict[str, int]]:
    """Facility, open inventory and one active factor per scope."""
    facility_id = seed_facility(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id)
    factors = {
        "diesel": seed_factor(store, registry),
        "electricity": seed_factor(
            store,
            registry,
            code="GRID",
            scope="scope2",
            category="electricity",
            unit="kwh",
            factor_milli=207,
        ),
        "haulage": seed_factor(
            store,
            registry,
            code="HAUL",
            scope="scope3",
            category="haulage",
            unit="tonne_km",
            factor_milli=110,
        ),
    }
    return facility_id, inventory_id, factors


def test_record_activity_snapshots_factor_and_scope(store: Store, registry: SpecRegistry) -> None:
    facility_id, inventory_id, factors = seed_three_scopes(store, registry)
    result = record_carbon_activity(
        store,
        registry,
        code="ACT1",
        facility_id=facility_id,
        factor_id=factors["diesel"],
        activity_on="2026-02-10",
        quantity_milliunits=12_500_000,
        inventory_id=inventory_id,
    )
    assert result["kg_co2e"] == 33500
    assert result["scope"] == "scope1"
    activity = result["activity"]
    assert isinstance(activity, dict)
    assert activity["category"] == "diesel"
    assert activity["factor_milli_kg_per_unit"] == 2680
    assert activity["quantity_milliunits"] == 12_500_000
    assert activity["status"] == "recorded"
    # Superseding the factor never restates the recorded line.
    transition_record(store, registry, "emission-factor", factors["diesel"], "superseded")
    stored = get_record(store, registry, "carbon-activity", row_int(activity, "id"))
    assert stored["kg_co2e"] == 33500
    assert stored["factor_milli_kg_per_unit"] == 2680


def test_record_activity_refuses_unusable_factor(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    draft_id = seed_factor(store, registry, code="DRAFT1", activate=False)
    with pytest.raises(ConflictError):
        record_carbon_activity(
            store,
            registry,
            code="ACT1",
            facility_id=facility_id,
            factor_id=draft_id,
            activity_on="2026-02-10",
            quantity_milliunits=1000,
        )
    expired_id = seed_factor(
        store, registry, code="OLD1", valid_from="2025-01-01", valid_to="2025-12-31"
    )
    with pytest.raises(ConflictError):
        record_carbon_activity(
            store,
            registry,
            code="ACT2",
            facility_id=facility_id,
            factor_id=expired_id,
            activity_on="2026-02-10",
            quantity_milliunits=1000,
        )
    other_id = seed_facility(store, registry, code="MRF2")
    foreign_id = seed_factor(store, registry, code="FOREIGN", facility_id=other_id)
    with pytest.raises(ConflictError):
        record_carbon_activity(
            store,
            registry,
            code="ACT3",
            facility_id=facility_id,
            factor_id=foreign_id,
            activity_on="2026-02-10",
            quantity_milliunits=1000,
        )
    assert list_records(store, registry, "carbon-activity") == []


def test_record_activity_refuses_closed_or_foreign_inventory(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id, inventory_id, factors = seed_three_scopes(store, registry)
    transition_record(store, registry, "ghg-inventory", inventory_id, "closed")
    with pytest.raises(ConflictError):
        record_carbon_activity(
            store,
            registry,
            code="ACT1",
            facility_id=facility_id,
            factor_id=factors["diesel"],
            activity_on="2026-02-10",
            quantity_milliunits=1000,
            inventory_id=inventory_id,
        )
    other_id = seed_facility(store, registry, code="MRF2")
    foreign_inventory = seed_inventory(store, registry, other_id, code="INV2")
    with pytest.raises(ConflictError):
        record_carbon_activity(
            store,
            registry,
            code="ACT2",
            facility_id=facility_id,
            factor_id=factors["diesel"],
            activity_on="2026-02-10",
            quantity_milliunits=1000,
            inventory_id=foreign_inventory,
        )
    assert list_records(store, registry, "carbon-activity") == []


def record_three_activities(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    inventory_id: int,
    factors: dict[str, int],
) -> None:
    """Diesel 33,500 kg, electricity 20,700 kg, haulage 4,400 kg."""
    record_carbon_activity(
        store,
        registry,
        code="ACT1",
        facility_id=facility_id,
        factor_id=factors["diesel"],
        activity_on="2026-02-10",
        quantity_milliunits=12_500_000,
        inventory_id=inventory_id,
    )
    record_carbon_activity(
        store,
        registry,
        code="ACT2",
        facility_id=facility_id,
        factor_id=factors["electricity"],
        activity_on="2026-02-11",
        quantity_milliunits=100_000_000,
        inventory_id=inventory_id,
    )
    record_carbon_activity(
        store,
        registry,
        code="ACT3",
        facility_id=facility_id,
        factor_id=factors["haulage"],
        activity_on="2026-02-12",
        quantity_milliunits=40_000_000,
        inventory_id=inventory_id,
    )


def test_close_inventory_aggregates_scope_totals(store: Store, registry: SpecRegistry) -> None:
    facility_id, inventory_id, factors = seed_three_scopes(store, registry)
    record_three_activities(store, registry, facility_id, inventory_id, factors)
    assert inventory_scope_totals(store, inventory_id) == {
        "scope1": 33500,
        "scope2": 20700,
        "scope3": 4400,
    }
    result = close_ghg_inventory(store, registry, inventory_id)
    assert result["scope1_kg"] == 33500
    assert result["scope2_kg"] == 20700
    assert result["scope3_kg"] == 4400
    assert result["total_kg"] == 58600
    assert result["scope1_share_bp"] == 5716
    assert result["scope2_share_bp"] == 3532
    assert result["scope3_share_bp"] == 750
    assert result["annualised_kg"] == 58600
    inventory = get_record(store, registry, "ghg-inventory", inventory_id)
    assert inventory["status"] == "closed"
    assert inventory["total_kg"] == 58600
    assert inventory["scope2_kg"] == 20700


def test_close_inventory_excludes_void_activities(store: Store, registry: SpecRegistry) -> None:
    facility_id, inventory_id, factors = seed_three_scopes(store, registry)
    record_three_activities(store, registry, facility_id, inventory_id, factors)
    extra = record_carbon_activity(
        store,
        registry,
        code="ACT9",
        facility_id=facility_id,
        factor_id=factors["diesel"],
        activity_on="2026-02-13",
        quantity_milliunits=12_500_000,
        inventory_id=inventory_id,
    )
    activity = extra["activity"]
    assert isinstance(activity, dict)
    transition_record(store, registry, "carbon-activity", row_int(activity, "id"), "verified")
    transition_record(store, registry, "carbon-activity", row_int(activity, "id"), "void")
    result = close_ghg_inventory(store, registry, inventory_id)
    assert result["scope1_kg"] == 33500
    assert result["total_kg"] == 58600


def test_close_inventory_refuses_draft_and_closed(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id, open_it=False)
    with pytest.raises(ConflictError):
        close_ghg_inventory(store, registry, inventory_id)
    transition_record(store, registry, "ghg-inventory", inventory_id, "open")
    result = close_ghg_inventory(store, registry, inventory_id)
    assert result["total_kg"] == 0
    assert result["scope1_share_bp"] == 0
    with pytest.raises(ConflictError):
        close_ghg_inventory(store, registry, inventory_id)
    inventory = get_record(store, registry, "ghg-inventory", inventory_id)
    assert inventory["status"] == "closed"
    assert inventory["total_kg"] == 0


def test_activity_without_inventory_still_records(store: Store, registry: SpecRegistry) -> None:
    facility_id, inventory_id, factors = seed_three_scopes(store, registry)
    result = record_carbon_activity(
        store,
        registry,
        code="ACTX",
        facility_id=facility_id,
        factor_id=factors["electricity"],
        activity_on="2026-05-01",
        quantity_milliunits=50_000_000,
    )
    assert result["kg_co2e"] == 10350
    activity = result["activity"]
    assert isinstance(activity, dict)
    assert activity["inventory_id"] is None
    assert inventory_scope_totals(store, inventory_id) == {
        "scope1": 0,
        "scope2": 0,
        "scope3": 0,
    }
