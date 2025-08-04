"""Pure contract rules: tender scoring, indexation, credits.

Every figure is exact integer arithmetic, rounded half-up
once. Tender, contract and amendment operations live in
:mod:`sortmark.contracts`, which re-exports these names.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, bp_share_cents, div_half_up, kg_value_cents, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.validation import require_percent_bp


def validate_weights(
    price_weight_bp: int, quality_weight_bp: int, service_weight_bp: int
) -> tuple[int, int, int]:
    """Tender scoring weights: each 0..10000, summing to exactly 10000."""
    weights = (
        require_percent_bp("price_weight_bp", price_weight_bp),
        require_percent_bp("quality_weight_bp", quality_weight_bp),
        require_percent_bp("service_weight_bp", service_weight_bp),
    )
    if sum(weights) != BP_WHOLE:
        raise ValidationError(f"scoring weights must sum to 10000 bp, got {sum(weights)}")
    return weights


def price_score_bp(bid_price_cents: int, lowest_price_cents: int) -> int:
    """Cheapest bid scores 10000; others score lowest/bid, half-up."""
    if isinstance(bid_price_cents, bool) or not isinstance(bid_price_cents, int):
        raise ValidationError("bid_price_cents must be an integer")
    if bid_price_cents <= 0:
        raise ValidationError("bid_price_cents must be positive to score")
    if isinstance(lowest_price_cents, bool) or not isinstance(lowest_price_cents, int):
        raise ValidationError("lowest_price_cents must be an integer")
    if lowest_price_cents <= 0:
        raise ValidationError("lowest_price_cents must be positive to score")
    if lowest_price_cents > bid_price_cents:
        raise ValidationError("lowest_price_cents cannot exceed the bid price")
    return min(BP_WHOLE, div_half_up(lowest_price_cents * BP_WHOLE, bid_price_cents))


def weighted_score_bp(
    price_bp: int,
    quality_bp: int,
    service_bp: int,
    weights: tuple[int, int, int],
) -> int:
    """Weighted bid score in basis points, rounded half-up once."""
    price_weight, quality_weight, service_weight = validate_weights(*weights)
    total = (
        require_percent_bp("price_bp", price_bp) * price_weight
        + require_percent_bp("quality_bp", quality_bp) * quality_weight
        + require_percent_bp("service_bp", service_bp) * service_weight
    )
    return div_half_up(total, BP_WHOLE)


def indexed_price_cents(
    old_price_cents: int, movement_bp: int, *, cap_bp: int, floor_bp: int
) -> tuple[int, int]:
    """Movement clamped to the asymmetric cap/floor collar, applied.

    Returns ``(applied_movement_bp, new_price_cents)``, half-up.
    """
    _require_non_negative("old_price_cents", old_price_cents)
    if isinstance(movement_bp, bool) or not isinstance(movement_bp, int):
        raise ValidationError("movement_bp must be an integer")
    require_percent_bp("cap_bp", cap_bp)
    require_percent_bp("floor_bp", floor_bp)
    applied = max(-floor_bp, min(cap_bp, movement_bp))
    new_price = div_half_up(old_price_cents * (BP_WHOLE + applied), BP_WHOLE)
    return applied, new_price


@dataclass(frozen=True)
class CreditBreakdown:
    """Itemised service credit for one missed milestone, in cents."""

    milestone_value_cents: int
    shortfall_kg: int
    shortfall_cents: int
    late_cents: int
    amount_cents: int
    kind: str


def service_credit_cents(
    *,
    target_kg: int,
    achieved_kg: int,
    price_cents_per_tonne: int,
    credit_rate_bp: int,
    days_late: int,
    late_rate_bp_per_day: int,
) -> CreditBreakdown:
    """Exact credit for a short and/or late milestone.

    Shortfall: ``credit_rate_bp`` of the undelivered value. Late:
    ``late_rate_bp_per_day`` per day (capped at 10000 bp) of the
    milestone value. The total never exceeds that value.
    """
    _require_non_negative("target_kg", target_kg)
    _require_non_negative("achieved_kg", achieved_kg)
    _require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    _require_non_negative("days_late", days_late)
    require_percent_bp("credit_rate_bp", credit_rate_bp)
    require_percent_bp("late_rate_bp_per_day", late_rate_bp_per_day)
    value = kg_value_cents(target_kg, price_cents_per_tonne)
    shortfall_kg = max(0, target_kg - achieved_kg)
    shortfall_basis = kg_value_cents(shortfall_kg, price_cents_per_tonne)
    shortfall = bp_share_cents(shortfall_basis, credit_rate_bp)
    late_rate = min(BP_WHOLE, days_late * late_rate_bp_per_day)
    late = bp_share_cents(value, late_rate)
    if shortfall > 0 and late > 0:
        kind = "shortfall_and_late"
    elif shortfall > 0:
        kind = "shortfall"
    elif late > 0:
        kind = "late"
    else:
        kind = "other"
    return CreditBreakdown(
        milestone_value_cents=value,
        shortfall_kg=shortfall_kg,
        shortfall_cents=shortfall,
        late_cents=late,
        amount_cents=min(value, shortfall + late),
        kind=kind,
    )


def fulfilment_bp(delivered_kg: int, committed_kg: int) -> int:
    """Delivered share of a commitment in bp, floored, never overstated."""
    return ratio_bp(delivered_kg, committed_kg)
