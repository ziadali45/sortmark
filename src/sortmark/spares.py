"""Spare parts operations: stock movements and reorder handling.

Pure rules live in :mod:`sortmark.spare_rules`, re-exported here.
Operations wrap the record engine in single transactions, so
issuing a spare also decrements stock, writes the movement
ledger and updates the work order's parts cost as one unit.
"""

from __future__ import annotations

from sortmark.domain_maintenance import OPEN_WORK_ORDER_STATUSES
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record
from sortmark.records import row_int as _row_int
from sortmark.spare_rules import (
    parts_line_cost_cents,
    reorder_needed,
    stock_value_cents,
    suggested_reorder_qty,
    weighted_average_cost_cents,
)
from sortmark.spare_rules import require_positive_qty as _require_positive_qty
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

__all__ = [
    "parts_line_cost_cents",
    "reorder_needed",
    "stock_value_cents",
    "suggested_reorder_qty",
    "weighted_average_cost_cents",
]


def _record_movement(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    spare_part_id: int,
    work_order_id: int | None,
    kind: str,
    qty_delta: int,
    balance_after: int,
    unit_cost_cents: int,
    occurred_on: str,
    reference: str = "",
    actor: str,
) -> dict[str, object]:
    values: dict[str, object] = {
        "code": code,
        "spare_part_id": spare_part_id,
        "kind": kind,
        "qty_delta": qty_delta,
        "balance_after": balance_after,
        "unit_cost_cents": unit_cost_cents,
        "value_cents": qty_delta * unit_cost_cents,
        "reference": reference,
        "occurred_on": occurred_on,
    }
    if work_order_id is not None:
        values["work_order_id"] = work_order_id
    return create_record(store, registry, "spare-movement", values, actor=actor)


def receive_spare(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    spare_part_id: int,
    qty: int,
    unit_cost_cents: int,
    occurred_on: str,
    reference: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Receive stock at a unit cost, blending the stored average.

    Stock, blended cost and the movement ledger move together; a
    duplicate movement code rolls the receipt back entirely.
    """
    _require_positive_qty(qty)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    require_date("occurred_on", occurred_on)
    part = get_record(store, registry, "spare-part", spare_part_id)
    if part["status"] == "obsolete":
        raise ConflictError(f"spare part {part['code']} is obsolete")
    stock_after = _row_int(part, "stock_qty") + qty
    blended = weighted_average_cost_cents(
        _row_int(part, "stock_qty"), _row_int(part, "unit_cost_cents"), qty, unit_cost_cents
    )
    with store.transaction():
        updated = update_record(
            store,
            registry,
            "spare-part",
            spare_part_id,
            {"stock_qty": stock_after, "unit_cost_cents": blended},
            actor=actor,
        )
        movement = _record_movement(
            store,
            registry,
            code=code,
            spare_part_id=spare_part_id,
            work_order_id=None,
            kind="receipt",
            qty_delta=qty,
            balance_after=stock_after,
            unit_cost_cents=unit_cost_cents,
            occurred_on=occurred_on,
            reference=reference,
            actor=actor,
        )
    return {"spare_part": updated, "movement": movement, "stock_qty": stock_after}


def adjust_spare_stock(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    spare_part_id: int,
    qty_delta: int,
    occurred_on: str,
    kind: str = "adjustment",
    reference: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Stocktake correction or write-off, ledgered like any movement."""
    if isinstance(qty_delta, bool) or not isinstance(qty_delta, int) or qty_delta == 0:
        raise ValidationError("qty_delta must be a non-zero integer")
    if kind not in ("adjustment", "write_off"):
        raise ValidationError("kind must be adjustment or write_off")
    if kind == "write_off" and qty_delta > 0:
        raise ValidationError("write_off qty_delta must be negative")
    require_date("occurred_on", occurred_on)
    part = get_record(store, registry, "spare-part", spare_part_id)
    stock_after = _row_int(part, "stock_qty") + qty_delta
    if stock_after < 0:
        raise ConflictError(f"spare part {part['code']} stock would go negative")
    with store.transaction():
        updated = update_record(
            store, registry, "spare-part", spare_part_id, {"stock_qty": stock_after}, actor=actor
        )
        movement = _record_movement(
            store,
            registry,
            code=code,
            spare_part_id=spare_part_id,
            work_order_id=None,
            kind=kind,
            qty_delta=qty_delta,
            balance_after=stock_after,
            unit_cost_cents=_row_int(part, "unit_cost_cents"),
            occurred_on=occurred_on,
            reference=reference,
            actor=actor,
        )
    return {"spare_part": updated, "movement": movement, "stock_qty": stock_after}


def work_order_parts_cents(store: Store, work_order_id: int) -> int:
    """Net parts cost from issued lines, after returns, in cents."""
    total = store.scalar(
        "SELECT COALESCE(SUM(line_cost_cents), 0) FROM work_order_parts WHERE work_order_id = ?",
        (work_order_id,),
    )
    return int(str(total))


def issue_spare(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    work_order_id: int,
    spare_part_id: int,
    qty: int,
    issued_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue spares to open work at the part's current unit cost.

    One transaction: the part line, the stock decrement, the
    movement ledger and the work order's parts/total cost. Stock
    can never go negative and quarantined or obsolete parts
    cannot be issued.
    """
    _require_positive_qty(qty)
    require_date("issued_on", issued_on)
    order = get_record(store, registry, "work-order", work_order_id)
    if order["status"] not in OPEN_WORK_ORDER_STATUSES:
        raise ConflictError(f"work order {order['code']} is {order['status']}, not open")
    part = get_record(store, registry, "spare-part", spare_part_id)
    if part["status"] != "active":
        raise ConflictError(f"spare part {part['code']} is {part['status']}, cannot issue")
    stock = _row_int(part, "stock_qty")
    if qty > stock:
        raise ConflictError(f"spare part {part['code']} has {stock} in stock, need {qty}")
    unit_cost = _row_int(part, "unit_cost_cents")
    line_cost = parts_line_cost_cents(qty, unit_cost)
    stock_after = stock - qty
    with store.transaction():
        line = create_record(
            store,
            registry,
            "work-order-part",
            {
                "code": code,
                "work_order_id": work_order_id,
                "spare_part_id": spare_part_id,
                "qty": qty,
                "unit_cost_cents": unit_cost,
                "line_cost_cents": line_cost,
                "issued_on": issued_on,
            },
            actor=actor,
        )
        update_record(
            store, registry, "spare-part", spare_part_id, {"stock_qty": stock_after}, actor=actor
        )
        _record_movement(
            store,
            registry,
            code=f"{code}-MOV",
            spare_part_id=spare_part_id,
            work_order_id=work_order_id,
            kind="issue",
            qty_delta=-qty,
            balance_after=stock_after,
            unit_cost_cents=unit_cost,
            occurred_on=issued_on,
            actor=actor,
        )
        parts_cents = work_order_parts_cents(store, work_order_id)
        updated_order = update_record(
            store,
            registry,
            "work-order",
            work_order_id,
            {
                "parts_cost_cents": parts_cents,
                "total_cost_cents": _row_int(order, "labour_cost_cents") + parts_cents,
            },
            actor=actor,
        )
    return {
        "line": line,
        "stock_qty": stock_after,
        "parts_cost_cents": parts_cents,
        "total_cost_cents": updated_order["total_cost_cents"],
        "reorder_needed": reorder_needed(stock_after, _row_int(part, "reorder_point")),
    }


def return_spare(
    store: Store,
    registry: SpecRegistry,
    line_id: int,
    *,
    code: str,
    qty: int,
    returned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Return unused spares from a line back into stock.

    Partial returns keep the line partially_returned with its net
    cost reduced; returning the rest closes it. Completed work
    orders keep their frozen cost, so returns must land first.
    """
    _require_positive_qty(qty)
    require_date("returned_on", returned_on)
    line = get_record(store, registry, "work-order-part", line_id)
    if line["status"] not in ("issued", "partially_returned"):
        raise ConflictError(f"part line {line['code']} is {line['status']}, cannot return")
    outstanding = _row_int(line, "qty") - _row_int(line, "returned_qty")
    if qty > outstanding:
        raise ConflictError(f"part line {line['code']} has {outstanding} outstanding, not {qty}")
    order = get_record(store, registry, "work-order", _row_int(line, "work_order_id"))
    if order["status"] not in OPEN_WORK_ORDER_STATUSES:
        raise ConflictError(f"work order {order['code']} is {order['status']}, cost is frozen")
    part = get_record(store, registry, "spare-part", _row_int(line, "spare_part_id"))
    returned_total = _row_int(line, "returned_qty") + qty
    stock_after = _row_int(part, "stock_qty") + qty
    net_cost = (_row_int(line, "qty") - returned_total) * _row_int(line, "unit_cost_cents")
    target = "returned" if returned_total == _row_int(line, "qty") else "partially_returned"
    with store.transaction():
        update_record(
            store,
            registry,
            "work-order-part",
            line_id,
            {
                "returned_qty": returned_total,
                "line_cost_cents": net_cost,
                "returned_on": returned_on,
            },
            actor=actor,
        )
        if target != line["status"]:
            transition_record(store, registry, "work-order-part", line_id, target, actor=actor)
        update_record(
            store,
            registry,
            "spare-part",
            _row_int(line, "spare_part_id"),
            {"stock_qty": stock_after},
            actor=actor,
        )
        _record_movement(
            store,
            registry,
            code=code,
            spare_part_id=_row_int(line, "spare_part_id"),
            work_order_id=_row_int(line, "work_order_id"),
            kind="return",
            qty_delta=qty,
            balance_after=stock_after,
            unit_cost_cents=_row_int(line, "unit_cost_cents"),
            occurred_on=returned_on,
            actor=actor,
        )
        parts_cents = work_order_parts_cents(store, _row_int(line, "work_order_id"))
        update_record(
            store,
            registry,
            "work-order",
            _row_int(line, "work_order_id"),
            {
                "parts_cost_cents": parts_cents,
                "total_cost_cents": _row_int(order, "labour_cost_cents") + parts_cents,
            },
            actor=actor,
        )
    return {
        "line_id": line_id,
        "status": target,
        "returned_qty": returned_total,
        "stock_qty": stock_after,
        "parts_cost_cents": parts_cents,
    }
