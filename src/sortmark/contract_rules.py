"""Pure contract rules: tender scoring, indexation, credits.

Every figure is exact integer arithmetic, rounded half-up
once. Tender, contract and amendment operations live in
:mod:`sortmark.contracts`, which re-exports these names.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, div_half_up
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
