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
