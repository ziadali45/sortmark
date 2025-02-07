"""Plastics rules: bale grading, sampling, wash, flake, pellets.

Checks and writes share one transaction so a bale cannot be
washed twice, flake cannot be extruded past what was made,
and a pellet lot is priced by the resin that was active when
it was produced. Weights are integer kilograms (samples
integer grams), money integer cents and shares integer basis
points; every division rounds half up exactly once through
the shared money helpers, and reported yields floor so
recovery is never overstated. Reports live in
:mod:`sortmark.plastics_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import (
    BP_WHOLE,
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
)
from sortmark.validation import require_percent_bp

BALE_GRADE_SHARES_BP = {
    "premium": BP_WHOLE,
    "standard": 9000,
    "downgrade": 7000,
    "reject": 0,
}
"""Share of resin bale price each contamination grade earns."""


def net_kg_after_contamination(gross_kg: int, contamination_bp: int) -> int:
    """Usable kilograms once contamination is taken out.

    Rounding is half up, once, at the bale: 1,001 kg at
    333 bp contamination leaves 968 kg, not a floored 967.
    """
    require_non_negative("gross_kg", gross_kg)
    require_percent_bp("contamination_bp", contamination_bp)
    return div_half_up(gross_kg * (BP_WHOLE - contamination_bp), BP_WHOLE)


def contamination_kg(gross_kg: int, contamination_bp: int) -> int:
    """Kilograms rejected as contamination from a gross bale."""
    require_non_negative("gross_kg", gross_kg)
    return gross_kg - net_kg_after_contamination(gross_kg, contamination_bp)


def over_contamination_limit(contamination_bp: int, limit_bp: int) -> bool:
    """Whether contamination passes a resin limit; at limit passes."""
    require_percent_bp("contamination_bp", contamination_bp)
    require_percent_bp("limit_bp", limit_bp)
    return contamination_bp > limit_bp


def bale_grade_for_contamination(contamination_bp: int) -> str:
    """Bale grade from contamination in basis points.

    Clean bales at 300 bp or under are premium, sound ones
    to 800 bp standard, dirty but workable ones to 1500 bp
    downgrade, and anything dirtier is reject grade. Band
    edges belong to the better grade: exactly 800 bp is
    still standard.
    """
    require_percent_bp("contamination_bp", contamination_bp)
    if contamination_bp <= 300:
        return "premium"
    if contamination_bp <= 800:
        return "standard"
    if contamination_bp <= 1500:
        return "downgrade"
    return "reject"


def bale_grade_share_bp(bale_grade: str) -> int:
    """Share of resin bale price a grade earns, in bp."""
    share = BALE_GRADE_SHARES_BP.get(bale_grade)
    if share is None:
        raise ValidationError(f"unknown bale grade {bale_grade}")
    return share


def bale_value_cents(net_kg: int, price_cents_per_kg: int, bale_grade: str) -> int:
    """Bale value at resin price and grade share, half up once.

    The share applies to the whole bale value in one
    rounding: 920 kg at 35 cents and the standard 9000 bp
    share is 28,980 cents, not a per-kilogram rounding.
    """
    require_non_negative("net_kg", net_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    share_bp = bale_grade_share_bp(bale_grade)
    return div_half_up(net_kg * price_cents_per_kg * share_bp, BP_WHOLE)


def effective_bale_price_cents_per_kg(price_cents_per_kg: int, bale_grade: str) -> int:
    """Resin bale price after the grade share, rounded half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(price_cents_per_kg * bale_grade_share_bp(bale_grade), BP_WHOLE)


def sample_contamination_bp(sample_grams: int, contaminant_grams: int) -> int:
    """Contaminant share of a gram sample in bp, floored.

    Flooring keeps a borderline sample honest: 37 g of
    contaminant in a 1,000 g sample is 370 bp exactly, and
    1 g in 3 g reports 3333 bp, never a rounded-up 3334.
    """
    require_positive("sample_grams", sample_grams)
    require_non_negative("contaminant_grams", contaminant_grams)
    if contaminant_grams > sample_grams:
        raise ValidationError("contaminant_grams cannot exceed sample_grams")
    return ratio_bp(contaminant_grams, sample_grams)


def sample_verdict(contamination_bp: int, limit_bp: int) -> str:
    """Sample verdict against a resin contamination limit.

    At or under the limit passes, within 500 bp past it is
    marginal (washable at a discount), and beyond that the
    bale fails sampling outright.
    """
    require_percent_bp("contamination_bp", contamination_bp)
    require_percent_bp("limit_bp", limit_bp)
    if contamination_bp <= limit_bp:
        return "pass"
    if contamination_bp <= limit_bp + 500:
        return "marginal"
    return "fail"
