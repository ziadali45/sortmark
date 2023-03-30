"""Sampling plans and events for inbound quality.

A sampling plan derives its sample count, sample size and interval
from the expected period tonnage band, then schedules sampling
events against loads and quality samples. Status only ever changes
through the transition engine, and every multi-step operation runs
in one transaction, so a failure part-way leaves no
half-activated plan behind.
"""

from __future__ import annotations

from datetime import date, timedelta

from sortmark.errors import ValidationError
from sortmark.money import require_non_negative

# (exclusive upper bound kg, samples per period, sample kg) bands.
SAMPLING_BANDS: tuple[tuple[int, int, int], ...] = (
    (10_000, 1, 25),
    (50_000, 2, 50),
    (200_000, 4, 50),
    (1_000_000, 8, 100),
)
TOP_BAND_SAMPLES = 16
TOP_BAND_SAMPLE_KG = 100


def sampling_band(expected_period_kg: int) -> tuple[int, int]:
    """``(samples_per_period, sample_kg)`` for an expected tonnage.

    Bands step up at 10, 50, 200 and 1000 tonnes per period. Zero
    expected tonnage needs no sampling at all; any positive tonnage
    gets at least one sample, so a small supplier is never unjudged.
    """
    require_non_negative("expected_period_kg", expected_period_kg)
    if expected_period_kg == 0:
        return (0, 0)
    for upper_kg, samples, sample_kg in SAMPLING_BANDS:
        if expected_period_kg < upper_kg:
            return (samples, sample_kg)
    return (TOP_BAND_SAMPLES, TOP_BAND_SAMPLE_KG)


def required_samples(expected_period_kg: int) -> int:
    """Samples required in a period at the expected tonnage."""
    return sampling_band(expected_period_kg)[0]


def sample_size_kg(expected_period_kg: int) -> int:
    """Kilograms per sample at the expected tonnage."""
    return sampling_band(expected_period_kg)[1]


def sampling_interval_days(period_days: int, samples_per_period: int) -> int:
    """Even spacing of samples across a period, in whole days.

    Floored, so the last sample still falls inside the period, and
    never below one day however many samples are required.
    """
    if isinstance(period_days, bool) or not isinstance(period_days, int) or period_days < 1:
        raise ValidationError("period_days must be a positive integer")
    require_non_negative("samples_per_period", samples_per_period)
    if samples_per_period == 0:
        return 0
    return max(1, period_days // samples_per_period)


def sampling_due_dates(start_on: str, interval_days: int, count: int) -> list[str]:
    """ISO due dates for ``count`` samples spaced ``interval_days``."""
    require_non_negative("count", count)
    if count == 0:
        return []
    if isinstance(interval_days, bool) or not isinstance(interval_days, int) or interval_days < 1:
        raise ValidationError("interval_days must be a positive integer")
    try:
        start = date.fromisoformat(start_on)
    except ValueError:
        raise ValidationError("start_on must be an ISO date (YYYY-MM-DD)") from None
    return [(start + timedelta(days=interval_days * index)).isoformat() for index in range(count)]
