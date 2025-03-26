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
