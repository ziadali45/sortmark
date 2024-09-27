"""Carbon activity recording and inventory closing, exact values."""

import pytest

from carbon_seed import seed_facility, seed_factor, seed_inventory
from sortmark.carbon import record_carbon_activity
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
