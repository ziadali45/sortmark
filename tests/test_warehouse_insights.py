"""Warehouse insights: valuation, ageing, drift, outlook, alerts."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_warehouse_specs import (
    seed_base,
    seed_bay,
    seed_stockpile,
    warehouse_registry,
    warehouse_store,
)

from sortmark.errors import ValidationError
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.warehouse_insights import bay_valuations, stockpile_ageing, yard_valuation


@pytest.fixture()
def registry() -> SpecRegistry:
    return warehouse_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = warehouse_store(tmp_path / "warehouse-insights.db")
    yield opened
    opened.close()


def price_material(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> None:
    """Price the seeded PET at 12000 cents per tonne."""
    update_record(store, registry, "material", ids["material_id"], {"price_cents_per_tonne": 12000})


def test_bay_valuations_and_yard_total(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    price_material(store, registry, ids)
    seed_bay(store, registry, ids)
    create_record(
        store,
        registry,
        "storage-bay",
        {
            "code": "BAY-OPEN",
            "facility_id": ids["facility_id"],
            "label": "Unassigned bay",
            "capacity_kg": 50000,
            "current_kg": 7000,
        },
    )
    valuations = bay_valuations(store, registry)
    assert [item.code for item in valuations] == ["BAY-1", "BAY-OPEN"]
    assert valuations[0].material_id == ids["material_id"]
    assert valuations[0].price_cents_per_tonne == 12000
    assert valuations[0].value_cents == 480000
    assert valuations[1].material_id is None
    assert valuations[1].value_cents == 0
    assert yard_valuation(store, registry) == {
        "valued_kg": 40000,
        "unvalued_kg": 7000,
        "value_cents": 480000,
    }


def test_stockpile_ageing_oldest_first(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    pile = seed_stockpile(store, registry, ids, row_int(bay, "id"))
    ageing = stockpile_ageing(store, registry, as_of="2027-01-20")
    assert len(ageing) == 1
    assert ageing[0].code == "PILE-1"
    assert ageing[0].age_days == 18
    assert ageing[0].estimated_kg == 40000
    assert ageing[0].status == "building"
    transition_record(store, registry, "stockpile", row_int(pile, "id"), "closed")
    assert stockpile_ageing(store, registry, as_of="2027-01-20") == []
    with pytest.raises(ValidationError):
        stockpile_ageing(store, registry, as_of="20-01-2027")
