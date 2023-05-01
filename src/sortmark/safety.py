"""Safety operations: permits, risk scoring, incident actions, LOTO.

Risk is the five-by-five matrix product, banded low/medium/high/
extreme at fixed cut points so a score always reproduces from its
two axes. Incident severity scoring weights the recorded severity
with injuries and lost days, capped so one bad event cannot swamp
the scale. Permits are issued and closed atomically with their
status transition, refuse overlapping active permits for the same
equipment and type, and expire by sweep once their window passes.
Lockout-tagout refuses a second applied lock on one machine and
moves the equipment to maintenance and back in the same transaction
as the lock itself. Inspection, drill, PPE and training operations
and the aggregate reports live in :mod:`sortmark.safety_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

SEVERITY_BASE = {"minor": 10, "major": 40, "critical": 100}
SEVERITY_CAP = 200


def _matrix_axis(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
        raise ValidationError(f"{name} must be an integer between 1 and 5")
    return value


def risk_score(likelihood: int, consequence: int) -> int:
    """Five-by-five matrix product, 1..25."""
    return _matrix_axis("likelihood", likelihood) * _matrix_axis("consequence", consequence)


def risk_band(score: int) -> str:
    """Band for a matrix score: 1-4 low, 5-9 medium, 10-16 high."""
    if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 25:
        raise ValidationError("score must be an integer between 1 and 25")
    if score <= 4:
        return "low"
    if score <= 9:
        return "medium"
    if score <= 16:
        return "high"
    return "extreme"


def incident_severity_score(
    severity: str, *, injuries: int = 0, lost_days: int = 0, near_miss: bool = False
) -> int:
    """Exact severity score for one incident, capped at 200.

    Base by recorded severity (minor 10, major 40, critical 100),
    plus 15 per injury and 2 per lost day. A near miss with no
    injury scores half its base, floored: it still counts, but an
    event that hurt nobody never outranks one that did at the same
    recorded severity.
    """
    if severity not in SEVERITY_BASE:
        raise ValidationError(f"severity must be one of {', '.join(SEVERITY_BASE)}")
    require_non_negative("injuries", injuries)
    require_non_negative("lost_days", lost_days)
    score = SEVERITY_BASE[severity] + 15 * injuries + 2 * lost_days
    if near_miss and injuries == 0:
        score = SEVERITY_BASE[severity] // 2 + 2 * lost_days
    return min(score, SEVERITY_CAP)


def severity_band(score: int) -> str:
    """Reporting band for a severity score."""
    require_non_negative("score", score)
    if score < 25:
        return "minor"
    if score < 75:
        return "major"
    if score < 150:
        return "critical"
    return "catastrophic"


def permit_blockers(permit: dict[str, object], on_date: str) -> tuple[str, ...]:
    """Reasons a permit does not authorise work on ``on_date``."""
    require_date("on_date", on_date)
    blockers: list[str] = []
    if permit["status"] != "active":
        blockers.append(f"permit {permit['code']} is {permit['status']}, not active")
    if str(permit["valid_from"]) > on_date:
        blockers.append(f"permit {permit['code']} is not valid until {permit['valid_from']}")
    if str(permit["valid_to"]) < on_date:
        blockers.append(f"permit {permit['code']} expired {permit['valid_to']}")
    return tuple(blockers)


def issue_permit(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue a permit straight to active, window and overlap checked.

    The facility must be active, named equipment must sit at that
    facility, and no other active or suspended permit of the same
    type may already cover the same equipment over an overlapping
    window: two hot-work permits on one baler is exactly the
    confusion the permit exists to prevent. Creation and the move
    to ``active`` commit or roll back together.
    """
    facility = get_record(store, registry, "facility", int(str(values["facility_id"])))
    if facility["status"] != "active":
        raise ConflictError(f"facility {facility['code']} is {facility['status']}")
    valid_from = require_date("valid_from", values["valid_from"])
    valid_to = require_date("valid_to", values["valid_to"])
    if valid_to < valid_from:
        raise ValidationError("valid_to must not be before valid_from")
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared["valid_from"] = valid_from
    prepared["valid_to"] = valid_to
    prepared.setdefault("issued_on", valid_from)
    equipment_id = values.get("equipment_id")
    if equipment_id is not None:
        equipment = get_record(store, registry, "equipment", int(str(equipment_id)))
        if row_int(equipment, "facility_id") != row_int(facility, "id"):
            raise ConflictError(f"equipment {equipment['code']} is not at the permit facility")
        overlap = store.query_one(
            "SELECT code FROM safety_permits WHERE equipment_id = ? "
            "AND permit_type = ? AND status IN ('active', 'suspended') "
            "AND valid_from <= ? AND valid_to >= ? ORDER BY id LIMIT 1",
            (
                int(str(equipment_id)),
                str(values.get("permit_type") or "general"),
                valid_to,
                valid_from,
            ),
        )
        if overlap is not None:
            raise ConflictError(
                f"permit {overlap['code']} already covers this equipment "
                f"for {values.get('permit_type') or 'general'} work in that window"
            )
    with store.transaction():
        permit = create_record(store, registry, "safety-permit", prepared, actor=actor)
        return transition_record(
            store, registry, "safety-permit", row_int(permit, "id"), "active", actor=actor
        )


def close_permit(
    store: Store,
    registry: SpecRegistry,
    permit_id: int,
    *,
    closed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Close an active or suspended permit, stamping the date."""
    require_date("closed_on", closed_on)
    permit = get_record(store, registry, "safety-permit", permit_id)
    if closed_on < str(permit["valid_from"]):
        raise ValidationError("closed_on must not be before valid_from")
    with store.transaction():
        update_record(
            store,
            registry,
            "safety-permit",
            permit_id,
            {"closed_on": closed_on},
            actor=actor,
        )
        return transition_record(store, registry, "safety-permit", permit_id, "closed", actor=actor)


def expire_permits(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> list[dict[str, object]]:
    """Expire active/suspended permits whose window has passed."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id FROM safety_permits WHERE status IN ('active', 'suspended') "
        "AND valid_to < ? ORDER BY valid_to, id",
        (on_date,),
    )
    expired: list[dict[str, object]] = []
    with store.transaction():
        for row in rows:
            expired.append(
                transition_record(
                    store,
                    registry,
                    "safety-permit",
                    row_int(row, "id"),
                    "expired",
                    actor=actor,
                )
            )
    return expired


def assess_risk(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a risk assessment with score and band computed, not typed.

    The review date must fall after the assessment date, and named
    equipment must sit at the assessed facility. The record starts
    as a draft; approval is a separate, dated decision.
    """
    likelihood = _matrix_axis("likelihood", int(str(values.get("likelihood") or 1)))
    consequence = _matrix_axis("consequence", int(str(values.get("consequence") or 1)))
    assessed_on = require_date("assessed_on", values["assessed_on"])
    review_on = require_date("review_on", values["review_on"])
    if review_on <= assessed_on:
        raise ValidationError("review_on must be after assessed_on")
    if values.get("equipment_id") is not None:
        equipment = get_record(store, registry, "equipment", int(str(values["equipment_id"])))
        if row_int(equipment, "facility_id") != int(str(values["facility_id"])):
            raise ConflictError(f"equipment {equipment['code']} is not at the assessed facility")
    score = risk_score(likelihood, consequence)
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared.update(
        likelihood=likelihood,
        consequence=consequence,
        risk_score=score,
        band=risk_band(score),
        assessed_on=assessed_on,
        review_on=review_on,
    )
    return create_record(store, registry, "risk-assessment", prepared, actor=actor)


def approve_risk_assessment(
    store: Store,
    registry: SpecRegistry,
    assessment_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Approve a draft assessment whose review date has not passed."""
    require_date("on_date", on_date)
    assessment = get_record(store, registry, "risk-assessment", assessment_id)
    if str(assessment["review_on"]) < on_date:
        raise ConflictError(
            f"risk assessment {assessment['code']} review date {assessment['review_on']} has passed"
        )
    return transition_record(
        store, registry, "risk-assessment", assessment_id, "approved", actor=actor
    )


def expire_risk_assessments(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> list[dict[str, object]]:
    """Expire approved assessments past their review date."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id FROM risk_assessments WHERE status = 'approved' "
        "AND review_on < ? ORDER BY review_on, id",
        (on_date,),
    )
    expired: list[dict[str, object]] = []
    with store.transaction():
        for row in rows:
            expired.append(
                transition_record(
                    store,
                    registry,
                    "risk-assessment",
                    row_int(row, "id"),
                    "expired",
                    actor=actor,
                )
            )
    return expired


def report_hazard(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a hazard, checking any linked assessment is live.

    A hazard tied to a risk assessment inherits that assessment's
    facility: a mismatch means one of the two records is wrong, and
    the hazard is refused rather than filed against the wrong plant.
    """
    if values.get("risk_assessment_id") is not None:
        assessment = get_record(
            store, registry, "risk-assessment", int(str(values["risk_assessment_id"]))
        )
        if assessment["status"] not in ("draft", "approved"):
            raise ConflictError(f"risk assessment {assessment['code']} is {assessment['status']}")
        if row_int(assessment, "facility_id") != int(str(values["facility_id"])):
            raise ConflictError(f"risk assessment {assessment['code']} is for another facility")
    if values.get("equipment_id") is not None:
        equipment = get_record(store, registry, "equipment", int(str(values["equipment_id"])))
        if row_int(equipment, "facility_id") != int(str(values["facility_id"])):
            raise ConflictError(f"equipment {equipment['code']} is not at the hazard facility")
    prepared = {key: value for key, value in values.items() if value is not None}
    return create_record(store, registry, "hazard", prepared, actor=actor)


def create_incident_action(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Open a corrective action on a live incident.

    A closed incident takes no new actions, and the due date cannot
    predate the incident report: both would file work nobody can
    ever close out honestly.
    """
    incident = get_record(store, registry, "incident", int(str(values["incident_id"])))
    if incident["status"] == "closed":
        raise ConflictError(f"incident {incident['code']} is closed")
    due_on = require_date("due_on", values["due_on"])
    if due_on < str(incident["reported_on"]):
        raise ValidationError("due_on must not be before the incident was reported")
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared["due_on"] = due_on
    return create_record(store, registry, "incident-action", prepared, actor=actor)


def complete_incident_action(
    store: Store,
    registry: SpecRegistry,
    action_id: int,
    *,
    completed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete an action, stamping the date in the same transaction."""
    require_date("completed_on", completed_on)
    action = get_record(store, registry, "incident-action", action_id)
    incident = get_record(store, registry, "incident", row_int(action, "incident_id"))
    if completed_on < str(incident["reported_on"]):
        raise ValidationError("completed_on must not be before the incident was reported")
    with store.transaction():
        update_record(
            store,
            registry,
            "incident-action",
            action_id,
            {"completed_on": completed_on},
            actor=actor,
        )
        return transition_record(store, registry, "incident-action", action_id, "done", actor=actor)


def overdue_actions_sweep(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> list[dict[str, object]]:
    """Move open/in-progress actions past their due date to overdue."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id FROM incident_actions WHERE status IN ('open', 'in_progress') "
        "AND due_on < ? ORDER BY due_on, id",
        (on_date,),
    )
    swept: list[dict[str, object]] = []
    with store.transaction():
        for row in rows:
            swept.append(
                transition_record(
                    store,
                    registry,
                    "incident-action",
                    row_int(row, "id"),
                    "overdue",
                    actor=actor,
                )
            )
    return swept


def open_action_count(store: Store, incident_id: int) -> int:
    """Actions on one incident that are neither done nor cancelled."""
    return int(
        str(
            store.scalar(
                "SELECT COUNT(*) FROM incident_actions WHERE incident_id = ? "
                "AND status IN ('open', 'in_progress', 'overdue')",
                (incident_id,),
            )
        )
    )


def resolve_incident(
    store: Store,
    registry: SpecRegistry,
    incident_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Resolve an incident only once every action is closed out."""
    incident = get_record(store, registry, "incident", incident_id)
    outstanding = open_action_count(store, incident_id)
    if outstanding:
        raise ConflictError(f"incident {incident['code']} still has {outstanding} open action(s)")
    return transition_record(store, registry, "incident", incident_id, "resolved", actor=actor)


def active_lockout(store: Store, equipment_id: int) -> dict[str, object] | None:
    """The applied lockout on one machine, if any."""
    return store.query_one(
        "SELECT * FROM lockout_tagouts WHERE equipment_id = ? AND status = 'applied' "
        "ORDER BY id LIMIT 1",
        (equipment_id,),
    )


def apply_lockout(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Lock a machine out and move it to maintenance, atomically.

    A second applied lock on the same equipment is refused: the
    first lock owns the machine until its holder releases it. The
    equipment status change rides in the same transaction, so a
    failed lock never strands a machine in maintenance (or the
    reverse, a locked machine still showing operational).
    """
    equipment_id = int(str(values["equipment_id"]))
    equipment = get_record(store, registry, "equipment", equipment_id)
    existing = active_lockout(store, equipment_id)
    if existing is not None:
        raise ConflictError(
            f"equipment {equipment['code']} is already locked out by {existing['code']}"
        )
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared["applied_on"] = require_date("applied_on", values["applied_on"])
    with store.transaction():
        lockout = create_record(store, registry, "lockout-tagout", prepared, actor=actor)
        if equipment["status"] == "operational":
            transition_record(
                store, registry, "equipment", equipment_id, "maintenance", actor=actor
            )
        return lockout


def release_lockout(
    store: Store,
    registry: SpecRegistry,
    lockout_id: int,
    *,
    released_on: str,
    released_by: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Release a lock and return the machine to service, atomically.

    The release cannot predate the application, and the equipment
    only returns to operational when no other applied lock remains
    on it.
    """
    require_date("released_on", released_on)
    lockout = get_record(store, registry, "lockout-tagout", lockout_id)
    if released_on < str(lockout["applied_on"]):
        raise ValidationError("released_on must not be before applied_on")
    equipment_id = row_int(lockout, "equipment_id")
    with store.transaction():
        update_record(
            store,
            registry,
            "lockout-tagout",
            lockout_id,
            {"released_on": released_on, "released_by": released_by},
            actor=actor,
        )
        released = transition_record(
            store, registry, "lockout-tagout", lockout_id, "released", actor=actor
        )
        equipment = get_record(store, registry, "equipment", equipment_id)
        if equipment["status"] == "maintenance" and active_lockout(store, equipment_id) is None:
            transition_record(
                store, registry, "equipment", equipment_id, "operational", actor=actor
            )
        return released
