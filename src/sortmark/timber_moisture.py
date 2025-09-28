"""Timber moisture and weight correction rules.

Split from :mod:`sortmark.timber`, which re-exports these
names. Wood is traded on dry fibre, so a wet lot is
corrected to its dry weight and then to the weight it
would carry at the source target moisture before any
price is applied.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.timber_pricing import require_bp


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
