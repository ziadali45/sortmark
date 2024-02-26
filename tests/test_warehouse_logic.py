"""Warehouse arithmetic, operations, reports and CLI wiring."""

import argparse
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

from sortmark.cli_warehouse import WAREHOUSE_COMMAND_PERMISSIONS, add_warehouse_commands
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.warehouse import (
    bay_free_kg,
    bay_utilisation_bp,
    book_loading_slot,
    count_variance,
    move_stock,
    pile_kg,
    reconcile_count,
    release_quarantine_hold,
    slot_end_minute,
    slots_overlap,
    survey_stockpile,
)
from sortmark.warehouse_reports import (
    bay_utilisation,
    count_variance_summary,
    movement_totals,
    quarantine_ageing,
    slot_schedule,
    stockpile_inventory,
    warehouse_report,
    yard_totals,
)


@pytest.fixture()
def registry() -> SpecRegistry:
    return warehouse_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = warehouse_store(tmp_path / "warehouse-logic.db")
    yield opened
    opened.close()


def test_pile_kg_rounds_half_up_once() -> None:
    assert pile_kg(800, 500) == 40000
    assert pile_kg(801, 505) == 40451
    assert pile_kg(1, 5) == 1
    assert pile_kg(0, 500) == 0
    with pytest.raises(ValidationError):
        pile_kg(-1, 500)
    with pytest.raises(ValidationError):
        pile_kg(800, 0)


def test_bay_free_and_utilisation() -> None:
    assert bay_free_kg(100000, 40000) == 60000
    assert bay_free_kg(100000, 100000) == 0
    assert bay_utilisation_bp(100000, 40000) == 4000
    assert bay_utilisation_bp(30000, 10000) == 3333
    assert bay_utilisation_bp(100000, 0) == 0
    with pytest.raises(ValidationError):
        bay_free_kg(0, 0)
    with pytest.raises(ValidationError):
        bay_free_kg(1000, 1001)


def test_count_variance_signed_exact() -> None:
    short = count_variance(book_kg=40000, counted_kg=38500, unit_value_cents_per_tonne=12000)
    assert short.variance_kg == -1500
    assert short.variance_bp == -375
    assert short.variance_cents == -18000
    over = count_variance(book_kg=10000, counted_kg=10250, unit_value_cents_per_tonne=8000)
    assert over.variance_kg == 250
    assert over.variance_bp == 250
    assert over.variance_cents == 2000
    empty_book = count_variance(book_kg=0, counted_kg=500, unit_value_cents_per_tonne=1000)
    assert empty_book.variance_bp == 0
    assert empty_book.variance_cents == 500
    with pytest.raises(ValidationError):
        count_variance(book_kg=-1, counted_kg=0, unit_value_cents_per_tonne=0)


def test_slot_minutes_and_overlap() -> None:
    assert slot_end_minute(540, 60) == 600
    assert slot_end_minute(1430, 60) == 1440
    assert slots_overlap(540, 60, 570, 60) is True
    assert slots_overlap(540, 60, 600, 60) is False
    assert slots_overlap(600, 60, 540, 60) is False
    with pytest.raises(ValidationError):
        slot_end_minute(1440, 60)
    with pytest.raises(ValidationError):
        slot_end_minute(540, 0)


def test_move_stock_between_bays_and_status(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    source = seed_bay(store, registry, ids)
    target = seed_bay(store, registry, ids, code="BAY-2")
    movement = move_stock(
        store,
        registry,
        code="MOVE-1",
        material_id=ids["material_id"],
        moved_on="2027-01-12",
        quantity_kg=15000,
        moved_by="Forklift 2",
        from_bay_id=row_int(source, "id"),
        to_bay_id=row_int(target, "id"),
    )
    assert movement["status"] == "recorded"
    assert get_record(store, registry, "storage-bay", row_int(source, "id"))["current_kg"] == 25000
    assert get_record(store, registry, "storage-bay", row_int(target, "id"))["current_kg"] == 55000
    move_stock(
        store,
        registry,
        code="MOVE-2",
        material_id=ids["material_id"],
        moved_on="2027-01-13",
        quantity_kg=45000,
        moved_by="Forklift 2",
        to_bay_id=row_int(target, "id"),
    )
    full = get_record(store, registry, "storage-bay", row_int(target, "id"))
    assert full["current_kg"] == 100000
    assert full["status"] == "full"
    move_stock(
        store,
        registry,
        code="MOVE-3",
        material_id=ids["material_id"],
        moved_on="2027-01-14",
        quantity_kg=10000,
        moved_by="Forklift 2",
        from_bay_id=row_int(target, "id"),
    )
    freed = get_record(store, registry, "storage-bay", row_int(target, "id"))
    assert freed["current_kg"] == 90000
    assert freed["status"] == "active"


def test_move_stock_refusals_roll_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    source = seed_bay(store, registry, ids)
    target = seed_bay(store, registry, ids, code="BAY-2")
    base = {
        "material_id": ids["material_id"],
        "moved_on": "2027-01-12",
        "moved_by": "Forklift 2",
    }
    with pytest.raises(ConflictError):
        move_stock(
            store,
            registry,
            code="MOVE-X",
            quantity_kg=40001,
            from_bay_id=row_int(source, "id"),
            **base,
        )
    with pytest.raises(ConflictError):
        move_stock(
            store,
            registry,
            code="MOVE-Y",
            quantity_kg=60001,
            to_bay_id=row_int(target, "id"),
            **base,
        )
    with pytest.raises(ValidationError):
        move_stock(store, registry, code="MOVE-Z", quantity_kg=1000, **base)
    with pytest.raises(ValidationError):
        move_stock(
            store,
            registry,
            code="MOVE-W",
            quantity_kg=1000,
            from_bay_id=row_int(source, "id"),
            to_bay_id=row_int(source, "id"),
            **base,
        )
    closed = transition_record(store, registry, "storage-bay", row_int(target, "id"), "closed")
    assert closed["status"] == "closed"
    with pytest.raises(ConflictError):
        move_stock(
            store,
            registry,
            code="MOVE-V",
            quantity_kg=1000,
            to_bay_id=row_int(target, "id"),
            **base,
        )
    assert list_records(store, registry, "bay-movement") == []
    assert get_record(store, registry, "storage-bay", row_int(source, "id"))["current_kg"] == 40000


def test_survey_stockpile_restates_estimate(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    pile = seed_stockpile(store, registry, ids, row_int(bay, "id"))
    result = survey_stockpile(
        store,
        registry,
        row_int(pile, "id"),
        code="SURV-1",
        surveyed_on="2027-01-19",
        surveyor="Yard lead",
        volume_m3_x10=760,
        density_kg_per_m3=500,
    )
    assert result["variance_kg"] == -2000
    survey = result["survey"]
    assert isinstance(survey, dict)
    assert survey["estimated_kg"] == 38000
    updated = get_record(store, registry, "stockpile", row_int(pile, "id"))
    assert updated["volume_m3_x10"] == 760
    assert updated["estimated_kg"] == 38000
    transition_record(store, registry, "stockpile", row_int(pile, "id"), "closed")
    with pytest.raises(ConflictError):
        survey_stockpile(
            store,
            registry,
            row_int(pile, "id"),
            code="SURV-2",
            surveyed_on="2027-01-20",
            surveyor="Yard lead",
            volume_m3_x10=700,
            density_kg_per_m3=500,
        )


def seed_count(
    store: Store, registry: SpecRegistry, ids: dict[str, int], bay: dict[str, object]
) -> dict[str, object]:
    """Counting count over one bay: book 40000, counted 38500."""
    count = create_record(
        store,
        registry,
        "inventory-count",
        {
            "code": "COUNT-1",
            "facility_id": ids["facility_id"],
            "counted_on": "2027-01-31",
            "counter": "Stock team",
        },
    )
    transition_record(store, registry, "inventory-count", row_int(count, "id"), "counting")
    create_record(
        store,
        registry,
        "count-line",
        {
            "code": "COUNT-1-1",
            "count_id": row_int(count, "id"),
            "bay_id": row_int(bay, "id"),
            "book_kg": 40000,
            "counted_kg": 38500,
            "unit_value_cents_per_tonne": 12000,
        },
    )
    return count


def test_reconcile_count_restates_bay_and_totals(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    count = seed_count(store, registry, ids, bay)
    reconciled = reconcile_count(store, registry, row_int(count, "id"))
    assert reconciled["status"] == "reconciled"
    assert reconciled["book_kg"] == 40000
    assert reconciled["counted_kg"] == 38500
    assert reconciled["variance_kg"] == -1500
    assert reconciled["variance_cents"] == -18000
    assert get_record(store, registry, "storage-bay", row_int(bay, "id"))["current_kg"] == 38500
    lines = list_records(store, registry, "count-line")
    assert lines[0]["variance_kg"] == -1500
    assert lines[0]["variance_cents"] == -18000
    with pytest.raises(ConflictError):
        reconcile_count(store, registry, row_int(count, "id"))


def test_reconcile_count_refuses_over_capacity(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    count = create_record(
        store,
        registry,
        "inventory-count",
        {
            "code": "COUNT-9",
            "facility_id": ids["facility_id"],
            "counted_on": "2027-01-31",
            "counter": "Stock team",
        },
    )
    transition_record(store, registry, "inventory-count", row_int(count, "id"), "counting")
    with pytest.raises(ConflictError):
        reconcile_count(store, registry, row_int(count, "id"))
    create_record(
        store,
        registry,
        "count-line",
        {
            "code": "COUNT-9-1",
            "count_id": row_int(count, "id"),
            "bay_id": row_int(bay, "id"),
            "book_kg": 40000,
            "counted_kg": 100001,
            "unit_value_cents_per_tonne": 12000,
        },
    )
    with pytest.raises(ConflictError):
        reconcile_count(store, registry, row_int(count, "id"))
    assert get_record(store, registry, "storage-bay", row_int(bay, "id"))["current_kg"] == 40000
    still = get_record(store, registry, "inventory-count", row_int(count, "id"))
    assert still["status"] == "counting"


def seed_hold(
    store: Store, registry: SpecRegistry, ids: dict[str, int], bay: dict[str, object]
) -> dict[str, object]:
    """Moisture hold over 2500 kg in the seeded bay."""
    return create_record(
        store,
        registry,
        "quarantine-hold",
        {
            "code": "HOLD-1",
            "facility_id": ids["facility_id"],
            "bay_id": row_int(bay, "id"),
            "material_id": ids["material_id"],
            "reason": "moisture",
            "held_on": "2027-01-12",
            "quantity_kg": 2500,
            "held_by": "QA lead",
        },
    )


def test_quarantine_release_and_dispose(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    hold = seed_hold(store, registry, ids, bay)
    with pytest.raises(ValidationError):
        release_quarantine_hold(store, registry, row_int(hold, "id"), released_on="2027-01-11")
    released = release_quarantine_hold(
        store, registry, row_int(hold, "id"), released_on="2027-01-20"
    )
    assert released["status"] == "released"
    assert released["released_on"] == "2027-01-20"
    assert get_record(store, registry, "storage-bay", row_int(bay, "id"))["current_kg"] == 40000
    with pytest.raises(ConflictError):
        release_quarantine_hold(store, registry, row_int(hold, "id"), released_on="2027-01-21")
    second = create_record(
        store,
        registry,
        "quarantine-hold",
        {
            "code": "HOLD-2",
            "facility_id": ids["facility_id"],
            "bay_id": row_int(bay, "id"),
            "reason": "contamination",
            "held_on": "2027-01-15",
            "quantity_kg": 2500,
            "held_by": "QA lead",
        },
    )
    disposed = release_quarantine_hold(
        store, registry, row_int(second, "id"), released_on="2027-01-22", dispose=True
    )
    assert disposed["status"] == "disposed"
    assert get_record(store, registry, "storage-bay", row_int(bay, "id"))["current_kg"] == 37500


def seed_slot(
    store: Store,
    registry: SpecRegistry,
    ids: dict[str, int],
    bay: dict[str, object],
    code: str = "SLOT-1",
    start_minute: int = 540,
) -> dict[str, object]:
    """Open 24-tonne loading slot at 09:00 for one hour."""
    return create_record(
        store,
        registry,
        "loading-slot",
        {
            "code": code,
            "bay_id": row_int(bay, "id"),
            "party_id": ids["party_id"],
            "slot_on": "2027-01-15",
            "start_minute": start_minute,
            "duration_minutes": 60,
            "capacity_kg": 24000,
        },
    )


def test_book_loading_slot_capacity_and_overlap(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    slot = seed_slot(store, registry, ids, bay)
    booked = book_loading_slot(store, registry, row_int(slot, "id"), quantity_kg=10000)
    assert booked["status"] == "booked"
    assert booked["booked_kg"] == 10000
    with pytest.raises(ConflictError):
        book_loading_slot(store, registry, row_int(slot, "id"), quantity_kg=14001)
    full = book_loading_slot(store, registry, row_int(slot, "id"), quantity_kg=14000)
    assert full["booked_kg"] == 24000
    overlapping = seed_slot(store, registry, ids, bay, code="SLOT-2", start_minute=570)
    with pytest.raises(ConflictError):
        book_loading_slot(store, registry, row_int(overlapping, "id"), quantity_kg=1000)
    later = seed_slot(store, registry, ids, bay, code="SLOT-3", start_minute=600)
    assert (
        book_loading_slot(store, registry, row_int(later, "id"), quantity_kg=5000)["booked_kg"]
        == 5000
    )
    transition_record(store, registry, "loading-slot", row_int(later, "id"), "cancelled")
    with pytest.raises(ConflictError):
        book_loading_slot(store, registry, row_int(later, "id"), quantity_kg=1000)


def test_bay_utilisation_and_yard_totals(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    seed_bay(store, registry, ids)
    seed_bay(store, registry, ids, code="BAY-2")
    rows = bay_utilisation(store, registry)
    assert [row["code"] for row in rows] == ["BAY-1", "BAY-2"]
    assert rows[0]["capacity_kg"] == 100000
    assert rows[0]["current_kg"] == 40000
    assert rows[0]["free_kg"] == 60000
    assert rows[0]["utilisation_bp"] == 4000
    totals = yard_totals(store, registry)
    assert totals == {
        "bays": 2,
        "capacity_kg": 200000,
        "current_kg": 80000,
        "free_kg": 120000,
        "utilisation_bp": 4000,
    }


def test_stockpile_inventory_and_count_summary(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    pile = seed_stockpile(store, registry, ids, row_int(bay, "id"))
    inventory = stockpile_inventory(store, registry)
    assert inventory == [
        {
            "material_id": ids["material_id"],
            "stockpiles": 1,
            "estimated_kg": 40000,
            "volume_m3_x10": 800,
        }
    ]
    transition_record(store, registry, "stockpile", row_int(pile, "id"), "closed")
    assert stockpile_inventory(store, registry) == []
    count = seed_count(store, registry, ids, bay)
    reconcile_count(store, registry, row_int(count, "id"))
    summary = count_variance_summary(store, registry)
    assert len(summary) == 1
    assert summary[0]["code"] == "COUNT-1"
    assert summary[0]["variance_kg"] == -1500
    assert summary[0]["variance_bp"] == -375
    assert summary[0]["variance_cents"] == -18000


def test_quarantine_ageing_and_slot_schedule(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    seed_hold(store, registry, ids, bay)
    ageing = quarantine_ageing(store, registry, as_of="2027-01-20")
    assert len(ageing) == 1
    assert ageing[0]["code"] == "HOLD-1"
    assert ageing[0]["held_days"] == 8
    assert ageing[0]["quantity_kg"] == 2500
    slot = seed_slot(store, registry, ids, bay)
    book_loading_slot(store, registry, row_int(slot, "id"), quantity_kg=10000)
    schedule = slot_schedule(store, registry, slot_on="2027-01-15")
    assert len(schedule) == 1
    assert schedule[0]["start_minute"] == 540
    assert schedule[0]["end_minute"] == 600
    assert schedule[0]["booked_kg"] == 10000
    assert schedule[0]["free_kg"] == 14000
    assert slot_schedule(store, registry, slot_on="2027-01-16") == []


def test_movement_totals_and_bundled_report(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    source = seed_bay(store, registry, ids)
    target = seed_bay(store, registry, ids, code="BAY-2")
    move_stock(
        store,
        registry,
        code="MOVE-1",
        material_id=ids["material_id"],
        moved_on="2027-01-12",
        quantity_kg=5000,
        moved_by="Forklift 2",
        to_bay_id=row_int(target, "id"),
    )
    move_stock(
        store,
        registry,
        code="MOVE-2",
        material_id=ids["material_id"],
        moved_on="2027-01-13",
        quantity_kg=3000,
        moved_by="Forklift 2",
        from_bay_id=row_int(source, "id"),
    )
    move_stock(
        store,
        registry,
        code="MOVE-3",
        material_id=ids["material_id"],
        moved_on="2027-01-14",
        quantity_kg=2000,
        moved_by="Forklift 2",
        from_bay_id=row_int(source, "id"),
        to_bay_id=row_int(target, "id"),
    )
    totals = movement_totals(store, registry, since="2027-01-12", until="2027-01-14")
    assert totals["movements"] == 3
    assert totals["in_kg"] == 5000
    assert totals["out_kg"] == 3000
    assert totals["between_kg"] == 2000
    report = warehouse_report(store, registry, as_of="2027-01-15")
    assert report["as_of"] == "2027-01-15"
    yard = report["yard"]
    assert isinstance(yard, dict)
    assert yard["current_kg"] == 82000


def test_warehouse_cli_permissions_and_handlers(store: Store, registry: SpecRegistry) -> None:
    assert WAREHOUSE_COMMAND_PERMISSIONS == {
        "move-stock": "warehouse.write",
        "survey-stockpile": "warehouse.write",
        "reconcile-count": "warehouse.write",
        "release-quarantine-hold": "warehouse.write",
        "book-loading-slot": "warehouse.write",
        "warehouse-report": "report.view",
    }
    ids = seed_base(store, registry)
    bay = seed_bay(store, registry, ids)
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_warehouse_commands(subparsers)
    move_args = parser.parse_args(
        [
            "move-stock",
            "--code",
            "MOVE-CLI",
            "--material-id",
            str(ids["material_id"]),
            "--moved-on",
            "2027-01-12",
            "--quantity-kg",
            "5000",
            "--moved-by",
            "Forklift 2",
            "--to-bay-id",
            str(row_int(bay, "id")),
        ]
    )
    move_args.actor = "cli"
    movement = move_args.handler(store, registry, move_args)
    assert movement["code"] == "MOVE-CLI"
    assert get_record(store, registry, "storage-bay", row_int(bay, "id"))["current_kg"] == 45000
    report_args = parser.parse_args(
        ["warehouse-report", "--on", "2027-01-15", "--since", "2027-01-12"]
    )
    report_args.actor = "cli"
    report = report_args.handler(store, registry, report_args)
    assert sorted(report) == [
        "alerts",
        "as_of",
        "bay_outlook",
        "bay_valuations",
        "bays",
        "counts",
        "movements",
        "quarantine",
        "quarantine_by_reason",
        "slot_utilisation",
        "slots",
        "stockpile_ageing",
        "stockpiles",
        "survey_drift",
        "valuation",
        "yard",
    ]
    assert report["movements"]["in_kg"] == 5000
    assert report["yard"]["current_kg"] == 45000
