"""Timber pricing: gram value, deductions, biomass, targets."""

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
# Dry wood carries about eighteen megajoules per kilogram of
# combustible fibre; ash is the share that will not burn.
MJ_PER_KG_DRY_WOOD = 18


def require_bp(name: str, value: int) -> int:
    """Validate a basis-point value for operations and reports."""
    require_non_negative(name, value)
    if value > 10000:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def gram_value_cents(grams: int, cents_per_tonne: int) -> int:
    """Value of a gram weight at a per-tonne price, half up."""
    require_non_negative("grams", grams)
    require_non_negative("cents_per_tonne", cents_per_tonne)
    return div_half_up(grams * cents_per_tonne, GRAMS_PER_TONNE)


def contamination_deduction_cents(
    gross_cents: int, contamination_bp: int, allowance_bp: int
) -> int:
    """Deduction for contamination past the source allowance.

    The excess share of the gross value is deducted, capped at
    half the gross so a dirty shipment is cheap, not free.
    Within the allowance the deduction is exactly zero.
    """
    require_bp("contamination_bp", contamination_bp)
    require_bp("allowance_bp", allowance_bp)
    excess = max(contamination_bp - allowance_bp, 0)
    return bp_share_cents(gross_cents, min(excess, DEDUCTION_CAP_BP))


def biomass_energy_mj(dry_g: int, ash_bp: int = 0) -> int:
    """Energy value of dry chip in megajoules, half up once.

    Only the combustible share burns: ash is deducted from the
    dry weight first, then the remainder earns eighteen
    megajoules per kilogram in a single division, so a dirty
    load is never credited for its soil and metal.
    """
    require_non_negative("dry_g", dry_g)
    require_bp("ash_bp", ash_bp)
    return div_half_up(dry_g * (10000 - ash_bp) * MJ_PER_KG_DRY_WOOD, 10000 * 1000)


def energy_value_cents(energy_mj: int, cents_per_gj: int) -> int:
    """Value of an energy quantity at a per-gigajoule price."""
    require_non_negative("energy_mj", energy_mj)
    require_non_negative("cents_per_gj", cents_per_gj)
    return div_half_up(energy_mj * cents_per_gj, 1000)


def target_attainment_bp(achieved_g: int, target_g: int) -> int:
    """Achieved share of a timber target in bp, floored.

    Attainment may pass 10000 when the plant beats its target;
    flooring means a period is never reported further along
    than the weighed lots prove.
    """
    require_non_negative("achieved_g", achieved_g)
    require_positive("target_g", target_g)
    return ratio_bp(achieved_g, target_g)


def target_standing(attainment_bp: int) -> str:
    """Standing of a target from its attainment share."""
    require_non_negative("attainment_bp", attainment_bp)
    if attainment_bp >= 10000:
        return "met"
    if attainment_bp >= 8000:
        return "on_track"
    if attainment_bp >= 5000:
        return "behind"
    return "at_risk"


def dry_fibre_rate_bp(dry_g: int, net_g: int) -> int:
    """Dry fibre share of a wet weight in bp, floored."""
    require_non_negative("dry_g", dry_g)
    require_non_negative("net_g", net_g)
    if dry_g > net_g:
        raise ValidationError("dry_g cannot exceed net_g")
    return ratio_bp(dry_g, net_g)
