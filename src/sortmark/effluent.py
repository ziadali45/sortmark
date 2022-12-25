"""Effluent logic: sample compliance and retest scheduling.

Most parameters have a single ceiling limit in milli-units. pH is
the exception: it must stay inside a band (6.5 to 9.0 by default),
so both a low and a high reading are noncompliant. A sample within
10% of its ceiling is marginal and earns a routine retest; a
noncompliant sample earns a prompt one. Retest dates are exact
calendar arithmetic on the sampled date.
"""

from __future__ import annotations

from datetime import date, timedelta

from sortmark.emissions import utilisation_bp
from sortmark.errors import ValidationError
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record

PH_MIN_MILLI = 6_500
PH_MAX_MILLI = 9_000
MARGINAL_BP = 9_000
RETEST_DAYS = {"noncompliant": 7, "marginal": 30, "compliant": 0}


def classify_effluent(parameter: str, value_milli: int, limit_milli: int) -> str:
    """Band a sample: compliant, marginal or noncompliant."""
    if isinstance(value_milli, bool) or not isinstance(value_milli, int) or value_milli < 0:
        raise ValidationError("value_milli must be a non-negative integer")
    if parameter == "ph":
        if value_milli < PH_MIN_MILLI or value_milli > PH_MAX_MILLI:
            return "noncompliant"
        if value_milli <= PH_MIN_MILLI + 300 or value_milli >= PH_MAX_MILLI - 300:
            return "marginal"
        return "compliant"
    if isinstance(limit_milli, bool) or not isinstance(limit_milli, int) or limit_milli < 1:
        raise ValidationError("limit_milli must be a positive integer")
    if value_milli > limit_milli:
        return "noncompliant"
    if value_milli * 10_000 > MARGINAL_BP * limit_milli:
        return "marginal"
    return "compliant"


def effluent_exceedance_bp(parameter: str, value_milli: int, limit_milli: int) -> int:
    """Basis points beyond the limit; for pH, beyond the nearer band edge."""
    if parameter == "ph":
        if value_milli > PH_MAX_MILLI:
            return (value_milli - PH_MAX_MILLI) * 10_000 // PH_MAX_MILLI
        if value_milli < PH_MIN_MILLI:
            return (PH_MIN_MILLI - value_milli) * 10_000 // PH_MIN_MILLI
        return 0
    if value_milli <= limit_milli:
        return 0
    return utilisation_bp(value_milli - limit_milli, limit_milli)


def retest_due_on(sampled_on: str, classification: str) -> str:
    """Retest date for a classification; empty when none is owed."""
    if classification not in RETEST_DAYS:
        raise ValidationError(f"unknown classification {classification}")
    days = RETEST_DAYS[classification]
    if days == 0:
        return ""
    try:
        sampled = date.fromisoformat(sampled_on)
    except ValueError:
        raise ValidationError(f"sampled_on must be an ISO date, got {sampled_on}") from None
    return (sampled + timedelta(days=days)).isoformat()


def assess_sample(
    store: Store,
    registry: SpecRegistry,
    sample_id: int,
    *,
    actor: str = "cli",
) -> tuple[dict[str, object], str]:
    """Classify a recorded sample, move its status, set retest date.

    Marginal samples count as compliant for status purposes but
    still carry a retest date; noncompliant samples move to
    noncompliant and owe a retest within seven days.
    """
    sample = get_record(store, registry, "effluent-sample", sample_id)
    classification = classify_effluent(
        str(sample["parameter"]),
        int(str(sample["value_milli"])),
        int(str(sample["limit_milli"])),
    )
    target = "noncompliant" if classification == "noncompliant" else "compliant"
    due = retest_due_on(str(sample["sampled_on"]), classification)
    with store.transaction():
        transition_record(store, registry, "effluent-sample", sample_id, target, actor=actor)
        updated = update_record(
            store, registry, "effluent-sample", sample_id, {"retest_due_on": due}, actor=actor
        )
    return updated, classification


def record_sample(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> tuple[dict[str, object], str]:
    """Store a sample and assess it in one step."""
    classify_effluent(
        str(values.get("parameter", "")),
        int(str(values.get("value_milli", 0))),
        int(str(values.get("limit_milli", 0))),
    )
    with store.transaction():
        sample = create_record(store, registry, "effluent-sample", dict(values), actor=actor)
        return assess_sample(store, registry, int(str(sample["id"])), actor=actor)


def schedule_retest(
    store: Store,
    registry: SpecRegistry,
    sample_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Move a noncompliant sample to retest_pending."""
    return transition_record(
        store, registry, "effluent-sample", sample_id, "retest_pending", actor=actor
    )


def overdue_retests(store: Store, on_date: str) -> list[dict[str, object]]:
    """Samples whose retest date has passed without resolution."""
    return store.query(
        "SELECT id, code, facility_id, parameter, sampled_on, retest_due_on, status "
        "FROM effluent_samples "
        "WHERE retest_due_on != '' AND retest_due_on < date(?) "
        "AND status IN ('noncompliant', 'retest_pending', 'compliant') "
        "ORDER BY retest_due_on, code",
        (on_date,),
    )
