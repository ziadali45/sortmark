"""RDF bale band, deduction and density rules.

Split from :mod:`sortmark.rdf`, which re-exports these
names. Shares are integer basis points and calorific
values integer kilojoules per kilogram.
"""

from __future__ import annotations

from sortmark.money import div_half_up, require_non_negative, require_positive
from sortmark.rdf_testing import CALORIFIC_LOW_KJ, CALORIFIC_STANDARD_KJ
from sortmark.validation import require_percent_bp as _require_bp

# Calorific bands in kilojoules per kilogram. Kilns pay a
# premium at eighteen megajoules and discount hard below
# fourteen; under ten the bale barely burns as fuel.
CALORIFIC_PREMIUM_KJ = 18000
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
