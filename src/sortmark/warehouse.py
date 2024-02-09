"""Warehouse operations: movements, surveys, counts, holds, slots.

Bay balances move only through recorded movements, survey
adjustments and count reconciliation, each in one transaction
with its checks under the write lock. Stockpile weight is volume
times bulk density rounded half-up once; count variance is signed
kilograms valued at a per-tonne price, half away from zero, so a
short count reports negative cents rather than hiding the loss.
Reports live in :mod:`sortmark.warehouse_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def pile_kg(volume_m3_x10: int, density_kg_per_m3: int) -> int:
    """Estimated stockpile weight from surveyed volume and density."""
    _require_non_negative("volume_m3_x10", volume_m3_x10)
    _require_positive("density_kg_per_m3", density_kg_per_m3)
    return div_half_up(volume_m3_x10 * density_kg_per_m3, 10)


def bay_free_kg(capacity_kg: int, current_kg: int) -> int:
    """Free capacity left in a bay, in kilograms."""
    _require_positive("capacity_kg", capacity_kg)
    _require_non_negative("current_kg", current_kg)
    if current_kg > capacity_kg:
        raise ValidationError("current_kg cannot exceed capacity_kg")
    return capacity_kg - current_kg


def bay_utilisation_bp(capacity_kg: int, current_kg: int) -> int:
    """Bay fill share in basis points, floored."""
    bay_free_kg(capacity_kg, current_kg)
    return ratio_bp(current_kg, capacity_kg)


@dataclass(frozen=True)
class CountVariance:
    """One counted bay against its book figure."""

    book_kg: int
    counted_kg: int
    variance_kg: int
    variance_bp: int
    variance_cents: int


def count_variance(
    *, book_kg: int, counted_kg: int, unit_value_cents_per_tonne: int
) -> CountVariance:
    """Signed count variance in kg, bp of book, and cents.

    The basis-point figure floors toward the book value's
    magnitude for a short count by using the signed ratio, and
    cents round half away from zero through ``div_half_up``.
    """
    _require_non_negative("book_kg", book_kg)
    _require_non_negative("counted_kg", counted_kg)
    _require_non_negative("unit_value_cents_per_tonne", unit_value_cents_per_tonne)
    variance = counted_kg - book_kg
    variance_bp = variance * 10_000 // book_kg if book_kg else 0
    variance_cents = div_half_up(variance * unit_value_cents_per_tonne, 1000)
    return CountVariance(book_kg, counted_kg, variance, variance_bp, variance_cents)


def slot_end_minute(start_minute: int, duration_minutes: int) -> int:
    """Minute of day a loading slot ends, capped at midnight."""
    if isinstance(start_minute, bool) or not 0 <= start_minute <= 1439:
        raise ValidationError("start_minute must be between 0 and 1439")
    _require_positive("duration_minutes", duration_minutes)
    return min(1440, start_minute + duration_minutes)


def slots_overlap(
    first_start: int, first_duration: int, second_start: int, second_duration: int
) -> bool:
    """Whether two loading slots on one bay overlap in time."""
    first_end = slot_end_minute(first_start, first_duration)
    second_end = slot_end_minute(second_start, second_duration)
    return first_start < second_end and second_start < first_end
