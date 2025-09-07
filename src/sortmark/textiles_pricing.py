"""Textile pricing: rag yield, bale purity bands, targets."""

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


def rag_waste_kg(input_kg: int, output_kg: int) -> int:
    """Cutting waste from a rag order; output past input refused."""
    require_non_negative("input_kg", input_kg)
    require_non_negative("output_kg", output_kg)
    if output_kg > input_kg:
        raise ValidationError("output_kg cannot exceed input_kg")
    return input_kg - output_kg


def rag_yield_bp(input_kg: int, output_kg: int) -> int:
    """Cut rag share of order input in bp, floored."""
    require_positive("input_kg", input_kg)
    rag_waste_kg(input_kg, output_kg)
    return ratio_bp(output_kg, input_kg)


def rag_value_cents(output_kg: int, price_cents_per_kg: int) -> int:
    """Value of cut rags at the order price per kilogram."""
    require_non_negative("output_kg", output_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return output_kg * price_cents_per_kg


def bale_purity_band_bp(purity_bp: int) -> int:
    """Share of grade price a bale earns at its purity.

    Clean fibre at 9500 bp or better earns the full grade
    price, 8500 bp or better nine tenths, and anything
    dirtier three quarters, so contamination is priced into
    the bale rather than argued over at dispatch.
    """
    require_percent_bp("purity_bp", purity_bp)
    if purity_bp >= 9500:
        return BP_WHOLE
    if purity_bp >= 8500:
        return 9000
    return 7500


def bale_value_cents(weight_kg: int, price_cents_per_kg: int, purity_bp: int) -> int:
    """Bale value at grade price and purity band, half up once.

    The band share applies to the whole bale value in one
    rounding: 333 kg at 41 cents and the 9000 bp band is
    12,288 cents, not a per-kilogram rounding repeated.
    """
    require_non_negative("weight_kg", weight_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    band_bp = bale_purity_band_bp(purity_bp)
    return div_half_up(weight_kg * price_cents_per_kg * band_bp, BP_WHOLE)


def effective_price_cents_per_kg(price_cents_per_kg: int, purity_bp: int) -> int:
    """Grade price after the purity band, rounded half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(price_cents_per_kg * bale_purity_band_bp(purity_bp), BP_WHOLE)


def target_attainment_bp(current_kg: int, target_kg: int) -> int:
    """Recovered share of a textile target in bp, floored.

    Uncapped: passing the target reports above 10000, so
    standing is readable from the one number.
    """
    require_non_negative("current_kg", current_kg)
    require_positive("target_kg", target_kg)
    return ratio_bp(current_kg, target_kg)


def target_shortfall_kg(current_kg: int, target_kg: int) -> int:
    """Kilograms still to recover; zero once the target is met."""
    require_non_negative("current_kg", current_kg)
    require_non_negative("target_kg", target_kg)
    return max(target_kg - current_kg, 0)


def target_standing(current_kg: int, target_kg: int) -> str:
    """Target standing: met, on_track, behind or not_started."""
    attainment = target_attainment_bp(current_kg, target_kg)
    if current_kg >= target_kg:
        return "met"
    if current_kg == 0:
        return "not_started"
    if attainment >= 5000:
        return "on_track"
    return "behind"


def weekly_rate_kg(period_kg: int, period_days: int) -> int:
    """A period recovery scaled to a seven-day week, half up."""
    require_non_negative("period_kg", period_kg)
    require_positive("period_days", period_days)
    return div_half_up(period_kg * 7, period_days)


def recovered_kg(reuse_kg: int, rag_kg: int, fibre_kg: int) -> int:
    """Kilograms a sorting run recovered across its three outputs."""
    require_non_negative("reuse_kg", reuse_kg)
    require_non_negative("rag_kg", rag_kg)
    require_non_negative("fibre_kg", fibre_kg)
    return reuse_kg + rag_kg + fibre_kg


def sorting_residue_kg(input_kg: int, reuse_kg: int, rag_kg: int, fibre_kg: int) -> int:
    """Unrecovered remainder of a sorting run.

    Outputs past the input are refused rather than reported
    as negative residue, so a run can never recover more
    than the lot that fed it.
    """
    require_non_negative("input_kg", input_kg)
    recovered = recovered_kg(reuse_kg, rag_kg, fibre_kg)
    if recovered > input_kg:
        raise ValidationError("sorting outputs cannot exceed input_kg")
    return input_kg - recovered


def sorting_yield_bp(input_kg: int, reuse_kg: int, rag_kg: int, fibre_kg: int) -> int:
    """Recovered share of sorting input in bp, floored."""
    require_positive("input_kg", input_kg)
    sorting_residue_kg(input_kg, reuse_kg, rag_kg, fibre_kg)
    return ratio_bp(recovered_kg(reuse_kg, rag_kg, fibre_kg), input_kg)


def output_share_bp(output_kg: int, input_kg: int) -> int:
    """One sorting output as a floored bp share of input."""
    require_non_negative("output_kg", output_kg)
    require_positive("input_kg", input_kg)
    if output_kg > input_kg:
        raise ValidationError("output_kg cannot exceed input_kg")
    return ratio_bp(output_kg, input_kg)


def throughput_kg_per_hour(input_kg: int, minutes: int) -> int:
    """Sorting line throughput in kilograms per hour, half up."""
    require_non_negative("input_kg", input_kg)
    require_positive("minutes", minutes)
    return div_half_up(input_kg * 60, minutes)
