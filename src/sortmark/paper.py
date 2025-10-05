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
    bp_share_cents,
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
)
from sortmark.paper_moisture import corrected_weight_g as corrected_weight_g
from sortmark.paper_moisture import dry_weight_g as dry_weight_g
from sortmark.paper_moisture import moisture_bp_from_sample as moisture_bp_from_sample
from sortmark.paper_moisture import moisture_excess_bp as moisture_excess_bp
from sortmark.paper_moisture import net_weight_g as net_weight_g
from sortmark.paper_moisture import require_bp as require_bp
from sortmark.paper_moisture import water_weight_g as water_weight_g

GRAMS_PER_TONNE = 1_000_000
DEDUCTION_CAP_BP = 5000
MARGINAL_NUMERATOR = 4
MARGINAL_DENOMINATOR = 5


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


def bale_grade_band(prohibitives_bp: int, outthrow_bp: int) -> str:
    """Quality band of a bale from its contamination measures.

    Premium bales carry almost no prohibitives and little
    outthrow; standard bales pulp without sorting; downgrade
    bales need picking before the pulper; anything dirtier is
    reject material whatever its moisture says.
    """
    require_bp("prohibitives_bp", prohibitives_bp)
    require_bp("outthrow_bp", outthrow_bp)
    if prohibitives_bp <= 25 and outthrow_bp <= 100:
        return "premium"
    if prohibitives_bp <= 100 and outthrow_bp <= 300:
        return "standard"
    if prohibitives_bp <= 300 and outthrow_bp <= 800:
        return "downgrade"
    return "reject"


def pulper_consistency_bp(input_dry_g: int, water_litres: int) -> int:
    """Dry solids share of a pulper charge in basis points.

    A litre of water weighs a kilogram, so the charge weight is
    dry fibre plus water grams; the share is floored, never
    overstating how thick the slurry ran.
    """
    require_non_negative("input_dry_g", input_dry_g)
    require_non_negative("water_litres", water_litres)
    return ratio_bp(input_dry_g, input_dry_g + water_litres * 1000)


def fibre_yield_bp(fibre_g: int, input_g: int) -> int:
    """Accepted fibre share of repulp input in bp, floored."""
    require_non_negative("fibre_g", fibre_g)
    require_non_negative("input_g", input_g)
    if fibre_g > input_g:
        raise ValidationError("fibre_g cannot exceed input_g")
    return ratio_bp(fibre_g, input_g)


def repulp_loss_bp(reject_g: int, loss_g: int, input_g: int) -> int:
    """Reject plus process loss share of repulp input, floored."""
    require_non_negative("reject_g", reject_g)
    require_non_negative("loss_g", loss_g)
    require_non_negative("input_g", input_g)
    if reject_g + loss_g > input_g:
        raise ValidationError("reject_g plus loss_g cannot exceed input_g")
    return ratio_bp(reject_g + loss_g, input_g)


def validate_repulp_balance(input_g: int, fibre_g: int, reject_g: int, loss_g: int) -> int:
    """Refuse a repulp run whose outputs do not sum to input."""
    require_positive("input_g", input_g)
    require_non_negative("fibre_g", fibre_g)
    require_non_negative("reject_g", reject_g)
    require_non_negative("loss_g", loss_g)
    total = fibre_g + reject_g + loss_g
    if total != input_g:
        raise ValidationError(f"repulp outputs must sum to input_g {input_g}, got {total}")
    return total


def brightness_standing(brightness_bp: int) -> str:
    """Fibre lot standing from its measured brightness share."""
    require_bp("brightness_bp", brightness_bp)
    if brightness_bp >= 8000:
        return "white"
    if brightness_bp >= 6000:
        return "bright"
    if brightness_bp >= 4000:
        return "brown"
    return "dark"


def lot_headroom_g(capacity_g: int, stock_g: int) -> int:
    """Fibre lot capacity still free, in grams."""
    require_positive("capacity_g", capacity_g)
    require_non_negative("stock_g", stock_g)
    if stock_g > capacity_g:
        raise ValidationError("stock_g cannot exceed capacity_g")
    return capacity_g - stock_g


def lot_fill_bp(capacity_g: int, stock_g: int) -> int:
    """Filled share of a fibre lot in basis points, floored."""
    lot_headroom_g(capacity_g, stock_g)
    return ratio_bp(stock_g, capacity_g)


def lot_standing(capacity_g: int, stock_g: int) -> str:
    """Fibre lot standing: empty, filling, near_full or full."""
    fill = lot_fill_bp(capacity_g, stock_g)
    if stock_g == 0:
        return "empty"
    if stock_g == capacity_g:
        return "full"
    if fill >= 9000:
        return "near_full"
    return "filling"


def stock_after_g(stock_g: int, in_g: int, out_g: int) -> int:
    """Fibre stock after a movement; never negative."""
    require_non_negative("stock_g", stock_g)
    require_non_negative("in_g", in_g)
    require_non_negative("out_g", out_g)
    result = stock_g + in_g - out_g
    if result < 0:
        raise ValidationError(f"stock would go negative: {stock_g} + {in_g} - {out_g}")
    return result


def gram_value_cents(grams: int, cents_per_tonne: int) -> int:
    """Value of a gram weight at a per-tonne price, half up."""
    require_non_negative("grams", grams)
    require_non_negative("cents_per_tonne", cents_per_tonne)
    return div_half_up(grams * cents_per_tonne, GRAMS_PER_TONNE)


def prohibitives_deduction_cents(gross_cents: int, prohibitives_bp: int, allowance_bp: int) -> int:
    """Deduction for prohibitives past the grade allowance.

    The excess share of the gross value is deducted, capped at
    half the gross so a dirty shipment is cheap, not free.
    Within the allowance the deduction is exactly zero.
    """
    require_bp("prohibitives_bp", prohibitives_bp)
    require_bp("allowance_bp", allowance_bp)
    excess = max(prohibitives_bp - allowance_bp, 0)
    return bp_share_cents(gross_cents, min(excess, DEDUCTION_CAP_BP))


def price_paper_shipment(
    net_g: int,
    moisture_bp: int,
    target_moisture_bp: int,
    price_cents_per_tonne: int,
    prohibitives_bp: int = 0,
    allowance_bp: int = 0,
    haul_cents: int = 0,
) -> dict[str, int]:
    """Price one paper shipment into its exact cent components.

    The billable weight is the net weight corrected to the
    grade target moisture, so price follows dry fibre rather
    than water. Gross value rounds half up once from the
    per-tonne grade price; the prohibitives deduction rounds
    once on that gross. Net is gross less deduction less haul,
    and a haul larger than the value left is refused rather
    than storing a negative shipment.
    """
    require_positive("net_g", net_g)
    require_non_negative("haul_cents", haul_cents)
    billable_g = corrected_weight_g(net_g, moisture_bp, target_moisture_bp)
    gross = gram_value_cents(billable_g, price_cents_per_tonne)
    deduction = prohibitives_deduction_cents(gross, prohibitives_bp, allowance_bp)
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


def bale_purchase_cents(
    net_g: int, moisture_bp: int, target_moisture_bp: int, price_cents_per_tonne: int
) -> int:
    """What an inbound bale costs at its grade base price.

    The supplier is paid for the weight corrected to target
    moisture, exactly as a buyer later pays the plant.
    """
    billable_g = corrected_weight_g(net_g, moisture_bp, target_moisture_bp)
    return gram_value_cents(billable_g, price_cents_per_tonne)


def reject_disposal_cents(net_g: int, disposal_cents_per_tonne: int) -> int:
    """Disposal cost of a reject load at a per-tonne rate."""
    return gram_value_cents(net_g, disposal_cents_per_tonne)


def dry_fibre_rate_bp(dry_g: int, net_g: int) -> int:
    """Dry fibre share of a wet weight in bp, floored."""
    require_non_negative("dry_g", dry_g)
    require_non_negative("net_g", net_g)
    if dry_g > net_g:
        raise ValidationError("dry_g cannot exceed net_g")
    return ratio_bp(dry_g, net_g)
