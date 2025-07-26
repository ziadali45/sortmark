"""Aggregate and fines rules: grading, pricing, disposal.

The inert fraction that leaves an RDF line as aggregate is
priced by type and grading with fines and contamination
deducted in one exact numerator; fines that cannot be sold
pay a disposal rate set by their organic share. Feedstock
and bale rules live in :mod:`sortmark.rdf`, which re-exports
these names.
"""

from __future__ import annotations

from sortmark.domain_rdf import AGGREGATE_GRADINGS, AGGREGATE_TYPES
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, require_non_negative
from sortmark.validation import require_choice
from sortmark.validation import require_percent_bp as _require_bp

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
