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
    ratio_bp,
    require_non_negative,
    require_positive,
)
from sortmark.timber_moisture import contamination_bp_from_sample as contamination_bp_from_sample
from sortmark.timber_moisture import corrected_weight_g as corrected_weight_g
from sortmark.timber_moisture import dry_weight_g as dry_weight_g
from sortmark.timber_moisture import moisture_bp_from_sample as moisture_bp_from_sample
from sortmark.timber_moisture import moisture_excess_bp as moisture_excess_bp
from sortmark.timber_moisture import net_weight_g as net_weight_g
from sortmark.timber_moisture import water_weight_g as water_weight_g
from sortmark.timber_pricing import DEDUCTION_CAP_BP as DEDUCTION_CAP_BP
from sortmark.timber_pricing import GRAMS_PER_TONNE as GRAMS_PER_TONNE
from sortmark.timber_pricing import MJ_PER_KG_DRY_WOOD as MJ_PER_KG_DRY_WOOD
from sortmark.timber_pricing import biomass_energy_mj as biomass_energy_mj
from sortmark.timber_pricing import contamination_deduction_cents as contamination_deduction_cents
from sortmark.timber_pricing import dry_fibre_rate_bp as dry_fibre_rate_bp
from sortmark.timber_pricing import energy_value_cents as energy_value_cents
from sortmark.timber_pricing import gram_value_cents as gram_value_cents
from sortmark.timber_pricing import require_bp as require_bp
from sortmark.timber_pricing import target_attainment_bp as target_attainment_bp
from sortmark.timber_pricing import target_standing as target_standing

MARGINAL_NUMERATOR = 4
MARGINAL_DENOMINATOR = 5
PAINTED_THRESHOLD_BP = 100
TREATED_THRESHOLD_BP = 100
GRADE_BAND_RANK = {"clean": 0, "painted": 1, "treated": 2}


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


def _at_marginal(value_bp: int, limit_bp: int) -> bool:
    return limit_bp > 0 and value_bp * MARGINAL_DENOMINATOR >= limit_bp * MARGINAL_NUMERATOR


def lot_verdict(
    moisture_bp: int,
    contamination_bp: int,
    moisture_limit_bp: int,
    contamination_limit_bp: int,
) -> str:
    """Gate verdict for a lot against its source limits.

    Rejected is any measure past its limit: contamination is
    metal, plastic and soil that damages the chipper, and
    excess moisture is water bought at fibre prices. Marginal
    is a pass at or beyond eighty percent of a limit, visible
    before the next load fails.
    """
    require_bp("moisture_bp", moisture_bp)
    require_bp("contamination_bp", contamination_bp)
    require_bp("moisture_limit_bp", moisture_limit_bp)
    require_bp("contamination_limit_bp", contamination_limit_bp)
    if moisture_bp > moisture_limit_bp:
        return "rejected"
    if contamination_bp > contamination_limit_bp:
        return "rejected"
    if _at_marginal(moisture_bp, moisture_limit_bp):
        return "marginal"
    if _at_marginal(contamination_bp, contamination_limit_bp):
        return "marginal"
    return "accepted"


def chip_yield_bp(chip_g: int, input_g: int) -> int:
    """Accepted chip share of chipping input in bp, floored."""
    require_non_negative("chip_g", chip_g)
    require_non_negative("input_g", input_g)
    if chip_g > input_g:
        raise ValidationError("chip_g cannot exceed input_g")
    return ratio_bp(chip_g, input_g)


def mulch_yield_bp(mulch_g: int, input_g: int) -> int:
    """Mulch share of chipping input in bp, floored."""
    require_non_negative("mulch_g", mulch_g)
    require_non_negative("input_g", input_g)
    if mulch_g > input_g:
        raise ValidationError("mulch_g cannot exceed input_g")
    return ratio_bp(mulch_g, input_g)


def chip_loss_bp(fines_g: int, loss_g: int, input_g: int) -> int:
    """Fines plus process loss share of input, floored."""
    require_non_negative("fines_g", fines_g)
    require_non_negative("loss_g", loss_g)
    require_non_negative("input_g", input_g)
    if fines_g + loss_g > input_g:
        raise ValidationError("fines_g plus loss_g cannot exceed input_g")
    return ratio_bp(fines_g + loss_g, input_g)


def validate_chip_balance(
    input_g: int, chip_g: int, mulch_g: int, fines_g: int, loss_g: int
) -> int:
    """Refuse a chip run whose outputs do not sum to input."""
    require_positive("input_g", input_g)
    require_non_negative("chip_g", chip_g)
    require_non_negative("mulch_g", mulch_g)
    require_non_negative("fines_g", fines_g)
    require_non_negative("loss_g", loss_g)
    total = chip_g + mulch_g + fines_g + loss_g
    if total != input_g:
        raise ValidationError(f"chip outputs must sum to input_g {input_g}, got {total}")
    return total


def ash_standing(ash_bp: int) -> str:
    """Chip lot standing from its measured ash share."""
    require_bp("ash_bp", ash_bp)
    if ash_bp <= 100:
        return "clean"
    if ash_bp <= 300:
        return "standard"
    if ash_bp <= 600:
        return "dirty"
    return "reject"


def lot_headroom_g(capacity_g: int, stock_g: int) -> int:
    """Stock lot capacity still free, in grams."""
    require_positive("capacity_g", capacity_g)
    require_non_negative("stock_g", stock_g)
    if stock_g > capacity_g:
        raise ValidationError("stock_g cannot exceed capacity_g")
    return capacity_g - stock_g


def lot_fill_bp(capacity_g: int, stock_g: int) -> int:
    """Filled share of a stock lot in basis points, floored."""
    lot_headroom_g(capacity_g, stock_g)
    return ratio_bp(stock_g, capacity_g)


def lot_standing(capacity_g: int, stock_g: int) -> str:
    """Stock lot standing: empty, filling, near_full or full."""
    fill = lot_fill_bp(capacity_g, stock_g)
    if stock_g == 0:
        return "empty"
    if stock_g == capacity_g:
        return "full"
    if fill >= 9000:
        return "near_full"
    return "filling"


def stock_after_g(stock_g: int, in_g: int, out_g: int) -> int:
    """Stock after a movement; never negative."""
    require_non_negative("stock_g", stock_g)
    require_non_negative("in_g", in_g)
    require_non_negative("out_g", out_g)
    result = stock_g + in_g - out_g
    if result < 0:
        raise ValidationError(f"stock would go negative: {stock_g} + {in_g} - {out_g}")
    return result


def price_timber_shipment(
    net_g: int,
    moisture_bp: int,
    target_moisture_bp: int,
    price_cents_per_tonne: int,
    contamination_bp: int = 0,
    allowance_bp: int = 0,
    haul_cents: int = 0,
) -> dict[str, int]:
    """Price one timber shipment into exact cent components.

    The billable weight is the net weight corrected to the
    source target moisture, so price follows dry fibre rather
    than water. Gross value rounds half up once from the
    per-tonne price; the contamination deduction rounds once
    on that gross. Net is gross less deduction less haul, and
    a haul larger than the value left is refused rather than
    storing a negative shipment.
    """
    require_positive("net_g", net_g)
    require_non_negative("haul_cents", haul_cents)
    billable_g = corrected_weight_g(net_g, moisture_bp, target_moisture_bp)
    gross = gram_value_cents(billable_g, price_cents_per_tonne)
    deduction = contamination_deduction_cents(gross, contamination_bp, allowance_bp)
    net = gross - deduction - haul_cents
    if net < 0:
        raise ValidationError("haul_cents exceeds shipment value after deduction")
    return {
        "billable_g": billable_g,
        "dry_g": dry_weight_g(net_g, moisture_bp),
        "gross_cents": gross,
        "deduction_cents": deduction,
        "haul_cents": haul_cents,
        "net_cents": net,
    }


def price_mulch_sale(
    net_g: int,
    moisture_bp: int,
    target_moisture_bp: int,
    mulch_price_cents_per_tonne: int,
    contamination_bp: int = 0,
    allowance_bp: int = 0,
    haul_cents: int = 0,
) -> dict[str, int]:
    """Price a mulch sale; mulch earns its own per-tonne rate.

    Mulch is sold on appearance and coverage, so its rate sits
    above chip, but the moisture correction and contamination
    deduction are exactly the shipment rules.
    """
    return price_timber_shipment(
        net_g,
        moisture_bp,
        target_moisture_bp,
        mulch_price_cents_per_tonne,
        contamination_bp,
        allowance_bp,
        haul_cents,
    )


def lot_purchase_cents(
    net_g: int, moisture_bp: int, target_moisture_bp: int, price_cents_per_tonne: int
) -> int:
    """What an inbound lot costs at its source base price.

    The supplier is paid for the weight corrected to target
    moisture, exactly as a buyer later pays the plant.
    """
    billable_g = corrected_weight_g(net_g, moisture_bp, target_moisture_bp)
    return gram_value_cents(billable_g, price_cents_per_tonne)
