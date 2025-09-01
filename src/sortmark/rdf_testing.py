"""RDF calorific testing: fees, kiln verdicts, blend heat."""

from __future__ import annotations

from sortmark.domain_rdf import TEST_METHODS
from sortmark.errors import ValidationError
from sortmark.money import div_half_up, require_non_negative, require_positive
from sortmark.validation import require_choice
from sortmark.validation import require_percent_bp as _require_bp

CALORIFIC_STANDARD_KJ = 14000
CALORIFIC_LOW_KJ = 10000
TEST_FEE_CENTS = {
    "bomb": 8500,
    "proximate": 6200,
    "ultimate": 14900,
}


def test_fee_cents(method: str) -> int:
    """Fee for a calorific test method, in cents."""
    require_choice("method", method, TEST_METHODS)
    return TEST_FEE_CENTS[method]


def test_verdict(calorific_kj_per_kg: int, chlorine_bp: int, moisture_bp: int, ash_bp: int) -> str:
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
