"""Procurement operations: pricing, conversion, receipts, matching.

Every figure is exact integer arithmetic: line values are quantity
times unit cents, tax is a basis-point share rounded half-up once
on the subtotal, and a three-way match compares invoiced cents
against received value with a basis-point tolerance on the received
figure. Multi-step operations run in one transaction with their
checks under the write lock, so a refused conversion, receipt or
match leaves no half-copied lines or half-moved statuses behind.
Reports live in :mod:`sortmark.procurement_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import bp_share_cents, div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.validation import require_percent_bp


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def line_value_cents(quantity: int, unit_cost_cents: int) -> int:
    """Exact value of one priced line, in cents."""
    _require_positive("quantity", quantity)
    _require_non_negative("unit_cost_cents", unit_cost_cents)
    return quantity * unit_cost_cents


@dataclass(frozen=True)
class OrderTotals:
    """Priced order: subtotal, tax and gross total in cents."""

    subtotal_cents: int
    tax_cents: int
    total_cents: int
    line_count: int


def order_totals(lines: list[tuple[int, int]], tax_bp: int) -> OrderTotals:
    """Totals for (quantity, unit cents) lines at a tax rate.

    Tax is charged once on the subtotal, half-up, never per line,
    so the order total reproduces from the lines exactly.
    """
    require_percent_bp("tax_bp", tax_bp)
    subtotal = sum(line_value_cents(quantity, unit) for quantity, unit in lines)
    tax = bp_share_cents(subtotal, tax_bp)
    return OrderTotals(subtotal, tax, subtotal + tax, len(lines))


# Approval tiers in cents: at or below the limit, that tier may
# approve; above the top limit the board tier is required.
APPROVAL_TIERS = (
    (50_000, "supervisor"),
    (250_000, "manager"),
    (1_000_000, "director"),
)


def approval_tier(amount_cents: int) -> str:
    """Smallest approval tier allowed to approve an amount."""
    _require_non_negative("amount_cents", amount_cents)
    for limit, tier in APPROVAL_TIERS:
        if amount_cents <= limit:
            return tier
    return "board"


def fill_bp(quantity_received: int, quantity_ordered: int) -> int:
    """Received share of an ordered quantity, floored in bp."""
    _require_non_negative("quantity_received", quantity_received)
    _require_positive("quantity_ordered", quantity_ordered)
    if quantity_received > quantity_ordered:
        raise ValidationError("quantity_received cannot exceed quantity_ordered")
    return ratio_bp(quantity_received, quantity_ordered)


@dataclass(frozen=True)
class MatchDecision:
    """Three-way match outcome for one supplier invoice."""

    invoiced_cents: int
    received_value_cents: int
    variance_cents: int
    tolerance_cents: int
    within_tolerance: bool


def match_decision(
    *, invoiced_cents: int, received_value_cents: int, tolerance_bp: int
) -> MatchDecision:
    """Compare invoiced cents with received value within tolerance.

    Variance is invoiced minus received, signed so an over-billing
    is positive. Tolerance is a basis-point share of received
    value, half-up; an invoice against nothing received tolerates
    only an exact zero.
    """
    _require_non_negative("invoiced_cents", invoiced_cents)
    _require_non_negative("received_value_cents", received_value_cents)
    require_percent_bp("tolerance_bp", tolerance_bp)
    variance = invoiced_cents - received_value_cents
    tolerance = div_half_up(received_value_cents * tolerance_bp, 10_000)
    return MatchDecision(
        invoiced_cents=invoiced_cents,
        received_value_cents=received_value_cents,
        variance_cents=variance,
        tolerance_cents=tolerance,
        within_tolerance=abs(variance) <= tolerance,
    )
