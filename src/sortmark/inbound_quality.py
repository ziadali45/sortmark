"""Inbound quality logic: scorecards, audits, appeals, sampling.

A supplier scorecard aggregates decided loads (accepted, processed
or rejected) for one party at one facility over a period: counts and
kilograms are exact sums, contamination is the kilogram-weighted
mean in basis points and acceptance is the accepted share of decided
loads, both rounded half-up exactly once through ``money``. A
contamination audit raises findings that move through their own
lifecycle; an audit cannot complete while a critical finding is
still open. A rejection appeal contests a rejected load: the fee is
priced from net weight plus a flat charge, and deciding the appeal
records the outcome and the exact fee reversal in cents. A sampling
plan derives its sample count, sample size and interval from the
expected period tonnage band, then schedules sampling events against
loads and quality samples.

Status only ever changes through the transition engine, and every
multi-step operation runs in one transaction, so a failure part-way
leaves no half-published scorecard, half-decided appeal or
half-activated plan behind.
"""

from __future__ import annotations

from collections.abc import Iterable

from sortmark.errors import ValidationError
from sortmark.money import BP_WHOLE, div_half_up, require_non_negative

# (exclusive upper bound kg, samples per period, sample kg) bands.
SAMPLING_BANDS: tuple[tuple[int, int, int], ...] = (
    (10_000, 1, 25),
    (50_000, 2, 50),
    (200_000, 4, 50),
    (1_000_000, 8, 100),
)
TOP_BAND_SAMPLES = 16
TOP_BAND_SAMPLE_KG = 100

# (grade, max contamination bp, min acceptance bp), best first.
GRADE_BANDS: tuple[tuple[str, int, int], ...] = (
    ("a", 500, 9_500),
    ("b", 1_000, 9_000),
    ("c", 2_000, 8_000),
)


def weighted_contamination_bp(pairs: Iterable[tuple[int, int]]) -> int:
    """Kilogram-weighted mean contamination in basis points.

    Each pair is ``(net_kg, contamination_bp)``. The weighted sum is
    divided once, half-up, so the result is reproducible from the
    stored loads. No weight means no measurement: zero.
    """
    weighted = 0
    total_kg = 0
    for net_kg, contamination_bp in pairs:
        require_non_negative("net_kg", net_kg)
        if isinstance(contamination_bp, bool) or not 0 <= contamination_bp <= BP_WHOLE:
            raise ValidationError("contamination_bp must be between 0 and 10000")
        weighted += net_kg * contamination_bp
        total_kg += net_kg
    if total_kg == 0:
        return 0
    return div_half_up(weighted, total_kg)


def rate_bp(part: int, total: int) -> int:
    """Exact half-up basis-point rate; zero total reports zero."""
    require_non_negative("part", part)
    require_non_negative("total", total)
    if part > total:
        raise ValidationError(f"part ({part}) cannot exceed total ({total})")
    if total == 0:
        return 0
    return div_half_up(part * BP_WHOLE, total)


def acceptance_bp(accepted_count: int, decided_count: int) -> int:
    """Accepted share of decided loads in basis points, half-up."""
    return rate_bp(accepted_count, decided_count)


def rejection_bp(rejected_count: int, decided_count: int) -> int:
    """Rejected share of decided loads in basis points, half-up."""
    return rate_bp(rejected_count, decided_count)


def grade_for(contamination_bp: int, acceptance_rate_bp: int) -> str:
    """Scorecard grade from contamination and acceptance bands.

    Both measures must meet a band: a clean supplier who is often
    rejected for other reasons does not grade ``a``, and neither
    does an always-accepted supplier with dirty loads.
    """
    if isinstance(contamination_bp, bool) or not 0 <= contamination_bp <= BP_WHOLE:
        raise ValidationError("contamination_bp must be between 0 and 10000")
    if isinstance(acceptance_rate_bp, bool) or not 0 <= acceptance_rate_bp <= BP_WHOLE:
        raise ValidationError("acceptance_bp must be between 0 and 10000")
    for grade, max_contamination, min_acceptance in GRADE_BANDS:
        if contamination_bp <= max_contamination and acceptance_rate_bp >= min_acceptance:
            return grade
    return "d"


def classify_contamination(contamination_bp: int, target_bp: int, reject_bp: int) -> str:
    """Where a reading sits against a material's target/reject limits."""
    for name, value in (
        ("contamination_bp", contamination_bp),
        ("target_bp", target_bp),
        ("reject_bp", reject_bp),
    ):
        if isinstance(value, bool) or not 0 <= value <= BP_WHOLE:
            raise ValidationError(f"{name} must be between 0 and 10000")
    if target_bp > reject_bp:
        raise ValidationError(f"target_bp ({target_bp}) cannot exceed reject_bp ({reject_bp})")
    if contamination_bp > reject_bp:
        return "above_reject"
    if contamination_bp > target_bp:
        return "above_target"
    return "within_target"
