"""Paper and cardboard rules: moisture, grading, yield, pricing.

Pure exact arithmetic only: weights are integer grams, money
integer cents and shares integer basis points, and every
rounding goes through the money helpers exactly once. Paper is
traded on dry fibre, so a wet bale is corrected to its dry
weight and then to the weight it would carry at the grade
target moisture before any price is applied. Transactional
operations live in :mod:`sortmark.paper_ops`; reports live in
:mod:`sortmark.paper_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import (
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
)

GRAMS_PER_TONNE = 1_000_000
DEDUCTION_CAP_BP = 5000
MARGINAL_NUMERATOR = 4
MARGINAL_DENOMINATOR = 5


def require_bp(name: str, value: int) -> int:
    """Validate a basis-point value for operations and reports."""
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def net_weight_g(gross_g: int, tare_g: int) -> int:
    """Net bale weight from gross less tare; tare cannot win."""
    require_positive("gross_g", gross_g)
    require_non_negative("tare_g", tare_g)
    if tare_g >= gross_g:
        raise ValidationError("tare_g must be less than gross_g")
    return gross_g - tare_g


def dry_weight_g(net_g: int, moisture_bp: int) -> int:
    """Dry fibre weight in a wet weight, rounded half up once.

    Moisture is the water share of the wet weight, so dry fibre
    is the complementary share. A bale at ten percent moisture
    carries nine dry grams in every ten weighed grams.
    """
    require_non_negative("net_g", net_g)
    require_bp("moisture_bp", moisture_bp)
    return div_half_up(net_g * (10000 - moisture_bp), 10000)


def water_weight_g(net_g: int, moisture_bp: int) -> int:
    """Water weight implied by a moisture share, half up once."""
    require_non_negative("net_g", net_g)
    require_bp("moisture_bp", moisture_bp)
    return div_half_up(net_g * moisture_bp, 10000)


def corrected_weight_g(net_g: int, moisture_bp: int, target_moisture_bp: int) -> int:
    """Weight the same dry fibre carries at target moisture.

    This is the billable weight of a shipment: dry fibre is
    preserved exactly and only the water allowance changes, in
    one division, so a wet load is never paid for its rain and
    a dry load is credited up to the target.
    """
    require_non_negative("net_g", net_g)
    require_bp("moisture_bp", moisture_bp)
    require_bp("target_moisture_bp", target_moisture_bp)
    if target_moisture_bp >= 10000:
        raise ValidationError("target_moisture_bp must be less than 10000")
    return div_half_up(net_g * (10000 - moisture_bp), 10000 - target_moisture_bp)


def moisture_bp_from_sample(sample_wet_g: int, sample_dry_g: int) -> int:
    """Moisture share of an oven-dried sample, floored.

    The sample loses exactly its water in the oven; flooring
    the share means a borderline bale is never reported wetter
    than the sample proved.
    """
    require_positive("sample_wet_g", sample_wet_g)
    require_non_negative("sample_dry_g", sample_dry_g)
    if sample_dry_g > sample_wet_g:
        raise ValidationError("sample_dry_g cannot exceed sample_wet_g")
    return ratio_bp(sample_wet_g - sample_dry_g, sample_wet_g)


def moisture_excess_bp(moisture_bp: int, limit_bp: int) -> int:
    """Moisture past a limit in basis points, else zero."""
    require_bp("moisture_bp", moisture_bp)
    require_bp("limit_bp", limit_bp)
    return max(moisture_bp - limit_bp, 0)


def _at_marginal(value_bp: int, limit_bp: int) -> bool:
    return limit_bp > 0 and value_bp * MARGINAL_DENOMINATOR >= limit_bp * MARGINAL_NUMERATOR


def bale_verdict(
    moisture_bp: int,
    prohibitives_bp: int,
    outthrow_bp: int,
    moisture_limit_bp: int,
    prohibitives_limit_bp: int,
    outthrow_limit_bp: int,
) -> str:
    """Gate verdict for a bale against its grade limits.

    Rejected is any measure past its limit: prohibitives are
    material that damages the pulper, outthrows are paper of
    the wrong grade, and excess moisture is water bought at
    fibre prices. Marginal is a pass at or beyond eighty
    percent of a limit, visible before the next load fails.
    """
    require_bp("moisture_bp", moisture_bp)
    require_bp("prohibitives_bp", prohibitives_bp)
    require_bp("outthrow_bp", outthrow_bp)
    require_bp("moisture_limit_bp", moisture_limit_bp)
    require_bp("prohibitives_limit_bp", prohibitives_limit_bp)
    require_bp("outthrow_limit_bp", outthrow_limit_bp)
    if moisture_bp > moisture_limit_bp:
        return "rejected"
    if prohibitives_bp > prohibitives_limit_bp or outthrow_bp > outthrow_limit_bp:
        return "rejected"
    if _at_marginal(moisture_bp, moisture_limit_bp):
        return "marginal"
    if _at_marginal(prohibitives_bp, prohibitives_limit_bp):
        return "marginal"
    if _at_marginal(outthrow_bp, outthrow_limit_bp):
        return "marginal"
    return "accepted"
