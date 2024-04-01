"""Packaging operations: receipts, FIFO issues, counts, returns.

Item balances move only through batch receipts, FIFO issues,
count reconciliation and supplier returns, each in one
transaction with its checks under the write lock. A batch that
empties depletes in the same commit as the issue that emptied
it, and an item's unit cost is the weighted average of what is
actually on the shelf. Reports live in
:mod:`sortmark.packaging_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive


def usage_per_bale_milli(quantity: int, bales_produced: int) -> int:
    """Packaging units per bale in thousandths, half-up."""
    require_non_negative("quantity", quantity)
    require_positive("bales_produced", bales_produced)
    return div_half_up(quantity * 1000, bales_produced)


def waste_bp(waste_quantity: int, quantity: int) -> int:
    """Wasted share of issued packaging in basis points."""
    require_non_negative("waste_quantity", waste_quantity)
    require_non_negative("quantity", quantity)
    if waste_quantity > quantity:
        raise ValidationError("waste_quantity cannot exceed quantity")
    if quantity == 0:
        return 0
    return ratio_bp(waste_quantity, quantity)


def weighted_unit_cost_cents(
    on_hand: int, current_cost_cents: int, received: int, received_cost_cents: int
) -> int:
    """Blended unit cost after a receipt, half-up to whole cents."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("current_cost_cents", current_cost_cents)
    require_positive("received", received)
    require_non_negative("received_cost_cents", received_cost_cents)
    total = on_hand + received
    return div_half_up(on_hand * current_cost_cents + received * received_cost_cents, total)


def stock_value_cents(on_hand: int, unit_cost_cents: int) -> int:
    """Shelf value of an item at its blended unit cost."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("unit_cost_cents", unit_cost_cents)
    return on_hand * unit_cost_cents


def reorder_needed(on_hand: int, reorder_level: int) -> bool:
    """Whether stock has fallen to the reorder level."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("reorder_level", reorder_level)
    return on_hand <= reorder_level


def days_of_stock(on_hand: int, used_quantity: int, period_days: int) -> int:
    """Whole days stock lasts at the period's usage rate, floored.

    Zero usage in the period means no measurable burn rate, so
    the answer is -1 rather than an invented horizon.
    """
    require_non_negative("on_hand", on_hand)
    require_non_negative("used_quantity", used_quantity)
    require_positive("period_days", period_days)
    if used_quantity == 0:
        return -1
    return on_hand * period_days // used_quantity


def label_yield_bp(labels_used: int, labels_printed: int) -> int:
    """Share of printed labels that reached a bale."""
    require_non_negative("labels_used", labels_used)
    require_non_negative("labels_printed", labels_printed)
    if labels_used > labels_printed:
        raise ValidationError("labels_used cannot exceed labels_printed")
    if labels_printed == 0:
        return 0
    return ratio_bp(labels_used, labels_printed)


def wrap_verdict(layers: int, required_layers: int, tension_bp: int) -> str:
    """Wrap check verdict from layers and film tension.

    Tension below 6000 bp is slack film however many layers were
    applied; both conditions must hold for a pass.
    """
    require_non_negative("layers", layers)
    require_non_negative("required_layers", required_layers)
    require_non_negative("tension_bp", tension_bp)
    if tension_bp > 10000:
        raise ValidationError("tension_bp cannot exceed 10000")
    if layers >= required_layers and tension_bp >= 6000:
        return "pass"
    return "fail"


def pallet_deposit_cents(on_hand: int, damaged: int, deposit_cents: int) -> int:
    """Deposit value held in a pallet pool, damaged excluded."""
    require_non_negative("on_hand", on_hand)
    require_non_negative("damaged", damaged)
    require_non_negative("deposit_cents", deposit_cents)
    if damaged > on_hand:
        raise ValidationError("damaged cannot exceed on_hand")
    return (on_hand - damaged) * deposit_cents


def count_variance(book_quantity: int, counted_quantity: int) -> int:
    """Signed count variance: counted minus book."""
    require_non_negative("book_quantity", book_quantity)
    require_non_negative("counted_quantity", counted_quantity)
    return counted_quantity - book_quantity
