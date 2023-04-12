"""Emission and noise records: storage, escalation and history.

Classification bands and rolling means live in
:mod:`sortmark.emission_rules`. Repeated breaches of one parameter
escalate to an incident-worthy flag so operations can open an
incident record with the evidence attached.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sortmark.emission_rules import classify_reading, is_breach
from sortmark.errors import ValidationError
from sortmark.records import create_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record

ESCALATION_BREACHES = 3
ESCALATION_WINDOW = 5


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
