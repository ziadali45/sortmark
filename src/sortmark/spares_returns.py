"""Spare returns from work-order part lines back into stock.

Split from :mod:`sortmark.spares`, which re-exports this
name. The return, stock restoration, movement ledger and
work-order cost update land as one transaction.
"""

from __future__ import annotations

from sortmark.domain_maintenance import OPEN_WORK_ORDER_STATUSES
from sortmark.errors import ConflictError
from sortmark.records import get_record
from sortmark.records import row_int as _row_int
from sortmark.spare_rules import require_positive_qty as _require_positive_qty
from sortmark.spares_ledger import record_movement as _record_movement
from sortmark.spares_ledger import work_order_parts_cents
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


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
