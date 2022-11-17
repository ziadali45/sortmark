"""Emission and noise logic: limits, classification, escalation.

A reading is compared with its permit limit in integer milli-units.
Bands are decided by cross-multiplication, never floats: at or below
80% of the limit is compliant, up to the limit is a warning, up to
150% is a breach, and beyond that severe. Repeated breaches of one
parameter escalate to an incident-worthy flag so operations can open
an incident record with the evidence attached.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sortmark.errors import ValidationError

WARNING_BP = 8_000
SEVERE_BP = 15_000
ESCALATION_BREACHES = 3
ESCALATION_WINDOW = 5


def _require_reading(value_milli: int, limit_milli: int) -> None:
    if isinstance(value_milli, bool) or not isinstance(value_milli, int) or value_milli < 0:
        raise ValidationError("value_milli must be a non-negative integer")
    if isinstance(limit_milli, bool) or not isinstance(limit_milli, int) or limit_milli < 1:
        raise ValidationError("limit_milli must be a positive integer")


def utilisation_bp(value_milli: int, limit_milli: int) -> int:
    """Reading as basis points of its limit, floored; may exceed 10000."""
    _require_reading(value_milli, limit_milli)
    return value_milli * 10_000 // limit_milli


def exceedance_bp(value_milli: int, limit_milli: int) -> int:
    """How far above the limit a reading sits, in basis points."""
    _require_reading(value_milli, limit_milli)
    if value_milli <= limit_milli:
        return 0
    return (value_milli - limit_milli) * 10_000 // limit_milli


def classify_reading(value_milli: int, limit_milli: int) -> str:
    """Band a reading: compliant, warning, breach or severe."""
    _require_reading(value_milli, limit_milli)
    scaled = value_milli * 10_000
    if scaled <= WARNING_BP * limit_milli:
        return "compliant"
    if value_milli <= limit_milli:
        return "warning"
    if scaled <= SEVERE_BP * limit_milli:
        return "breach"
    return "severe"


def is_breach(classification: str) -> bool:
    return classification in ("breach", "severe")


def rolling_average_milli(values: Sequence[int], window: int) -> int:
    """Mean of the last ``window`` values, rounded half-up.

    Fewer values than the window averages what exists; an empty
    series or a non-positive window is a caller error.
    """
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValidationError("window must be a positive integer")
    if not values:
        raise ValidationError("values must not be empty")
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValidationError("values must be non-negative integers")
    tail = values[-window:]
    return (sum(tail) * 2 + len(tail)) // (2 * len(tail))


def rolling_average_bp(values: Sequence[int], limit_milli: int, window: int) -> int:
    """Rolling mean expressed against the limit, in basis points."""
    return utilisation_bp(rolling_average_milli(values, window), limit_milli)


@dataclass(frozen=True)
class Escalation:
    """Whether recent readings of one parameter warrant an incident."""

    incident_worthy: bool
    breach_count: int
    severe_count: int
    considered: int
    reason: str


def escalation_for(classifications: Sequence[str]) -> Escalation:
    """Judge the most recent readings, newest last.

    Incident-worthy when any considered reading is severe, or at
    least three of the last five breached. Unknown labels are a
    caller error rather than silently ignored evidence.
    """
    known = {"compliant", "warning", "breach", "severe", "unclassified"}
    for label in classifications:
        if label not in known:
            raise ValidationError(f"unknown classification {label}")
    recent = list(classifications[-ESCALATION_WINDOW:])
    breaches = sum(1 for label in recent if is_breach(label))
    severe = sum(1 for label in recent if label == "severe")
    if severe:
        return Escalation(True, breaches, severe, len(recent), "severe reading")
    if breaches >= ESCALATION_BREACHES:
        return Escalation(True, breaches, severe, len(recent), "repeated breaches")
    return Escalation(False, breaches, severe, len(recent), "within tolerance")


def noise_exceedance_tenths(decibel_tenths: int, limit_tenths: int) -> int:
    """Tenths of a decibel above the boundary limit; 0 when inside."""
    if isinstance(decibel_tenths, bool) or not isinstance(decibel_tenths, int):
        raise ValidationError("decibel_tenths must be an integer")
    if isinstance(limit_tenths, bool) or not isinstance(limit_tenths, int) or limit_tenths < 1:
        raise ValidationError("limit_tenths must be a positive integer")
    return max(0, decibel_tenths - limit_tenths)


def classify_noise(decibel_tenths: int, limit_tenths: int) -> str:
    """Band noise: compliant, warning within 3 dB under, breach, severe.

    Three decibels is a doubling of sound energy, so a reading more
    than 3 dB over the limit is severe rather than a plain breach.
    """
    exceedance = noise_exceedance_tenths(decibel_tenths, limit_tenths)
    if exceedance > 30:
        return "severe"
    if exceedance > 0:
        return "breach"
    if limit_tenths - decibel_tenths <= 30:
        return "warning"
    return "compliant"
