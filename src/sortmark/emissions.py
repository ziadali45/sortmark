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
from sortmark.money import ratio_bp
from sortmark.records import create_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record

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
    return ratio_bp(value_milli, limit_milli)


def exceedance_bp(value_milli: int, limit_milli: int) -> int:
    """How far above the limit a reading sits, in basis points."""
    _require_reading(value_milli, limit_milli)
    if value_milli <= limit_milli:
        return 0
    return ratio_bp(value_milli - limit_milli, limit_milli)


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


def record_emission(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Store a reading with its classification computed, not supplied."""
    classification = classify_reading(
        int(str(values.get("value_milli", 0))), int(str(values.get("limit_milli", 0)))
    )
    prepared = dict(values)
    prepared["classification"] = classification
    return create_record(store, registry, "emission-reading", prepared, actor=actor)


def reclassify_emission(
    store: Store,
    registry: SpecRegistry,
    reading_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Recompute a stored classification, e.g. after a limit change."""
    rows = store.query(
        "SELECT value_milli, limit_milli FROM emission_readings WHERE id = ?", (reading_id,)
    )
    if not rows:
        raise ValidationError(f"emission-reading {reading_id} not found")
    classification = classify_reading(
        int(str(rows[0]["value_milli"])), int(str(rows[0]["limit_milli"]))
    )
    return update_record(
        store,
        registry,
        "emission-reading",
        reading_id,
        {"classification": classification},
        actor=actor,
    )


def recent_classifications(
    store: Store, facility_id: int, parameter: str, limit: int = ESCALATION_WINDOW
) -> list[str]:
    """Latest classifications for one parameter, oldest first."""
    if limit < 1:
        raise ValidationError("limit must be a positive integer")
    rows = store.query(
        "SELECT classification FROM emission_readings "
        "WHERE facility_id = ? AND parameter = ? AND status != 'void' "
        "ORDER BY measured_on DESC, id DESC LIMIT ?",
        (facility_id, parameter, limit),
    )
    return [str(row["classification"]) for row in reversed(rows)]


def emission_escalation(store: Store, facility_id: int, parameter: str) -> Escalation:
    """Escalation judgement from the stored readings of a parameter."""
    return escalation_for(recent_classifications(store, facility_id, parameter))


def recent_values_milli(store: Store, facility_id: int, parameter: str, limit: int) -> list[int]:
    """Latest raw values for one parameter, oldest first."""
    if limit < 1:
        raise ValidationError("limit must be a positive integer")
    rows = store.query(
        "SELECT value_milli FROM emission_readings "
        "WHERE facility_id = ? AND parameter = ? AND status != 'void' "
        "ORDER BY measured_on DESC, id DESC LIMIT ?",
        (facility_id, parameter, limit),
    )
    return [int(str(row["value_milli"])) for row in reversed(rows)]


def record_noise(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> tuple[dict[str, object], str]:
    """Store a noise reading and return it with its band.

    Noise has no classification column, so the band is derived on
    read; returning it here saves the caller recomputing it.
    """
    band = classify_noise(
        int(str(values.get("decibel_tenths", 0))),
        int(str(values.get("limit_tenths", 700))),
    )
    reading = create_record(store, registry, "noise-reading", dict(values), actor=actor)
    return reading, band
