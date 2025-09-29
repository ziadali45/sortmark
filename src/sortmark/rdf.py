"""RDF and aggregates rules: yields, fuel value, grading.

Weights are integer grams, shares integer basis points,
calorific values integer kilojoules per kilogram and money
integer cents. Every priced figure multiplies its exact
inputs in one numerator and rounds half-up once through the
shared money helpers. Aggregate and fines rules live in
:mod:`sortmark.rdf_aggregate_rules` and are re-exported
here; operations live in :mod:`sortmark.rdf_ops` and
reports in :mod:`sortmark.rdf_reports`.
"""

from __future__ import annotations

from sortmark.domain_rdf import BALE_GRADES, FEEDSTOCK_CATEGORIES
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.rdf_aggregate_rules import (
    AGGREGATE_PRICE_CENTS_PER_KG as AGGREGATE_PRICE_CENTS_PER_KG,
)
from sortmark.rdf_aggregate_rules import FINES_ORGANIC_HIGH_BP as FINES_ORGANIC_HIGH_BP
from sortmark.rdf_aggregate_rules import FINES_ORGANIC_MEDIUM_BP as FINES_ORGANIC_MEDIUM_BP
from sortmark.rdf_aggregate_rules import GRADING_FACTOR_BP as GRADING_FACTOR_BP
from sortmark.rdf_aggregate_rules import aggregate_grade as aggregate_grade
from sortmark.rdf_aggregate_rules import (
    aggregate_price_cents_per_kg as aggregate_price_cents_per_kg,
)
from sortmark.rdf_aggregate_rules import aggregate_value_cents as aggregate_value_cents
from sortmark.rdf_aggregate_rules import (
    fines_disposal_at_rate_cents as fines_disposal_at_rate_cents,
)
from sortmark.rdf_aggregate_rules import fines_disposal_cents as fines_disposal_cents
from sortmark.rdf_aggregate_rules import (
    fines_disposal_rate_cents_per_kg as fines_disposal_rate_cents_per_kg,
)
from sortmark.rdf_bale_rules import BALE_PRICE_CENTS_PER_KG as BALE_PRICE_CENTS_PER_KG
from sortmark.rdf_bale_rules import CALORIFIC_ADJUSTMENT_BP as CALORIFIC_ADJUSTMENT_BP
from sortmark.rdf_bale_rules import CALORIFIC_PREMIUM_KJ as CALORIFIC_PREMIUM_KJ
from sortmark.rdf_bale_rules import bale_density_kg_per_m3 as bale_density_kg_per_m3
from sortmark.rdf_bale_rules import calorific_band as calorific_band
from sortmark.rdf_bale_rules import chlorine_deduction_bp as chlorine_deduction_bp
from sortmark.rdf_bale_rules import density_adjustment_bp as density_adjustment_bp
from sortmark.rdf_bale_rules import moisture_deduction_bp as moisture_deduction_bp
from sortmark.rdf_commercial import grams_per_bale as grams_per_bale
from sortmark.rdf_commercial import shipment_handling_cents as shipment_handling_cents
from sortmark.rdf_commercial import shipment_net_cents as shipment_net_cents
from sortmark.rdf_commercial import shipment_value_per_kg_cents as shipment_value_per_kg_cents
from sortmark.rdf_commercial import target_attainment_bp as target_attainment_bp
from sortmark.rdf_commercial import target_bonus_cents as target_bonus_cents
from sortmark.rdf_commercial import target_remaining_grams as target_remaining_grams
from sortmark.rdf_commercial import target_verdict as target_verdict
from sortmark.rdf_testing import CALORIFIC_LOW_KJ as CALORIFIC_LOW_KJ
from sortmark.rdf_testing import CALORIFIC_STANDARD_KJ as CALORIFIC_STANDARD_KJ
from sortmark.rdf_testing import TEST_FEE_CENTS as TEST_FEE_CENTS
from sortmark.rdf_testing import blend_calorific_kj as blend_calorific_kj
from sortmark.rdf_testing import test_fee_cents as test_fee_cents
from sortmark.rdf_testing import test_verdict as test_verdict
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


# Calorific test fee by method, cents per test. An ultimate
# analysis reports elemental composition as well as heat.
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
