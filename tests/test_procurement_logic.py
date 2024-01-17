"""Procurement pricing, conversion, receipts, matching and reports."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.errors import ValidationError
from sortmark.procurement import (
    approval_tier,
    fill_bp,
    line_value_cents,
    match_decision,
    order_totals,
)
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_procurement_specs import (
    procurement_registry,
    procurement_store,
    seed_requisition,
)


@pytest.fixture()
def registry() -> SpecRegistry:
    return procurement_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = procurement_store(tmp_path / "procurement.db")
    yield opened
    opened.close()


def test_line_value_and_order_totals_exact() -> None:
    assert line_value_cents(4, 31250) == 125000
    assert line_value_cents(1, 0) == 0
    totals = order_totals([(4, 31250), (10, 1250)], 2000)
    assert totals.subtotal_cents == 137500
    assert totals.tax_cents == 27500
    assert totals.total_cents == 165000
    assert totals.line_count == 2
    # Tax rounds half-up once on the subtotal: 999 at 2000 bp is
    # 199.8 -> 200, never 199.
    odd = order_totals([(3, 333)], 2000)
    assert (odd.subtotal_cents, odd.tax_cents, odd.total_cents) == (999, 200, 1199)
    assert order_totals([], 2000).total_cents == 0
    with pytest.raises(ValidationError):
        line_value_cents(0, 100)
    with pytest.raises(ValidationError):
        order_totals([(1, 100)], 10001)


def test_approval_tier_boundaries() -> None:
    assert approval_tier(0) == "supervisor"
    assert approval_tier(50_000) == "supervisor"
    assert approval_tier(50_001) == "manager"
    assert approval_tier(250_000) == "manager"
    assert approval_tier(250_001) == "director"
    assert approval_tier(1_000_000) == "director"
    assert approval_tier(1_000_001) == "board"
    with pytest.raises(ValidationError):
        approval_tier(-1)


def test_fill_bp_floors_and_refuses_overfill() -> None:
    assert fill_bp(0, 4) == 0
    assert fill_bp(3, 4) == 7500
    assert fill_bp(1, 3) == 3333
    assert fill_bp(4, 4) == 10000
    with pytest.raises(ValidationError):
        fill_bp(5, 4)
    with pytest.raises(ValidationError):
        fill_bp(0, 0)


def test_match_decision_tolerance_exact() -> None:
    exact = match_decision(invoiced_cents=125000, received_value_cents=125000, tolerance_bp=100)
    assert exact.variance_cents == 0
    assert exact.tolerance_cents == 1250
    assert exact.within_tolerance is True
    edge = match_decision(invoiced_cents=126250, received_value_cents=125000, tolerance_bp=100)
    assert edge.variance_cents == 1250
    assert edge.within_tolerance is True
    over = match_decision(invoiced_cents=126251, received_value_cents=125000, tolerance_bp=100)
    assert over.variance_cents == 1251
    assert over.within_tolerance is False
    under = match_decision(invoiced_cents=120000, received_value_cents=125000, tolerance_bp=100)
    assert under.variance_cents == -5000
    assert under.within_tolerance is False
    nothing = match_decision(invoiced_cents=1, received_value_cents=0, tolerance_bp=10000)
    assert nothing.tolerance_cents == 0
    assert nothing.within_tolerance is False


def seed_priced_requisition(
    store: Store, registry: SpecRegistry, ids: dict[str, int]
) -> dict[str, object]:
    """Requisition with belt and fastener lines worth 137500 cents."""
    requisition = seed_requisition(store, registry, ids)
    create_record(
        store,
        registry,
        "requisition-line",
        {
            "code": "REQ-101-1",
            "requisition_id": row_int(requisition, "id"),
            "description": "Belt section 10m",
            "quantity": 4,
            "unit_cost_cents": 31250,
        },
    )
    create_record(
        store,
        registry,
        "requisition-line",
        {
            "code": "REQ-101-2",
            "requisition_id": row_int(requisition, "id"),
            "description": "Fastener kit",
            "quantity": 10,
            "unit_cost_cents": 1250,
        },
    )
    return requisition
