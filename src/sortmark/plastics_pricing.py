"""Plastics pricing rules: pellets, shipments and margins.

Weights are integer kilograms, money integer cents and
shares integer basis points; every division rounds half up
exactly once through the shared money helpers. Bale,
sampling, wash and flake rules live in
:mod:`sortmark.plastics`, which re-exports these names.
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


def stage_recovery_bp(output_kg: int, gross_kg: int) -> int:
    """Any stage output as a floored bp share of gross bale kg.

    Uncapped in the shared helper, but a stage cannot report
    more than the bale it came from, so output past gross
    is refused here.
    """
    require_non_negative("output_kg", output_kg)
    require_positive("gross_kg", gross_kg)
    if output_kg > gross_kg:
        raise ValidationError("output_kg cannot exceed gross_kg")
    return ratio_bp(output_kg, gross_kg)


def pellet_purity_band_bp(purity_bp: int) -> int:
    """Share of resin pellet price a lot earns at its purity.

    Clean pellets at 9800 bp or better earn the full resin
    price, 9300 bp or better nine tenths, and anything
    dirtier three quarters, so residual contamination is
    priced into the lot rather than argued over at dispatch.
    """
    require_percent_bp("purity_bp", purity_bp)
    if purity_bp >= 9800:
        return BP_WHOLE
    if purity_bp >= 9300:
        return 9000
    return 7500


def pellet_value_cents(weight_kg: int, price_cents_per_kg: int, purity_bp: int) -> int:
    """Pellet lot value at resin price and purity band, half up.

    The band share applies to the whole lot value in one
    rounding: 333 kg at 85 cents and the 9000 bp band is
    25,475 cents (333 x 85 x 0.9 = 25,474.5, half up).
    """
    require_non_negative("weight_kg", weight_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    band_bp = pellet_purity_band_bp(purity_bp)
    return div_half_up(weight_kg * price_cents_per_kg * band_bp, BP_WHOLE)


def effective_pellet_price_cents_per_kg(price_cents_per_kg: int, purity_bp: int) -> int:
    """Resin pellet price after the purity band, rounded half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(price_cents_per_kg * pellet_purity_band_bp(purity_bp), BP_WHOLE)


def melt_flow_band(melt_flow_tenths: int) -> str:
    """Melt-flow band from an index stored in tenths of g/10min.

    Stiff extrusion grades run under 1.0, general moulding
    grades to 3.0, easy-flow grades to 8.0, and anything
    faster is high-flow. Band edges belong to the slower
    band: exactly 30 tenths is still moulding.
    """
    require_non_negative("melt_flow_tenths", melt_flow_tenths)
    if melt_flow_tenths < 10:
        return "extrusion"
    if melt_flow_tenths <= 30:
        return "moulding"
    if melt_flow_tenths <= 80:
        return "easy_flow"
    return "high_flow"


def shipment_value_cents(weight_kg: int, price_cents_per_kg: int) -> int:
    """Value of a plastic shipment at its agreed price."""
    require_non_negative("weight_kg", weight_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return weight_kg * price_cents_per_kg


def price_cents_per_tonne(price_cents_per_kg: int) -> int:
    """A per-kilogram price restated per tonne, exact."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return price_cents_per_kg * 1000


def value_per_tonne_cents(total_cents: int, weight_kg: int) -> int:
    """Realised value per tonne of a lot, rounded half up."""
    require_non_negative("total_cents", total_cents)
    require_positive("weight_kg", weight_kg)
    return div_half_up(total_cents * 1000, weight_kg)


def margin_cents(sale_cents: int, cost_cents: int) -> int:
    """Sale less cost in cents; negative when a stage loses money."""
    require_non_negative("sale_cents", sale_cents)
    require_non_negative("cost_cents", cost_cents)
    return sale_cents - cost_cents


def margin_bp(sale_cents: int, cost_cents: int) -> int:
    """Margin as floored bp of sale; zero sale reports zero.

    A losing stage reports a negative share through the
    half-up helper rather than the floored ratio, so the
    sign is never rounded away.
    """
    require_non_negative("sale_cents", sale_cents)
    require_non_negative("cost_cents", cost_cents)
    if sale_cents == 0:
        return 0
    return div_half_up((sale_cents - cost_cents) * BP_WHOLE, sale_cents)


def flake_waste_kg(input_kg: int, flake_kg: int, fines_kg: int) -> int:
    """Unrecovered remainder of a flaking batch.

    Flake and fines past the input are refused rather than
    reported as negative waste, so a batch can never yield
    more than the washed bale that fed it.
    """
    require_non_negative("input_kg", input_kg)
    require_non_negative("flake_kg", flake_kg)
    require_non_negative("fines_kg", fines_kg)
    if flake_kg + fines_kg > input_kg:
        raise ValidationError("flake and fines cannot exceed input_kg")
    return input_kg - flake_kg - fines_kg


def flake_yield_bp(input_kg: int, flake_kg: int) -> int:
    """Saleable flake share of batch input in bp, floored."""
    require_positive("input_kg", input_kg)
    require_non_negative("flake_kg", flake_kg)
    if flake_kg > input_kg:
        raise ValidationError("flake_kg cannot exceed input_kg")
    return ratio_bp(flake_kg, input_kg)


def fines_share_bp(input_kg: int, fines_kg: int) -> int:
    """Fines share of batch input in bp, floored."""
    require_positive("input_kg", input_kg)
    require_non_negative("fines_kg", fines_kg)
    if fines_kg > input_kg:
        raise ValidationError("fines_kg cannot exceed input_kg")
    return ratio_bp(fines_kg, input_kg)


def dry_flake_kg(flake_kg: int, moisture_bp: int) -> int:
    """Dry kilograms in a flake batch, rounded half up once."""
    require_non_negative("flake_kg", flake_kg)
    require_percent_bp("moisture_bp", moisture_bp)
    return div_half_up(flake_kg * (BP_WHOLE - moisture_bp), BP_WHOLE)


def flake_value_cents(flake_kg: int, price_cents_per_kg: int) -> int:
    """Value of a flake batch at the resin flake price."""
    require_non_negative("flake_kg", flake_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return flake_kg * price_cents_per_kg


def extrusion_scrap_kg(input_kg: int, pellet_kg: int) -> int:
    """Extrusion scrap; pellets past input refused."""
    require_non_negative("input_kg", input_kg)
    require_non_negative("pellet_kg", pellet_kg)
    if pellet_kg > input_kg:
        raise ValidationError("pellet_kg cannot exceed input_kg")
    return input_kg - pellet_kg


def extrusion_yield_bp(input_kg: int, pellet_kg: int) -> int:
    """Pellet share of extrusion input in bp, floored."""
    require_positive("input_kg", input_kg)
    extrusion_scrap_kg(input_kg, pellet_kg)
    return ratio_bp(pellet_kg, input_kg)
