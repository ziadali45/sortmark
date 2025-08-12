"""RDF commercial rules: shipment netting and target bonuses."""

from __future__ import annotations

from sortmark.money import div_half_up, require_non_negative, require_positive
from sortmark.validation import require_percent_bp as _require_bp


def shipment_handling_cents(value_cents: int, handling_bp: int) -> int:
    """Handling charge on a shipment's gross value, half-up."""
    require_non_negative("value_cents", value_cents)
    _require_bp("handling_bp", handling_bp)
    return div_half_up(value_cents * handling_bp, 10000)


def shipment_net_cents(value_cents: int, freight_cents: int, handling_bp: int) -> int:
    """Net shipment value after freight and handling, in cents.

    A shipment whose costs eat the whole value nets negative
    and is refused at dispatch rather than clamped to zero.
    """
    require_non_negative("value_cents", value_cents)
    require_non_negative("freight_cents", freight_cents)
    handling = shipment_handling_cents(value_cents, handling_bp)
    return value_cents - freight_cents - handling


def shipment_value_per_kg_cents(value_cents: int, grams: int) -> int:
    """Gross value per kilogram of a shipment, rounded half-up."""
    require_non_negative("value_cents", value_cents)
    require_positive("grams", grams)
    return div_half_up(value_cents * 1000, grams)


def grams_per_bale(grams: int, bales: int) -> int:
    """Mean grams per bale, rounded half-up; bales must exist."""
    require_non_negative("grams", grams)
    require_positive("bales", bales)
    return div_half_up(grams, bales)


def target_attainment_bp(achieved_grams: int, target_grams: int) -> int:
    """Achieved share of a production target in basis points.

    Over-achievement is reported above ten thousand rather
    than clamped, so a bonus can be priced on the excess.
    """
    require_non_negative("achieved_grams", achieved_grams)
    require_positive("target_grams", target_grams)
    return div_half_up(achieved_grams * 10000, target_grams)


def target_verdict(attainment_bp: int) -> str:
    """Standing of a target from its attainment share."""
    require_non_negative("attainment_bp", attainment_bp)
    if attainment_bp >= 10000:
        return "met"
    if attainment_bp >= 9000:
        return "near"
    return "behind"


def target_remaining_grams(achieved_grams: int, target_grams: int) -> int:
    """Grams still to produce; zero once the target is met."""
    require_non_negative("achieved_grams", achieved_grams)
    require_non_negative("target_grams", target_grams)
    return max(0, target_grams - achieved_grams)


def target_bonus_cents(achieved_grams: int, target_grams: int, bonus_cents_per_kg: int) -> int:
    """Bonus on grams produced beyond target, in cents.

    Only the excess over target earns the per-kilogram
    bonus; a missed target earns nothing, never a penalty.
    """
    require_non_negative("achieved_grams", achieved_grams)
    require_non_negative("target_grams", target_grams)
    require_non_negative("bonus_cents_per_kg", bonus_cents_per_kg)
    excess = max(0, achieved_grams - target_grams)
    return div_half_up(excess * bonus_cents_per_kg, 1000)
