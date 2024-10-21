"""Textile recovery rules: composition, grading, pricing, targets.

Checks and writes share one transaction so a lot cannot be
sorted twice, a bale cannot be pressed from a retired grade,
and a rag order cannot complete past its input. Weights are
integer kilograms, money integer cents and shares integer
basis points; every division rounds half up exactly once
through the shared money helpers, and reported yields floor so
recovery is never overstated. Reports live in
:mod:`sortmark.textiles_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import (
    BP_WHOLE,
    div_half_up,
    require_non_negative,
    require_positive,
)
from sortmark.validation import require_percent_bp

REUSE_PRICES_CENTS_PER_KG = {
    "premium": 180,
    "standard": 95,
    "export": 45,
    "downgrade": 12,
}
"""Wear-band price per kilogram of graded garments, in cents."""


def composition_total_bp(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> int:
    """Declared fibre composition summed in basis points."""
    require_percent_bp("cotton_bp", cotton_bp)
    require_percent_bp("polyester_bp", polyester_bp)
    require_percent_bp("wool_bp", wool_bp)
    require_percent_bp("other_bp", other_bp)
    return cotton_bp + polyester_bp + wool_bp + other_bp


def require_composition(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> int:
    """Refuse a composition that does not sum to the whole lot.

    The four shares describe every kilogram received, so a
    total short of or past 10000 basis points means fibre was
    lost or double-counted at the gate and the lot cannot be
    priced or sorted against a blend that does not exist.
    """
    total = composition_total_bp(cotton_bp, polyester_bp, wool_bp, other_bp)
    if total != BP_WHOLE:
        raise ValidationError(f"fibre composition must sum to 10000 bp, got {total}")
    return total


def dominant_fibre(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> str:
    """Largest declared fibre; ties resolve in declaration order."""
    require_composition(cotton_bp, polyester_bp, wool_bp, other_bp)
    shares = (
        ("cotton", cotton_bp),
        ("polyester", polyester_bp),
        ("wool", wool_bp),
        ("other", other_bp),
    )
    return max(shares, key=lambda item: item[1])[0]


def fibre_kg(net_kg: int, share_bp: int) -> int:
    """Kilograms of one fibre in a net lot, rounded half up."""
    require_non_negative("net_kg", net_kg)
    require_percent_bp("share_bp", share_bp)
    return div_half_up(net_kg * share_bp, BP_WHOLE)


def net_kg_after_contamination(gross_kg: int, contamination_bp: int) -> int:
    """Sortable kilograms once contamination is taken out.

    Rounding is half up, once, at the lot: 1,001 kg at 333 bp
    contamination leaves 968 kg, not a floored 967.
    """
    require_non_negative("gross_kg", gross_kg)
    require_percent_bp("contamination_bp", contamination_bp)
    return div_half_up(gross_kg * (BP_WHOLE - contamination_bp), BP_WHOLE)


def contamination_kg(gross_kg: int, contamination_bp: int) -> int:
    """Kilograms rejected as contamination from a gross lot."""
    require_non_negative("gross_kg", gross_kg)
    return gross_kg - net_kg_after_contamination(gross_kg, contamination_bp)


def over_contamination_limit(contamination_bp: int, limit_bp: int) -> bool:
    """Whether contamination passes a source limit; at limit passes."""
    require_percent_bp("contamination_bp", contamination_bp)
    require_percent_bp("limit_bp", limit_bp)
    return contamination_bp > limit_bp


def reuse_grade_for_wear(wear_score_bp: int) -> str:
    """Reuse grade from a wear score in basis points.

    Lightly worn garments sell as premium, sound ones as
    standard, tired but wearable ones for export, and the
    rest downgrade to rag feedstock. Band edges belong to
    the better grade: exactly 2000 bp is still premium.
    """
    require_percent_bp("wear_score_bp", wear_score_bp)
    if wear_score_bp <= 2000:
        return "premium"
    if wear_score_bp <= 4500:
        return "standard"
    if wear_score_bp <= 7000:
        return "export"
    return "downgrade"


def reuse_price_cents_per_kg(reuse_grade: str) -> int:
    """Price per kilogram for a reuse grade, in cents."""
    price = REUSE_PRICES_CENTS_PER_KG.get(reuse_grade)
    if price is None:
        raise ValidationError(f"unknown reuse grade {reuse_grade}")
    return price


def garment_batch_value_cents(weight_kg: int, reuse_grade: str) -> int:
    """Value of a graded garment batch at its band price."""
    require_non_negative("weight_kg", weight_kg)
    return weight_kg * reuse_price_cents_per_kg(reuse_grade)


def average_item_grams(weight_kg: int, item_count: int) -> int:
    """Mean garment weight in grams, rounded half up."""
    require_non_negative("weight_kg", weight_kg)
    require_positive("item_count", item_count)
    return div_half_up(weight_kg * 1000, item_count)


def value_per_item_cents(total_cents: int, item_count: int) -> int:
    """Batch value spread over its garments, rounded half up."""
    require_non_negative("total_cents", total_cents)
    require_positive("item_count", item_count)
    return div_half_up(total_cents, item_count)
