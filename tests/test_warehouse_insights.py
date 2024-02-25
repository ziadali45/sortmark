"""Warehouse insights: valuation, ageing, drift, outlook, alerts."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_warehouse_logic import seed_hold, seed_slot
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
from sortmark.warehouse import book_loading_slot, move_stock, survey_stockpile
from sortmark.warehouse_insights import (
    bay_outlook,
    bay_valuations,
    quarantine_by_reason,
    slot_utilisation,
    stockpile_ageing,
    survey_drift,
    warehouse_alerts,
    yard_valuation,
)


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


def test_survey_drift_accumulates_variance(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    pile = seed_stockpile(store, registry, ids, row_int(bay, "id"))
    survey_stockpile(
        store,
        registry,
        row_int(pile, "id"),
        code="SURV-1",
        surveyed_on="2027-01-09",
        surveyor="Yard lead",
        volume_m3_x10=760,
        density_kg_per_m3=500,
    )
    survey_stockpile(
        store,
        registry,
        row_int(pile, "id"),
        code="SURV-2",
        surveyed_on="2027-01-16",
        surveyor="Yard lead",
        volume_m3_x10=720,
        density_kg_per_m3=500,
    )
    drift = survey_drift(store, registry)
    assert len(drift) == 1
    assert drift[0].stockpile_id == row_int(pile, "id")
    assert drift[0].surveys == 2
    assert drift[0].latest_on == "2027-01-16"
    assert drift[0].latest_estimated_kg == 36000
    assert drift[0].total_variance_kg == -4000
    assert drift[0].drift_bp == -1112


def test_quarantine_by_reason_groups_held(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    seed_hold(store, registry, ids, bay)
    create_record(
        store,
        registry,
        "quarantine-hold",
        {
            "code": "HOLD-2",
            "facility_id": ids["facility_id"],
            "bay_id": row_int(bay, "id"),
            "reason": "moisture",
            "held_on": "2027-01-10",
            "quantity_kg": 1500,
            "held_by": "QA lead",
        },
    )
    create_record(
        store,
        registry,
        "quarantine-hold",
        {
            "code": "HOLD-3",
            "facility_id": ids["facility_id"],
            "reason": "damage",
            "held_on": "2027-01-14",
            "quantity_kg": 9000,
            "held_by": "QA lead",
        },
    )
    totals = quarantine_by_reason(store, registry)
    assert [(item.reason, item.holds, item.quantity_kg) for item in totals] == [
        ("damage", 1, 9000),
        ("moisture", 2, 4000),
    ]
    assert totals[1].oldest_held_on == "2027-01-10"


def test_slot_utilisation_by_day(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    slot = seed_slot(store, registry, ids, bay)
    book_loading_slot(store, registry, row_int(slot, "id"), quantity_kg=12000)
    later = seed_slot(store, registry, ids, bay, code="SLOT-2", start_minute=660)
    book_loading_slot(store, registry, row_int(later, "id"), quantity_kg=6000)
    cancelled = seed_slot(store, registry, ids, bay, code="SLOT-3", start_minute=780)
    transition_record(store, registry, "loading-slot", row_int(cancelled, "id"), "cancelled")
    uses = slot_utilisation(store, registry)
    assert len(uses) == 1
    assert uses[0].slot_on == "2027-01-15"
    assert uses[0].slots == 2
    assert uses[0].capacity_kg == 48000
    assert uses[0].booked_kg == 18000
    assert uses[0].free_kg == 30000
    assert uses[0].booked_bp == 3750


def test_bay_outlook_days_to_full(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    quiet = seed_bay(store, registry, ids, code="BAY-2")
    move_stock(
        store,
        registry,
        code="MOVE-IN",
        material_id=ids["material_id"],
        moved_on="2027-01-12",
        quantity_kg=10000,
        moved_by="Forklift 2",
        to_bay_id=row_int(bay, "id"),
    )
    move_stock(
        store,
        registry,
        code="MOVE-OUT",
        material_id=ids["material_id"],
        moved_on="2027-01-13",
        quantity_kg=5000,
        moved_by="Forklift 2",
        from_bay_id=row_int(bay, "id"),
    )
    outlooks = bay_outlook(store, registry, since="2027-01-10", until="2027-01-19")
    assert [item.code for item in outlooks] == ["BAY-1", "BAY-2"]
    assert outlooks[0].free_kg == 55000
    assert outlooks[0].net_in_kg == 5000
    assert outlooks[0].movement_days == 10
    assert outlooks[0].days_to_full == 110
    assert outlooks[1].bay_id == row_int(quiet, "id")
    assert outlooks[1].net_in_kg == 0
    assert outlooks[1].days_to_full is None
    with pytest.raises(ValidationError):
        bay_outlook(store, registry, since="2027-01-19", until="2027-01-10")


def test_warehouse_alerts_full_near_full_and_stale(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    seed_hold(store, registry, ids, bay)
    create_record(
        store,
        registry,
        "storage-bay",
        {
            "code": "BAY-FULL",
            "facility_id": ids["facility_id"],
            "label": "Full bay",
            "capacity_kg": 10000,
            "current_kg": 10000,
        },
    )
    create_record(
        store,
        registry,
        "storage-bay",
        {
            "code": "BAY-NEAR",
            "facility_id": ids["facility_id"],
            "label": "Nearly full bay",
            "capacity_kg": 10000,
            "current_kg": 9500,
        },
    )
    alerts = warehouse_alerts(store, registry, as_of="2027-01-27")
    assert [(item.kind, item.code) for item in alerts] == [
        ("bay_full", "BAY-FULL"),
        ("bay_near_full", "BAY-NEAR"),
        ("hold_stale", "HOLD-1"),
    ]
    assert alerts[1].detail == "bay at 9500 bp of capacity"
    assert alerts[2].detail == "held 15 days for moisture"
    assert alerts[2].quantity_kg == 2500
    fresh = warehouse_alerts(store, registry, as_of="2027-01-26")
    assert [item.kind for item in fresh] == ["bay_full", "bay_near_full"]
