"""Timber rules: grade bands, moisture, chip yield, pricing.

Pure exact arithmetic only: weights are integer grams, money
integer cents and shares integer basis points, and every
rounding goes through the money helpers exactly once. Wood is
traded on dry fibre, so a wet lot is corrected to its dry
weight and then to the weight it would carry at the source
target moisture before any price is applied. Transactional
operations live in :mod:`sortmark.timber_ops`; reports live
in :mod:`sortmark.timber_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import (
    bp_share_cents,
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
)

GRAMS_PER_TONNE = 1_000_000
DEDUCTION_CAP_BP = 5000
MARGINAL_NUMERATOR = 4
MARGINAL_DENOMINATOR = 5
# Dry wood carries about eighteen megajoules per kilogram of
# combustible fibre; ash is the share that will not burn.
MJ_PER_KG_DRY_WOOD = 18
PAINTED_THRESHOLD_BP = 100
TREATED_THRESHOLD_BP = 100
GRADE_BAND_RANK = {"clean": 0, "painted": 1, "treated": 2}


def require_bp(name: str, value: int) -> int:
    """Validate a basis-point value for operations and reports."""
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def net_weight_g(gross_g: int, tare_g: int) -> int:
    """Net lot weight from gross less tare; tare cannot win."""
    require_positive("gross_g", gross_g)
    require_non_negative("tare_g", tare_g)
    if tare_g >= gross_g:
        raise ValidationError("tare_g must be less than gross_g")
    return gross_g - tare_g


def dry_weight_g(net_g: int, moisture_bp: int) -> int:
    """Dry wood weight in a wet weight, rounded half up once.

    Moisture is the water share of the wet weight, so dry
    fibre is the complementary share. A lot at twenty percent
    moisture carries eight dry grams in every ten weighed.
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
    the share means a borderline lot is never reported wetter
    than the sample proved.
    """
    require_positive("sample_wet_g", sample_wet_g)
    require_non_negative("sample_dry_g", sample_dry_g)
    if sample_dry_g > sample_wet_g:
        raise ValidationError("sample_dry_g cannot exceed sample_wet_g")
    return ratio_bp(sample_wet_g - sample_dry_g, sample_wet_g)


def contamination_bp_from_sample(sample_wet_g: int, contaminant_g: int) -> int:
    """Contaminant share of a picked sample in bp, floored."""
    require_positive("sample_wet_g", sample_wet_g)
    require_non_negative("contaminant_g", contaminant_g)
    if contaminant_g > sample_wet_g:
        raise ValidationError("contaminant_g cannot exceed sample_wet_g")
    return ratio_bp(contaminant_g, sample_wet_g)


def moisture_excess_bp(moisture_bp: int, limit_bp: int) -> int:
    """Moisture past a limit in basis points, else zero."""
    require_bp("moisture_bp", moisture_bp)
    require_bp("limit_bp", limit_bp)
    return max(moisture_bp - limit_bp, 0)


def timber_grade_band(paint_bp: int, treatment_bp: int) -> str:
    """Grade band of a lot from its paint and treatment shares.

    Clean wood is untreated and unpainted and can go anywhere;
    painted wood is barred from mulch and animal bedding;
    treated wood carries preservative and is biomass or
    disposal only. Treatment outranks paint whatever the
    shares, because the preservative decides the route.
    """
    require_bp("paint_bp", paint_bp)
    require_bp("treatment_bp", treatment_bp)
    if treatment_bp > TREATED_THRESHOLD_BP:
        return "treated"
    if paint_bp > PAINTED_THRESHOLD_BP:
        return "painted"
    return "clean"


def grade_band_rank(band: str) -> int:
    """Rank of a grade band; clean lowest, treated highest."""
    if band not in GRADE_BAND_RANK:
        raise ValidationError(f"unknown grade band {band}")
    return GRADE_BAND_RANK[band]


def grade_band_allowed(band: str, max_band: str) -> bool:
    """Whether a lot band fits a source maximum grade band."""
    return grade_band_rank(band) <= grade_band_rank(max_band)
