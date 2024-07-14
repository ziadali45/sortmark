"""Pure energy allocation, certificate and carbon rules.

Allocations use largest remainder so parts sum exactly to the
bill; certificate coverage is a floored basis-point share;
carbon totals are exact integer grams with half-up intensity
per tonne processed. No database access here; operations live
in :mod:`sortmark.energy`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative


def allocate_largest_remainder(total: int, weights: tuple[int, ...]) -> tuple[int, ...]:
    """Split ``total`` by ``weights`` so parts sum exactly:
    floors plus leftover units to largest remainders, ties by
    position. All-zero weights are refused."""
    _require_non_negative("total", total)
    if not weights:
        raise ValidationError("weights must not be empty")
    for weight in weights:
        _require_non_negative("weight", weight)
    weight_sum = sum(weights)
    if weight_sum == 0:
        raise ValidationError("weights must not all be zero")
    floors = [total * weight // weight_sum for weight in weights]
    remainders = [total * weight % weight_sum for weight in weights]
    leftover = total - sum(floors)
    order = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for index in order[:leftover]:
        floors[index] += 1
    return tuple(floors)


def share_bp_of_weights(weights: tuple[int, ...]) -> tuple[int, ...]:
    """Weights as basis-point shares summing to exactly 10000."""
    return allocate_largest_remainder(10_000, weights)


def certificate_remaining_kwh(quantity_kwh: int, retired_kwh: int) -> int:
    """Unretired kWh on a certificate; over-retirement is an error."""
    _require_non_negative("quantity_kwh", quantity_kwh)
    _require_non_negative("retired_kwh", retired_kwh)
    if retired_kwh > quantity_kwh:
        raise ValidationError("retired_kwh exceeds certificate quantity_kwh")
    return quantity_kwh - retired_kwh


def certificate_coverage_bp(retired_kwh: int, consumption_kwh: int) -> int:
    """Retired certificates as floored bp of consumption kWh."""
    _require_non_negative("retired_kwh", retired_kwh)
    _require_non_negative("consumption_kwh", consumption_kwh)
    return ratio_bp(retired_kwh, consumption_kwh)


@dataclass(frozen=True)
class CarbonFigures:
    """Carbon totals for one period, exact integer grams."""

    co2_grams: int
    co2_kg: int
    intensity_g_per_tonne: int
    milli_kwh_per_tonne: int


def carbon_figures(
    *,
    energy_kwh: int,
    processed_kg: int,
    emission_factor_g_per_kwh: int,
) -> CarbonFigures:
    """CO2 grams (kWh x factor, exact) and intensity per tonne
    processed, half-up; zero processed kg reports zero intensity."""
    _require_non_negative("energy_kwh", energy_kwh)
    _require_non_negative("processed_kg", processed_kg)
    _require_non_negative("emission_factor_g_per_kwh", emission_factor_g_per_kwh)
    co2_grams = energy_kwh * emission_factor_g_per_kwh
    if processed_kg == 0:
        intensity = 0
        milli_kwh = 0
    else:
        intensity = div_half_up(co2_grams * 1000, processed_kg)
        milli_kwh = div_half_up(energy_kwh * 1_000_000, processed_kg)
    return CarbonFigures(
        co2_grams=co2_grams,
        co2_kg=div_half_up(co2_grams, 1000),
        intensity_g_per_tonne=intensity,
        milli_kwh_per_tonne=milli_kwh,
    )


def cost_per_tonne_cents(total_cents: int, processed_kg: int) -> int:
    """Energy cost cents per tonne processed, half-up; 0 kg is 0."""
    _require_non_negative("total_cents", total_cents)
    _require_non_negative("processed_kg", processed_kg)
    if processed_kg == 0:
        return 0
    return div_half_up(total_cents * 1000, processed_kg)
