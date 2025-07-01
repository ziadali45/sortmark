"""RDF and aggregates rules: yields, fuel value, grading.

Weights are integer grams, shares integer basis points,
calorific values integer kilojoules per kilogram and money
integer cents. Every priced figure multiplies its exact
inputs in one numerator and rounds half-up once through the
shared money helpers. Operations live in
:mod:`sortmark.rdf_ops`; reports in
:mod:`sortmark.rdf_reports`.
"""

from __future__ import annotations

from sortmark.domain_rdf import (
    AGGREGATE_GRADINGS,
    AGGREGATE_TYPES,
    BALE_GRADES,
    FEEDSTOCK_CATEGORIES,
    TEST_METHODS,
)
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.validation import require_choice
from sortmark.validation import require_percent_bp as _require_bp

# Share of a feedstock's gross grams expected back as RDF,
# by category. Plastic and paper rejects are mostly fuel;
# mixed municipal waste carries glass, fines and moisture
# that leave as aggregate, fines or reject.
CATEGORY_RDF_YIELD_BP = {
    "mixed_msw": 4200,
    "commercial": 5600,
    "paper_reject": 6800,
    "plastic_reject": 7600,
    "wood": 7200,
    "textile": 6400,
    "mixed": 5000,
}
# Indicative fuel value, cents per kilogram of expected RDF
# grams, used to value a feedstock load at the gate.
CATEGORY_VALUE_CENTS_PER_KG = {
    "mixed_msw": 18,
    "commercial": 26,
    "paper_reject": 34,
    "plastic_reject": 48,
    "wood": 30,
    "textile": 28,
    "mixed": 22,
}
CHLORINE_REJECT_BP = 200
CHLORINE_QUARANTINE_BP = 100
MOISTURE_QUARANTINE_BP = 4000
INERT_QUARANTINE_BP = 3500


def expected_rdf_grams(gross_grams: int, category: str) -> int:
    """Grams of RDF a feedstock should yield, rounded once."""
    require_non_negative("gross_grams", gross_grams)
    require_choice("category", category, FEEDSTOCK_CATEGORIES)
    return div_half_up(gross_grams * CATEGORY_RDF_YIELD_BP[category], 10000)


def feedstock_value_cents(gross_grams: int, category: str) -> int:
    """Gate value of a feedstock's expected RDF, in cents.

    Gross grams, the category yield share and the per-kilo
    value enter one numerator over grams-per-kilo times
    basis points, so the cent total rounds half-up once.
    """
    require_non_negative("gross_grams", gross_grams)
    require_choice("category", category, FEEDSTOCK_CATEGORIES)
    numerator = gross_grams * CATEGORY_RDF_YIELD_BP[category]
    numerator *= CATEGORY_VALUE_CENTS_PER_KG[category]
    return div_half_up(numerator, 10_000_000)


def feedstock_verdict(chlorine_bp: int, moisture_bp: int, inert_bp: int) -> str:
    """Gate verdict for an incoming RDF feedstock load.

    Chlorine above two percent corrodes kiln refractory and
    is refused; above one percent, very wet loads and loads
    heavy with inerts are quarantined for blending or drying
    before shredding; the rest is accepted.
    """
    _require_bp("chlorine_bp", chlorine_bp)
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("inert_bp", inert_bp)
    if chlorine_bp > CHLORINE_REJECT_BP:
        return "reject"
    if chlorine_bp > CHLORINE_QUARANTINE_BP:
        return "quarantine"
    if moisture_bp > MOISTURE_QUARANTINE_BP:
        return "quarantine"
    if inert_bp > INERT_QUARANTINE_BP:
        return "quarantine"
    return "accept"


def dry_grams(grams: int, moisture_bp: int) -> int:
    """Dry-matter grams after removing the moisture share."""
    require_non_negative("grams", grams)
    _require_bp("moisture_bp", moisture_bp)
    return div_half_up(grams * (10000 - moisture_bp), 10000)


def rdf_yield_bp(rdf_grams: int, input_grams: int) -> int:
    """RDF share of batch input in basis points."""
    require_non_negative("rdf_grams", rdf_grams)
    require_non_negative("input_grams", input_grams)
    return ratio_bp(rdf_grams, input_grams)


def yield_verdict(yield_bp: int, category: str) -> str:
    """Batch RDF yield against its category expectation.

    Within five points of expectation is on target; five or
    more points above is excellent, five or more below is
    short and worth a look at the screen settings.
    """
    require_non_negative("yield_bp", yield_bp)
    require_choice("category", category, FEEDSTOCK_CATEGORIES)
    expected = CATEGORY_RDF_YIELD_BP[category]
    if yield_bp >= expected + 500:
        return "excellent"
    if yield_bp >= expected - 500:
        return "on_target"
    return "short"


def batch_loss_grams(input_grams: int, *output_grams: int) -> int:
    """Unaccounted grams in a batch; outputs may not exceed input."""
    require_non_negative("input_grams", input_grams)
    total = 0
    for grams in output_grams:
        require_non_negative("output_grams", grams)
        total += grams
    if total > input_grams:
        raise ValidationError("batch outputs exceed input_grams")
    return input_grams - total


# Calorific bands in kilojoules per kilogram. Kilns pay a
# premium at eighteen megajoules and discount hard below
# fourteen; under ten the bale barely burns as fuel.
CALORIFIC_PREMIUM_KJ = 18000
CALORIFIC_STANDARD_KJ = 14000
CALORIFIC_LOW_KJ = 10000
CALORIFIC_ADJUSTMENT_BP = {
    "premium": 1500,
    "standard": 0,
    "low": -2000,
    "substandard": -5000,
}
# Bale base price by grade, cents per kilogram.
BALE_PRICE_CENTS_PER_KG = {
    "premium": 52,
    "standard": 38,
    "low": 22,
    "mixed": 30,
}


def calorific_band(calorific_kj_per_kg: int) -> str:
    """Fuel band for a calorific value in kJ per kilogram."""
    require_non_negative("calorific_kj_per_kg", calorific_kj_per_kg)
    if calorific_kj_per_kg >= CALORIFIC_PREMIUM_KJ:
        return "premium"
    if calorific_kj_per_kg >= CALORIFIC_STANDARD_KJ:
        return "standard"
    if calorific_kj_per_kg >= CALORIFIC_LOW_KJ:
        return "low"
    return "substandard"


def chlorine_deduction_bp(chlorine_bp: int) -> int:
    """Price deduction for chlorine content, in basis points.

    Half a percent or less is within kiln specification;
    each band above it deducts more, and over one and a
    half percent the bale is priced as a corrosion risk.
    """
    _require_bp("chlorine_bp", chlorine_bp)
    if chlorine_bp <= 50:
        return 0
    if chlorine_bp <= 100:
        return 500
    if chlorine_bp <= 150:
        return 1200
    return 2500


def moisture_deduction_bp(moisture_bp: int) -> int:
    """Price deduction for moisture, in basis points.

    Fifteen percent or less ships as-is; wetter bales pay
    for the water freight and the kiln heat it steals.
    """
    _require_bp("moisture_bp", moisture_bp)
    if moisture_bp <= 1500:
        return 0
    if moisture_bp <= 2500:
        return 600
    if moisture_bp <= 3500:
        return 1400
    return 2400


def bale_density_kg_per_m3(grams: int, volume_litres: int) -> int:
    """Bale density in kg per cubic metre, rounded half-up.

    Grams per litre is numerically kilograms per cubic
    metre, so the ratio needs no unit conversion factor.
    """
    require_non_negative("grams", grams)
    require_positive("volume_litres", volume_litres)
    return div_half_up(grams, volume_litres)


def density_adjustment_bp(density_kg_per_m3: int) -> int:
    """Freight adjustment for bale density, in basis points.

    Dense bales fill a trailer by weight and earn a bonus;
    loose bales waste deck space and are discounted.
    """
    require_non_negative("density_kg_per_m3", density_kg_per_m3)
    if density_kg_per_m3 >= 550:
        return 800
    if density_kg_per_m3 >= 350:
        return 0
    return -1000


def bale_price_cents_per_kg(grade: str) -> int:
    """Indicative bale price for a grade, cents per kilogram."""
    require_choice("grade", grade, BALE_GRADES)
    return BALE_PRICE_CENTS_PER_KG[grade]


def bale_factor_bp(
    calorific_kj_per_kg: int,
    chlorine_bp: int,
    moisture_bp: int,
    density_kg_per_m3: int,
) -> int:
    """Combined bale price factor in basis points of base.

    The calorific band premium and density bonus add to the
    whole; chlorine and moisture deductions subtract. The
    factor must stay positive or the bale has no fuel value.
    """
    factor = 10000 + CALORIFIC_ADJUSTMENT_BP[calorific_band(calorific_kj_per_kg)]
    factor += density_adjustment_bp(density_kg_per_m3)
    factor -= chlorine_deduction_bp(chlorine_bp)
    factor -= moisture_deduction_bp(moisture_bp)
    if factor <= 0:
        raise ValidationError("bale deductions exceed its fuel value")
    return factor


def bale_value_cents(
    grams: int,
    price_cents_per_kg: int,
    calorific_kj_per_kg: int,
    chlorine_bp: int,
    moisture_bp: int,
    volume_litres: int,
) -> int:
    """Bale value at a base price with all adjustments exact.

    Grams, base price and the combined factor enter one
    numerator over grams-per-kilo times basis points; a
    zero volume means density is unmeasured and neutral.
    """
    require_non_negative("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    require_non_negative("volume_litres", volume_litres)
    density = bale_density_kg_per_m3(grams, volume_litres) if volume_litres else 450
    factor = bale_factor_bp(calorific_kj_per_kg, chlorine_bp, moisture_bp, density)
    return div_half_up(grams * price_cents_per_kg * factor, 10_000_000)


def bale_value_at_grade_cents(
    grams: int,
    grade: str,
    calorific_kj_per_kg: int,
    chlorine_bp: int,
    moisture_bp: int,
    volume_litres: int,
) -> int:
    """Bale value at its grade's indicative base price."""
    require_choice("grade", grade, BALE_GRADES)
    return bale_value_cents(
        grams,
        BALE_PRICE_CENTS_PER_KG[grade],
        calorific_kj_per_kg,
        chlorine_bp,
        moisture_bp,
        volume_litres,
    )


# Aggregate base price by type, cents per kilogram. Washed
# glass sand and crushed concrete sell into construction;
# soil is mostly a disposal-avoidance credit.
AGGREGATE_PRICE_CENTS_PER_KG = {
    "crushed_concrete": 9,
    "brick": 7,
    "asphalt": 11,
    "glass_sand": 13,
    "mixed_rubble": 5,
    "soil": 2,
}
# Grading factor: fine graded material is ready to lay,
# oversize needs another pass through the crusher.
GRADING_FACTOR_BP = {
    "fine": 11000,
    "medium": 10000,
    "coarse": 9000,
    "oversize": 7000,
}


def aggregate_price_cents_per_kg(aggregate_type: str) -> int:
    """Indicative aggregate price for a type, cents per kg."""
    require_choice("aggregate_type", aggregate_type, AGGREGATE_TYPES)
    return AGGREGATE_PRICE_CENTS_PER_KG[aggregate_type]


def aggregate_grade(fines_bp: int, contamination_bp: int) -> str:
    """Quality grade for an aggregate lot from its shares.

    Clean, low-fines lots are construction grade; heavy
    contamination drops a lot to fill regardless of fines.
    """
    _require_bp("fines_bp", fines_bp)
    _require_bp("contamination_bp", contamination_bp)
    if contamination_bp > 1500:
        return "fill"
    if fines_bp <= 500 and contamination_bp <= 200:
        return "construction"
    if fines_bp <= 1500 and contamination_bp <= 800:
        return "sub_base"
    return "fill"


def aggregate_value_cents(
    grams: int,
    price_cents_per_kg: int,
    grading: str,
    fines_bp: int,
    contamination_bp: int,
) -> int:
    """Aggregate lot value with grading and deductions exact.

    The grading factor scales the base price while fines
    above a tenth and all contamination are deducted, all
    in one numerator rounded half-up a single time.
    """
    require_non_negative("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    require_choice("grading", grading, AGGREGATE_GRADINGS)
    _require_bp("fines_bp", fines_bp)
    _require_bp("contamination_bp", contamination_bp)
    excess_fines_bp = max(0, fines_bp - 1000)
    kept_bp = 10000 - contamination_bp - excess_fines_bp
    if kept_bp <= 0:
        raise ValidationError("aggregate deductions exceed the whole lot")
    numerator = grams * price_cents_per_kg * GRADING_FACTOR_BP[grading] * kept_bp
    return div_half_up(numerator, 100_000_000_000)


# Fines disposal rate by organic share, cents per kilogram.
# Organic fines gas and leach in landfill and are taxed at
# the higher band; inert fines go as restoration fill.
FINES_ORGANIC_HIGH_BP = 3000
FINES_ORGANIC_MEDIUM_BP = 1500


def fines_disposal_rate_cents_per_kg(organic_bp: int) -> int:
    """Disposal rate for fines at an organic share."""
    _require_bp("organic_bp", organic_bp)
    if organic_bp > FINES_ORGANIC_HIGH_BP:
        return 14
    if organic_bp > FINES_ORGANIC_MEDIUM_BP:
        return 9
    return 5


def fines_disposal_cents(grams: int, organic_bp: int, moisture_bp: int) -> int:
    """Fines disposal cost, wet fines paying a surcharge.

    Above thirty percent moisture a fifth is added for the
    leachate handling, in the same numerator as the rate.
    """
    require_non_negative("grams", grams)
    _require_bp("moisture_bp", moisture_bp)
    rate = fines_disposal_rate_cents_per_kg(organic_bp)
    surcharge_bp = 12000 if moisture_bp > 3000 else 10000
    return div_half_up(grams * rate * surcharge_bp, 10_000_000)


def fines_disposal_at_rate_cents(grams: int, rate_cents_per_kg: int) -> int:
    """Fines disposal cost at an agreed per-kilogram rate."""
    require_non_negative("grams", grams)
    require_non_negative("rate_cents_per_kg", rate_cents_per_kg)
    return div_half_up(grams * rate_cents_per_kg, 1000)


# Calorific test fee by method, cents per test. An ultimate
# analysis reports elemental composition as well as heat.
TEST_FEE_CENTS = {
    "bomb": 8500,
    "proximate": 6200,
    "ultimate": 14900,
}


def test_fee_cents(method: str) -> int:
    """Fee for a calorific test method, in cents."""
    require_choice("method", method, TEST_METHODS)
    return TEST_FEE_CENTS[method]


def test_verdict(
    calorific_kj_per_kg: int, chlorine_bp: int, moisture_bp: int, ash_bp: int
) -> str:
    """Kiln acceptance verdict from a calorific test.

    A pass needs standard heat, chlorine within spec and
    manageable moisture and ash; a fail is substandard heat
    or corrosion-level chlorine; between them the bale is
    conditional and ships only blended.
    """
    require_non_negative("calorific_kj_per_kg", calorific_kj_per_kg)
    _require_bp("chlorine_bp", chlorine_bp)
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("ash_bp", ash_bp)
    if calorific_kj_per_kg < CALORIFIC_LOW_KJ or chlorine_bp > 150:
        return "fail"
    if (
        calorific_kj_per_kg >= CALORIFIC_STANDARD_KJ
        and chlorine_bp <= 100
        and moisture_bp <= 2500
        and ash_bp <= 2000
    ):
        return "pass"
    return "conditional"


def shipment_handling_cents(value_cents: int, handling_bp: int) -> int:
    """Handling charge on a shipment's gross value, half-up."""
    require_non_negative("value_cents", value_cents)
    _require_bp("handling_bp", handling_bp)
    return div_half_up(value_cents * handling_bp, 10000)


def shipment_net_cents(value_cents: int, freight_cents: int, handling_bp: int) -> int:
    """Net shipment value after freight and handling, in cents.

    A shipment whose costs eat the whole value nets negative
    and is refused at dispatch rather than clamped to zero.
    """
    require_non_negative("value_cents", value_cents)
    require_non_negative("freight_cents", freight_cents)
    handling = shipment_handling_cents(value_cents, handling_bp)
    return value_cents - freight_cents - handling


def shipment_value_per_kg_cents(value_cents: int, grams: int) -> int:
    """Gross value per kilogram of a shipment, rounded half-up."""
    require_non_negative("value_cents", value_cents)
    require_positive("grams", grams)
    return div_half_up(value_cents * 1000, grams)


def grams_per_bale(grams: int, bales: int) -> int:
    """Mean grams per bale, rounded half-up; bales must exist."""
    require_non_negative("grams", grams)
    require_positive("bales", bales)
    return div_half_up(grams, bales)


def target_attainment_bp(achieved_grams: int, target_grams: int) -> int:
    """Achieved share of a production target in basis points.

    Over-achievement is reported above ten thousand rather
    than clamped, so a bonus can be priced on the excess.
    """
    require_non_negative("achieved_grams", achieved_grams)
    require_positive("target_grams", target_grams)
    return div_half_up(achieved_grams * 10000, target_grams)


def target_verdict(attainment_bp: int) -> str:
    """Standing of a target from its attainment share."""
    require_non_negative("attainment_bp", attainment_bp)
    if attainment_bp >= 10000:
        return "met"
    if attainment_bp >= 9000:
        return "near"
    return "behind"


def target_remaining_grams(achieved_grams: int, target_grams: int) -> int:
    """Grams still to produce; zero once the target is met."""
    require_non_negative("achieved_grams", achieved_grams)
    require_non_negative("target_grams", target_grams)
    return max(0, target_grams - achieved_grams)


def target_bonus_cents(
    achieved_grams: int, target_grams: int, bonus_cents_per_kg: int
) -> int:
    """Bonus on grams produced beyond target, in cents.

    Only the excess over target earns the per-kilogram
    bonus; a missed target earns nothing, never a penalty.
    """
    require_non_negative("achieved_grams", achieved_grams)
    require_non_negative("target_grams", target_grams)
    require_non_negative("bonus_cents_per_kg", bonus_cents_per_kg)
    excess = max(0, achieved_grams - target_grams)
    return div_half_up(excess * bonus_cents_per_kg, 1000)


def blend_calorific_kj(parts: tuple[tuple[int, int], ...]) -> int:
    """Gram-weighted calorific value of blended bales, kJ/kg."""
    if not parts:
        raise ValidationError("blend needs at least one part")
    total_grams = 0
    weighted = 0
    for grams, calorific_kj_per_kg in parts:
        require_non_negative("grams", grams)
        require_non_negative("calorific_kj_per_kg", calorific_kj_per_kg)
        total_grams += grams
        weighted += grams * calorific_kj_per_kg
    require_positive("total_grams", total_grams)
    return div_half_up(weighted, total_grams)


def blend_yield_bp(parts: tuple[tuple[int, str], ...]) -> int:
    """Expected RDF yield of mixed feedstock, gram-weighted."""
    if not parts:
        raise ValidationError("blend needs at least one part")
    total_grams = 0
    weighted = 0
    for grams, category in parts:
        require_non_negative("grams", grams)
        require_choice("category", category, FEEDSTOCK_CATEGORIES)
        total_grams += grams
        weighted += grams * CATEGORY_RDF_YIELD_BP[category]
    require_positive("total_grams", total_grams)
    return div_half_up(weighted, total_grams)
