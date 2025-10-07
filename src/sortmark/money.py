"""Shared exact integer arithmetic for money, weight and rates.

Money is integer cents, weights integer kilograms and percentages
integer basis points everywhere in Sortmark. Every division that
produces cents or basis points rounds half away from zero, exactly
once, through :func:`div_half_up` — the one rounding rule for the
whole codebase, so a total can always be reproduced from its inputs.
"""

from __future__ import annotations

from sortmark.errors import ValidationError

BP_WHOLE = 10_000
KG_PER_TONNE = 1_000


def div_half_up(numerator: int, denominator: int) -> int:
    """Integer division rounding half away from zero; denominator > 0."""
    if denominator <= 0:
        raise ValidationError("denominator must be positive")
    if numerator >= 0:
        return (numerator + denominator // 2) // denominator
    return -((-numerator + denominator // 2) // denominator)


def require_non_negative(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"{name} must be a non-negative integer")
    return value


def require_positive(name: str, value: int) -> int:
    """Return ``value`` when it is a strictly positive integer."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def kg_value_cents(kg: int, cents_per_tonne: int) -> int:
    """Value of ``kg`` at a per-tonne price, rounded half-up."""
    require_non_negative("kg", kg)
    require_non_negative("cents_per_tonne", cents_per_tonne)
    return div_half_up(kg * cents_per_tonne, KG_PER_TONNE)


def require_bp(name: str, value: int) -> int:
    """Validate a basis-point value: integer in 0..10000."""
    require_non_negative(name, value)
    if value > BP_WHOLE:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def contamination_deduction_cents(
    gross_cents: int, contamination_bp: int, allowance_bp: int, cap_bp: int = 5000
) -> int:
    """Deduction for contamination past the allowance.

    The excess share of the gross value is deducted, capped so a
    dirty shipment is cheap, not free. Within the allowance the
    deduction is exactly zero.
    """
    require_bp("contamination_bp", contamination_bp)
    require_bp("allowance_bp", allowance_bp)
    excess = max(contamination_bp - allowance_bp, 0)
    return bp_share_cents(gross_cents, min(excess, cap_bp))


def bp_share_cents(cents: int, rate_bp: int) -> int:
    """``rate_bp`` share of ``cents``, rounded half-up; rate 0..10000."""
    require_non_negative("cents", cents)
    require_non_negative("rate_bp", rate_bp)
    if rate_bp > BP_WHOLE:
        raise ValidationError("rate_bp must be between 0 and 10000")
    return div_half_up(cents * rate_bp, BP_WHOLE)


def ratio_bp(numerator: int, denominator: int) -> int:
    """``numerator`` as basis points of ``denominator``, floored.

    Flooring is deliberate for reported rates: a diversion, yield or
    availability figure never overstates performance. A zero
    denominator reports zero rather than dividing; the result may
    exceed 10000 when the numerator is the larger figure.
    """
    require_non_negative("numerator", numerator)
    require_non_negative("denominator", denominator)
    if denominator == 0:
        return 0
    return numerator * BP_WHOLE // denominator


def share_bp(part: int, whole: int) -> int:
    """``part`` as a floored basis-point share of ``whole``.

    Flooring is deliberate for reported rates: a share never
    overstates the part. A non-positive whole reports zero rather
    than dividing, and a part above the whole (stock drawdown,
    residue against a quiet month) reports above 10000 so callers
    can clamp where their domain requires it.
    """
    if whole <= 0:
        return 0
    return part * BP_WHOLE // whole
