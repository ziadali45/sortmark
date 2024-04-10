"""Packaging arithmetic, operations, reports and CLI wiring."""

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_packaging_specs import (
    packaging_registry,
    packaging_store,
    seed_base,
    seed_item,
)

from sortmark.cli_packaging import PACKAGING_COMMAND_PERMISSIONS, add_packaging_commands
from sortmark.errors import ConflictError, ValidationError
from sortmark.packaging import (
    count_variance,
    credit_supplier_return,
    days_of_stock,
    issue_packaging,
    label_yield_bp,
    move_pallets,
    pallet_deposit_cents,
    receive_packaging_batch,
    reconcile_packaging_count,
    record_wrap_check,
    reorder_needed,
    stock_value_cents,
    usage_per_bale_milli,
    use_labels,
    waste_bp,
    weighted_unit_cost_cents,
    wrap_verdict,
)
from sortmark.packaging_reports import packaging_report
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def registry() -> SpecRegistry:
    return packaging_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = packaging_store(tmp_path / "packaging-logic.db")
    yield opened
    opened.close()


def test_usage_per_bale_and_waste_exact() -> None:
    assert usage_per_bale_milli(5, 40) == 125
    assert usage_per_bale_milli(1, 3) == 333
    assert usage_per_bale_milli(2, 3) == 667
    assert waste_bp(1, 5) == 2000
    assert waste_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        usage_per_bale_milli(5, 0)
    with pytest.raises(ValidationError):
        waste_bp(6, 5)


def test_weighted_cost_value_and_reorder() -> None:
    # 50 at 1200 plus 50 at 1400 blends to 1300 exactly.
    assert weighted_unit_cost_cents(50, 1200, 50, 1400) == 1300
    assert weighted_unit_cost_cents(0, 0, 10, 999) == 999
    assert weighted_unit_cost_cents(3, 100, 1, 101) == 100
    assert stock_value_cents(45, 1300) == 58500
    assert reorder_needed(10, 10) is True
    assert reorder_needed(11, 10) is False


def test_days_of_stock_and_label_yield() -> None:
    assert days_of_stock(45, 5, 10) == 90
    assert days_of_stock(10, 3, 7) == 23
    assert days_of_stock(10, 0, 7) == -1
    assert label_yield_bp(450, 500) == 9000
    assert label_yield_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        label_yield_bp(501, 500)


def test_wrap_verdict_and_pallet_deposit() -> None:
    assert wrap_verdict(4, 4, 6000) == "pass"
    assert wrap_verdict(3, 4, 9000) == "fail"
    assert wrap_verdict(6, 4, 5999) == "fail"
    assert pallet_deposit_cents(100, 5, 1500) == 142500
    assert count_variance(45, 43) == -2
    assert count_variance(45, 47) == 2
    with pytest.raises(ValidationError):
        pallet_deposit_cents(10, 11, 1500)
    with pytest.raises(ValidationError):
        wrap_verdict(4, 4, 10001)


def seed_stocked_item(
    store: Store, registry: SpecRegistry, ids: dict[str, int]
) -> dict[str, object]:
    """Film item with two batches: 50 at 1200, then 50 at 1400."""
    item = seed_item(store, registry, ids)
    receive_packaging_batch(
        store,
        registry,
        row_int(item, "id"),
        code="BATCH-1",
        received_on="2027-01-02",
        quantity=50,
        unit_cost_cents=1200,
        party_id=ids["party_id"],
        expires_on="2027-07-02",
    )
    received = receive_packaging_batch(
        store,
        registry,
        row_int(item, "id"),
        code="BATCH-2",
        received_on="2027-01-09",
        quantity=50,
        unit_cost_cents=1400,
        party_id=ids["party_id"],
    )
    stored = received["item"]
    assert isinstance(stored, dict)
    return stored


def test_receive_batch_blends_cost_and_balance(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_stocked_item(store, registry, ids)
    assert item["on_hand"] == 100
    assert item["unit_cost_cents"] == 1300
    with pytest.raises(ValidationError, match="expires_on"):
        receive_packaging_batch(
            store,
            registry,
            row_int(item, "id"),
            code="BATCH-3",
            received_on="2027-02-01",
            quantity=10,
            unit_cost_cents=1000,
            expires_on="2027-01-01",
        )


def test_issue_packaging_fifo_allocations_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_stocked_item(store, registry, ids)
    issued = issue_packaging(
        store,
        registry,
        row_int(item, "id"),
        code="USE-1",
        used_on="2027-01-10",
        quantity=60,
        bales_produced=480,
        waste_quantity=3,
        material_id=ids["material_id"],
    )
    assert issued["allocations"] == [
        {"batch_code": "BATCH-1", "quantity": 50},
        {"batch_code": "BATCH-2", "quantity": 10},
    ]
    stored = issued["item"]
    assert isinstance(stored, dict)
    assert stored["on_hand"] == 40
    batches = store.query(
        "SELECT code, quantity_remaining, status FROM packaging_batches ORDER BY id"
    )
    assert batches == [
        {"code": "BATCH-1", "quantity_remaining": 0, "status": "depleted"},
        {"code": "BATCH-2", "quantity_remaining": 40, "status": "available"},
    ]


def test_issue_packaging_refuses_beyond_shelf(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_stocked_item(store, registry, ids)
    with pytest.raises(ConflictError, match="holds 100, cannot issue 101"):
        issue_packaging(
            store,
            registry,
            row_int(item, "id"),
            code="USE-9",
            used_on="2027-01-10",
            quantity=101,
        )
    assert get_record(store, registry, "packaging-item", row_int(item, "id"))["on_hand"] == 100


def test_reconcile_count_restates_balance(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_stocked_item(store, registry, ids)
    count = create_record(
        store,
        registry,
        "packaging-count",
        {
            "code": "PCNT-1",
            "item_id": row_int(item, "id"),
            "counted_on": "2027-01-31",
            "counter": "Stock team",
            "counted_quantity": 97,
        },
    )
    transition_record(store, registry, "packaging-count", row_int(count, "id"), "counting")
    result = reconcile_packaging_count(store, registry, row_int(count, "id"))
    assert result["variance"] == -3
    stored = result["count"]
    assert isinstance(stored, dict)
    assert stored["book_quantity"] == 100
    assert stored["status"] == "reconciled"
    assert get_record(store, registry, "packaging-item", row_int(item, "id"))["on_hand"] == 97


def test_use_labels_closes_batch_when_accounted(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    batch = create_record(
        store,
        registry,
        "label-batch",
        {
            "code": "LBL-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "printed_on": "2027-01-02",
            "labels_printed": 500,
        },
    )
    first = use_labels(store, registry, row_int(batch, "id"), labels_used=300, labels_void=10)
    assert first["yield_bp"] == 6000
    with pytest.raises(ConflictError, match="printed 500"):
        use_labels(store, registry, row_int(batch, "id"), labels_used=191)
    closed = use_labels(store, registry, row_int(batch, "id"), labels_used=180, labels_void=10)
    assert closed["yield_bp"] == 9600
    stored = closed["batch"]
    assert isinstance(stored, dict)
    assert stored["status"] == "closed"


def test_move_pallets_directions_and_deposit(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    pool = create_record(
        store,
        registry,
        "pallet-pool",
        {
            "code": "POOL-1",
            "facility_id": ids["facility_id"],
            "label": "Euro pallets",
            "on_hand": 100,
            "deposit_cents": 1500,
        },
    )
    moved = move_pallets(store, registry, row_int(pool, "id"), direction="out", quantity=30)
    assert moved["deposit_cents"] == 105000
    damaged = move_pallets(store, registry, row_int(pool, "id"), direction="damaged", quantity=5)
    assert damaged["deposit_cents"] == 97500
    with pytest.raises(ConflictError, match="65 sound pallets"):
        move_pallets(store, registry, row_int(pool, "id"), direction="out", quantity=66)
    back = move_pallets(store, registry, row_int(pool, "id"), direction="returned", quantity=10)
    stored = back["pool"]
    assert isinstance(stored, dict)
    assert stored["on_hand"] == 80


def test_wrap_check_and_supplier_return_credit(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_stocked_item(store, registry, ids)
    check = record_wrap_check(
        store,
        registry,
        code="WRAP-1",
        facility_id=ids["facility_id"],
        checked_on="2027-01-03",
        checker="QA lead",
        layers=3,
        required_layers=4,
        tension_bp=9000,
    )
    assert check["result"] == "fail"
    ret = create_record(
        store,
        registry,
        "supplier-return",
        {
            "code": "RET-1",
            "item_id": row_int(item, "id"),
            "party_id": ids["party_id"],
            "returned_on": "2027-01-10",
            "quantity": 3,
            "reason": "torn rolls",
        },
    )
    with pytest.raises(ConflictError, match="is raised"):
        credit_supplier_return(store, registry, row_int(ret, "id"), credit_cents=3600)
    transition_record(store, registry, "supplier-return", row_int(ret, "id"), "collected")
    credited = credit_supplier_return(store, registry, row_int(ret, "id"), credit_cents=3600)
    assert credited["status"] == "credited"
    assert credited["credit_cents"] == 3600
    assert get_record(store, registry, "packaging-item", row_int(item, "id"))["on_hand"] == 97


def test_packaging_report_exact_aggregates(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_stocked_item(store, registry, ids)
    issue_packaging(
        store,
        registry,
        row_int(item, "id"),
        code="USE-1",
        used_on="2027-01-10",
        quantity=60,
        bales_produced=480,
        waste_quantity=3,
        material_id=ids["material_id"],
    )
    batch = create_record(
        store,
        registry,
        "label-batch",
        {
            "code": "LBL-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "printed_on": "2027-01-02",
            "labels_printed": 500,
        },
    )
    use_labels(store, registry, row_int(batch, "id"), labels_used=450, labels_void=10)
    create_record(
        store,
        registry,
        "pallet-pool",
        {
            "code": "POOL-1",
            "facility_id": ids["facility_id"],
            "label": "Euro pallets",
            "on_hand": 100,
            "damaged": 5,
            "deposit_cents": 1500,
        },
    )
    record_wrap_check(
        store,
        registry,
        code="WRAP-1",
        facility_id=ids["facility_id"],
        checked_on="2027-01-03",
        checker="QA lead",
        layers=4,
        required_layers=4,
        tension_bp=8000,
    )
    report = packaging_report(store, registry, since="2027-01-01", on_date="2027-01-11")
    assert report["reorder_items"] == 0
    assert report["stock_value_cents"] == 52000
    stock = report["stock"]
    assert isinstance(stock, list)
    assert stock[0]["code"] == "FILM-1"
    assert stock[0]["on_hand"] == 40
    assert stock[0]["used_in_period"] == 60
    assert stock[0]["days_of_stock"] == 6
    assert report["usage"] == [
        {
            "item_id": 1,
            "issues": 1,
            "quantity": 60,
            "bales_produced": 480,
            "waste_quantity": 3,
            "per_bale_milli": 125,
            "waste_bp": 500,
        }
    ]
    assert report["label_yield"] == [
        {"material_id": 1, "batches": 1, "printed": 500, "used": 450, "void": 10, "yield_bp": 9000}
    ]
    pools = report["pallet_pools"]
    assert isinstance(pools, list)
    assert pools[0]["sound"] == 95
    assert pools[0]["deposit_cents"] == 142500
    assert report["wrap_checks"] == [
        {"facility_id": 1, "checks": 1, "passed": 1, "failed": 0, "pass_bp": 10000}
    ]
    expiry = report["batch_expiry"]
    assert isinstance(expiry, list)
    assert expiry == []


def test_packaging_cli_commands_and_permissions() -> None:
    parser = argparse.ArgumentParser(prog="sortmark")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_packaging_commands(subparsers)
    assert set(subparsers.choices) == set(PACKAGING_COMMAND_PERMISSIONS)
    assert PACKAGING_COMMAND_PERMISSIONS == {
        "receive-packaging-batch": "packaging.write",
        "issue-packaging": "packaging.write",
        "reconcile-packaging-count": "packaging.write",
        "use-labels": "packaging.write",
        "move-pallets": "packaging.write",
        "record-wrap-check": "packaging.write",
        "credit-supplier-return": "packaging.write",
        "packaging-report": "report.view",
    }
