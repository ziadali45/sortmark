"""Pure spare-part rules: costing, reorder and blended receipt cost.

No database access; :mod:`sortmark.spares` composes these rules
with the record engine. Money is integer cents throughout.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, require_non_negative


def parts_line_cost_cents(qty: int, unit_cost_cents: int) -> int:
    """Exact line cost; quantities and unit costs are integers."""
    require_non_negative("qty", qty)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    return qty * unit_cost_cents


def reorder_needed(stock_qty: int, reorder_point: int) -> bool:
    """True at or below the reorder point (zero point means unset)."""
    require_non_negative("stock_qty", stock_qty)
    require_non_negative("reorder_point", reorder_point)
    return reorder_point > 0 and stock_qty <= reorder_point


def suggested_reorder_qty(stock_qty: int, reorder_point: int, reorder_qty: int) -> int:
    """Units to order to get back above the point by the batch size.

    Ordering ``reorder_qty`` when set; otherwise enough to reach
    twice the reorder point. Zero when no reorder is needed.
    """
    require_non_negative("reorder_qty", reorder_qty)
    if not reorder_needed(stock_qty, reorder_point):
        return 0
    if reorder_qty > 0:
        return reorder_qty
    return 2 * reorder_point - stock_qty


def stock_value_cents(stock_qty: int, unit_cost_cents: int) -> int:
    """Inventory value of a spare line at its unit cost, exact."""
    return parts_line_cost_cents(stock_qty, unit_cost_cents)


def weighted_average_cost_cents(
    stock_qty: int, unit_cost_cents: int, received_qty: int, received_unit_cost_cents: int
) -> int:
    """Blended unit cost after a receipt, half-up to whole cents."""
    require_non_negative("stock_qty", stock_qty)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    require_non_negative("received_unit_cost_cents", received_unit_cost_cents)
    if isinstance(received_qty, bool) or not isinstance(received_qty, int) or received_qty < 1:
        raise ValidationError("received_qty must be a positive integer")
    total_value = stock_qty * unit_cost_cents + received_qty * received_unit_cost_cents
    return div_half_up(total_value, stock_qty + received_qty)


def require_positive_qty(qty: int) -> int:
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        raise ValidationError("qty must be a positive integer")
    return qty
