"""Metal grading rules: separation, shear, bale density, targets."""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive


def separation_loss_kg(input_kg: int, *output_kg: int) -> int:
    """Unaccounted kilograms in a separation run; never negative."""
    require_non_negative("input_kg", input_kg)
    total = 0
    for kg in output_kg:
        require_non_negative("output_kg", kg)
        total += kg
    if total > input_kg:
        raise ValidationError("separation outputs exceed input_kg")
    return input_kg - total


def recovery_verdict(recovery_bp: int) -> str:
    """Separator standing: excellent, good, fair or poor recovery."""
    require_non_negative("recovery_bp", recovery_bp)
    if recovery_bp >= 9000:
        return "excellent"
    if recovery_bp >= 7500:
        return "good"
    if recovery_bp >= 5000:
        return "fair"
    return "poor"


def shear_yield_bp(output_kg: int, input_kg: int) -> int:
    """Sheared-to-grade share of a shear order's input."""
    require_non_negative("output_kg", output_kg)
    require_non_negative("input_kg", input_kg)
    return ratio_bp(output_kg, input_kg)


def shear_scrap_bp(scrap_kg: int, input_kg: int) -> int:
    """Offcut scrap share of a shear order's input."""
    require_non_negative("scrap_kg", scrap_kg)
    require_non_negative("input_kg", input_kg)
    return ratio_bp(scrap_kg, input_kg)


def bale_density_kg_per_m3(kg: int, length_mm: int, width_mm: int, height_mm: int) -> int:
    """Bale density from weight and millimetre dimensions, half-up.

    Volume in cubic millimetres converts at a billion per
    cubic metre, so density stays an exact integer beside the
    weight and dimensions it came from.
    """
    require_positive("kg", kg)
    require_positive("length_mm", length_mm)
    require_positive("width_mm", width_mm)
    require_positive("height_mm", height_mm)
    return div_half_up(kg * 1_000_000_000, length_mm * width_mm * height_mm)


def bale_density_verdict(density_kg_per_m3: int) -> str:
    """Bale standing: light bales waste freight, dense bales ship."""
    require_non_negative("density_kg_per_m3", density_kg_per_m3)
    if density_kg_per_m3 < 300:
        return "reject"
    if density_kg_per_m3 < 500:
        return "light"
    if density_kg_per_m3 <= 1000:
        return "standard"
    return "dense"


def bale_expected_kg(density_kg_per_m3: int, length_mm: int, width_mm: int, height_mm: int) -> int:
    """Weight a bale of these dimensions holds at a density."""
    require_non_negative("density_kg_per_m3", density_kg_per_m3)
    require_positive("length_mm", length_mm)
    require_positive("width_mm", width_mm)
    require_positive("height_mm", height_mm)
    volume = length_mm * width_mm * height_mm
    return div_half_up(density_kg_per_m3 * volume, 1_000_000_000)


def target_attainment_bp(actual_kg: int, target_kg: int) -> int:
    """Actual recovered weight as basis points of the target."""
    require_non_negative("actual_kg", actual_kg)
    require_non_negative("target_kg", target_kg)
    return ratio_bp(actual_kg, target_kg)


def target_shortfall_kg(actual_kg: int, target_kg: int) -> int:
    """Kilograms still owed against a target; zero once met."""
    require_non_negative("actual_kg", actual_kg)
    require_non_negative("target_kg", target_kg)
    return max(target_kg - actual_kg, 0)


def target_verdict(actual_kg: int, target_kg: int) -> str:
    """Target standing at close: met at or past the target weight."""
    require_positive("target_kg", target_kg)
    require_non_negative("actual_kg", actual_kg)
    return "met" if actual_kg >= target_kg else "missed"
