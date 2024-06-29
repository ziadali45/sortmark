"""Emission and noise records: storage and stored-reading history.

Classification bands, rolling means and escalation rules live in
:mod:`sortmark.emission_rules`; this module applies them to stored
readings so operations can open an incident record with the
evidence attached.
"""

from __future__ import annotations

from sortmark.emission_rules import (
    ESCALATION_WINDOW,
    Escalation,
    classify_noise,
    classify_reading,
    escalation_for,
)
from sortmark.errors import NotFoundError, ValidationError
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record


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
        raise NotFoundError(f"emission-reading {reading_id} not found")
    classification = classify_reading(
        row_int(rows[0], "value_milli"), row_int(rows[0], "limit_milli")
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
    return [row_int(row, "value_milli") for row in reversed(rows)]


def record_noise(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Store a noise reading and return it with its band.

    Noise has no classification column, so the band is derived on
    read; returning it here saves the caller recomputing it. The
    shape matches every other record operation: a dict.
    """
    band = classify_noise(
        int(str(values.get("decibel_tenths", 0))),
        int(str(values.get("limit_tenths", 700))),
    )
    reading = create_record(store, registry, "noise-reading", dict(values), actor=actor)
    return {"reading": reading, "band": band}
