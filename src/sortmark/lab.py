"""Output quality lab: custody, verdicts, certificates, claims.

Measured values are integers in basis points or parts per million
(1 bp = 100 ppm exactly); conversion rounds half-up once through
:mod:`sortmark.money`, the one rounding rule for the codebase. A
result is judged against the spec limit snapshotted onto it: inside
the limit it passes, inside the tolerance band beyond the limit it
is marginal, beyond the band it fails. Deviation is signed in the
measured unit (positive means over a maximum limit or under a
minimum limit, i.e. worse than contract) and also expressed in
basis points of the limit so parameters compare on one scale.

Buyer claims price the shortfall with a marginal deduction
schedule: the first 50 bp of excess is grace, then each further
basis point of excess deducts a rising share of the load value,
capped at the whole value. Every multi-step operation (custody
moves with dates, recording a result, issuing a certificate,
deciding a claim) runs in one transaction and moves status only
through the spec transitions.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError
from sortmark.money import div_half_up
from sortmark.money import require_non_negative as _require_non_negative

PPM_PER_BP = 100
BP_WHOLE = 10_000


def bp_to_ppm(value_bp: int) -> int:
    """Basis points to parts per million, exact (x100)."""
    _require_non_negative("value_bp", value_bp)
    return value_bp * PPM_PER_BP


def ppm_to_bp(value_ppm: int) -> int:
    """Parts per million to basis points, half-up (250 ppm = 3 bp)."""
    _require_non_negative("value_ppm", value_ppm)
    return div_half_up(value_ppm, PPM_PER_BP)


def convert_value(value: int, *, from_unit: str, to_unit: str) -> int:
    """Convert a measured value between ``bp`` and ``ppm``."""
    _require_non_negative("value", value)
    if from_unit not in ("bp", "ppm") or to_unit not in ("bp", "ppm"):
        raise ValidationError("unit must be bp or ppm")
    if from_unit == to_unit:
        return value
    if from_unit == "bp":
        return bp_to_ppm(value)
    return ppm_to_bp(value)


def deviation_value(measured: int, limit: int, *, direction: str = "max") -> int:
    """Signed excess over contract, in the measured unit.

    Positive is worse than the limit (over a maximum, under a
    minimum); negative is headroom inside the limit.
    """
    _require_non_negative("measured", measured)
    _require_non_negative("limit", limit)
    if direction == "max":
        return measured - limit
    if direction == "min":
        return limit - measured
    raise ValidationError("direction must be max or min")


def deviation_bp(deviation: int, limit: int) -> int:
    """Deviation as basis points of the limit, half-up, signed.

    A zero limit has no scale: any positive deviation reports the
    whole 10000 bp, headroom or exact compliance reports zero.
    """
    if isinstance(deviation, bool) or not isinstance(deviation, int):
        raise ValidationError("deviation must be an integer")
    _require_non_negative("limit", limit)
    if limit == 0:
        return BP_WHOLE if deviation > 0 else 0
    return div_half_up(deviation * BP_WHOLE, limit)


@dataclass(frozen=True)
class Verdict:
    """One measured value judged against one limit."""

    verdict: str
    deviation_value: int
    deviation_bp: int


def judge_result(
    measured: int,
    limit: int,
    *,
    direction: str = "max",
    tolerance: int = 0,
) -> Verdict:
    """Pass inside the limit, marginal inside tolerance, else fail."""
    _require_non_negative("tolerance", tolerance)
    deviation = deviation_value(measured, limit, direction=direction)
    if deviation <= 0:
        verdict = "pass"
    elif deviation <= tolerance:
        verdict = "marginal"
    else:
        verdict = "fail"
    return Verdict(
        verdict=verdict,
        deviation_value=deviation,
        deviation_bp=deviation_bp(deviation, limit),
    )
