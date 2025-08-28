"""Organics maturity and dispatch pricing rules."""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import bp_share_cents, div_half_up, kg_value_cents, require_non_negative
from sortmark.validation import require_percent_bp as _require_bp

GRADE_MULTIPLIER_BP = {
    "premium": 12500,
    "standard": 10000,
    "soil_conditioner": 7500,
    "mulch": 5000,
}


def maturity_points(
    moisture_bp: int,
    organic_matter_bp: int,
    germination_bp: int,
    stability_index: int,
) -> int:
    """Maturity points out of six from a compost quality test.

    Germination and stability carry two points each because
    they decide whether plants thrive; organic matter and a
    dispatch-ready moisture carry one each.
    """
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("organic_matter_bp", organic_matter_bp)
    _require_bp("germination_bp", germination_bp)
    require_non_negative("stability_index", stability_index)
    if stability_index > 10:
        raise ValidationError("stability_index must be between 0 and 10")
    points = 0
    if germination_bp >= 8000:
        points += 2
    elif germination_bp >= 6000:
        points += 1
    if stability_index >= 7:
        points += 2
    elif stability_index >= 5:
        points += 1
    if organic_matter_bp >= 3000:
        points += 1
    if 3000 <= moisture_bp <= 5000:
        points += 1
    return points


def maturity_grade(
    moisture_bp: int,
    organic_matter_bp: int,
    germination_bp: int,
    stability_index: int,
    pathogen_result: str,
) -> str:
    """Dispatch grade a quality test earns, or why it cannot sell.

    A pathogen failure rejects the batch outright and a pending
    result holds it untested; otherwise maturity points map to
    the same grades dispatch pricing uses.
    """
    if pathogen_result == "fail":
        return "reject"
    if pathogen_result == "pending":
        return "untested"
    if pathogen_result != "pass":
        raise ValidationError(f"unknown pathogen_result {pathogen_result}")
    points = maturity_points(moisture_bp, organic_matter_bp, germination_bp, stability_index)
    if points >= 5:
        return "premium"
    if points >= 3:
        return "standard"
    if points >= 1:
        return "soil_conditioner"
    return "mulch"


def grade_multiplier_bp(grade: str) -> int:
    """Price multiplier for a dispatch grade, in basis points."""
    if grade not in GRADE_MULTIPLIER_BP:
        raise ValidationError(f"unknown compost grade {grade}")
    return GRADE_MULTIPLIER_BP[grade]


def dispatch_total_cents(kg: int, price_cents_per_tonne: int, grade: str) -> int:
    """Dispatch value: per-tonne price scaled by the grade band.

    The tonne value rounds half up once through the money
    helper, then the grade multiplier rounds half up again at
    the dispatch level the invoice will carry.
    """
    base = kg_value_cents(kg, price_cents_per_tonne)
    return div_half_up(base * grade_multiplier_bp(grade), 10000)


def dispatch_net_cents(total_cents: int, haulage_cents: int, levy_bp: int) -> int:
    """Net dispatch value after haulage and a levy share."""
    require_non_negative("total_cents", total_cents)
    require_non_negative("haulage_cents", haulage_cents)
    return total_cents - haulage_cents - bp_share_cents(total_cents, levy_bp)
