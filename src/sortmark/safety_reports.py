"""Safety completion operations and compliance reports.

Inspection and drill scores are basis points through
:mod:`sortmark.money`, floored so a reported score never overstates
performance. Completing an inspection below the pass threshold
raises a hazard in the same transaction: a failed inspection that
files no follow-up is just paperwork. PPE totals are exact integer
cents (quantity times unit cost). Aggregate figures are computed in
SQL; the only Python arithmetic is the exact basis-point and
average divisions, so every reported figure reproduces from the
stored rows.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import BP_WHOLE, div_half_up, ratio_bp, require_non_negative
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import add_days, require_date

INSPECTION_PASS_BP = 8000
INSPECTION_CRITICAL_BP = 5000


def inspection_score_bp(items_passed: int, items_total: int) -> int:
    """Passed share of inspected items in bp, floored."""
    require_non_negative("items_passed", items_passed)
    if isinstance(items_total, bool) or not isinstance(items_total, int) or items_total <= 0:
        raise ValidationError("items_total must be a positive integer")
    if items_passed > items_total:
        raise ValidationError("items_passed must not exceed items_total")
    return ratio_bp(items_passed, items_total)


def drill_compliance_bp(participants: int, expected_participants: int) -> int:
    """Turnout share in bp, floored and capped at 10000.

    Extra attendees beyond the expected roster are welcome on the
    day but do not inflate compliance past 100%.
    """
    require_non_negative("participants", participants)
    require_non_negative("expected_participants", expected_participants)
    return min(ratio_bp(participants, expected_participants), BP_WHOLE)


def complete_inspection(
    store: Store,
    registry: SpecRegistry,
    inspection_id: int,
    *,
    completed_on: str,
    items_total: int,
    items_passed: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete an in-progress inspection and score it exactly.

    Below the 80% pass threshold a hazard is raised against the
    facility (and equipment, when named) in the same transaction,
    severity major below 50% and minor otherwise, so the follow-up
    exists before the inspection can be filed away.
    """
    require_date("completed_on", completed_on)
    score_bp = inspection_score_bp(items_passed, items_total)
    inspection = get_record(store, registry, "safety-inspection", inspection_id)
    if completed_on < str(inspection["scheduled_on"]):
        raise ValidationError("completed_on must not be before scheduled_on")
    with store.transaction():
        update_record(
            store,
            registry,
            "safety-inspection",
            inspection_id,
            {
                "completed_on": completed_on,
                "items_total": items_total,
                "items_passed": items_passed,
                "score_bp": score_bp,
            },
            actor=actor,
        )
        completed = transition_record(
            store, registry, "safety-inspection", inspection_id, "completed", actor=actor
        )
        hazard: dict[str, object] | None = None
        if score_bp < INSPECTION_PASS_BP:
            hazard_values: dict[str, object] = {
                "code": f"{inspection['code']}-HZ",
                "facility_id": row_int(inspection, "facility_id"),
                "title": f"Inspection {inspection['code']} scored {score_bp} bp",
                "category": "other",
                "severity": "major" if score_bp < INSPECTION_CRITICAL_BP else "minor",
                "identified_on": completed_on,
            }
            if inspection["equipment_id"] is not None:
                hazard_values["equipment_id"] = row_int(inspection, "equipment_id")
            hazard = create_record(store, registry, "hazard", hazard_values, actor=actor)
        return {
            "inspection": completed,
            "score_bp": score_bp,
            "passed": score_bp >= INSPECTION_PASS_BP,
            "hazard": hazard,
        }


def conduct_drill(
    store: Store,
    registry: SpecRegistry,
    drill_id: int,
    *,
    conducted_on: str,
    participants: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Conduct a scheduled/overdue drill and score turnout exactly."""
    require_date("conducted_on", conducted_on)
    require_non_negative("participants", participants)
    drill = get_record(store, registry, "safety-drill", drill_id)
    compliance_bp = drill_compliance_bp(participants, row_int(drill, "expected_participants"))
    with store.transaction():
        update_record(
            store,
            registry,
            "safety-drill",
            drill_id,
            {
                "conducted_on": conducted_on,
                "participants": participants,
                "compliance_bp": compliance_bp,
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "safety-drill", drill_id, "conducted", actor=actor
        )


def overdue_drills_sweep(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> list[dict[str, object]]:
    """Mark scheduled drills whose date has passed as overdue."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id FROM safety_drills WHERE status = 'scheduled' "
        "AND scheduled_on < ? ORDER BY scheduled_on, id",
        (on_date,),
    )
    swept: list[dict[str, object]] = []
    with store.transaction():
        for row in rows:
            swept.append(
                transition_record(
                    store, registry, "safety-drill", row_int(row, "id"), "overdue", actor=actor
                )
            )
    return swept


def issue_ppe(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue PPE to an active user with the exact total computed.

    The total is quantity times unit cost in integer cents, stored
    alongside its inputs so spend reports reproduce exactly. An
    expiry before the issue date is refused.
    """
    user = get_record(store, registry, "user", int(str(values["user_id"])))
    if user["status"] != "active":
        raise ConflictError(f"user {user['code']} is {user['status']}, not active")
    issued_on = require_date("issued_on", values["issued_on"])
    expires_on = str(values.get("expires_on") or "")
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < issued_on:
            raise ValidationError("expires_on must not be before issued_on")
    quantity_value = values.get("quantity")
    quantity = 1 if quantity_value is None else int(str(quantity_value))
    require_non_negative("quantity", quantity)
    if quantity == 0:
        raise ValidationError("quantity must be at least 1")
    unit_cost = int(str(values.get("unit_cost_cents") or 0))
    require_non_negative("unit_cost_cents", unit_cost)
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared.update(
        issued_on=issued_on,
        quantity=quantity,
        unit_cost_cents=unit_cost,
        total_cents=quantity * unit_cost,
    )
    return create_record(store, registry, "ppe-issue", prepared, actor=actor)


def return_ppe(
    store: Store,
    registry: SpecRegistry,
    ppe_issue_id: int,
    *,
    returned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Return issued PPE, stamping the date in the same transaction."""
    require_date("returned_on", returned_on)
    issue = get_record(store, registry, "ppe-issue", ppe_issue_id)
    if returned_on < str(issue["issued_on"]):
        raise ValidationError("returned_on must not be before issued_on")
    with store.transaction():
        update_record(
            store,
            registry,
            "ppe-issue",
            ppe_issue_id,
            {"returned_on": returned_on},
            actor=actor,
        )
        return transition_record(
            store, registry, "ppe-issue", ppe_issue_id, "returned", actor=actor
        )


def complete_training(
    store: Store,
    registry: SpecRegistry,
    training_id: int,
    *,
    completed_on: str,
    expires_on: str,
    score_bp: int,
    pass_bp: int = 7000,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a training result: completed at/above pass, else failed.

    The expiry must fall after completion, and the score is stored
    either way so a failed attempt is evidence, not a blank.
    """
    require_date("completed_on", completed_on)
    require_date("expires_on", expires_on)
    if expires_on <= completed_on:
        raise ValidationError("expires_on must be after completed_on")
    if isinstance(score_bp, bool) or not isinstance(score_bp, int) or not 0 <= score_bp <= BP_WHOLE:
        raise ValidationError("score_bp must be between 0 and 10000")
    get_record(store, registry, "safety-training", training_id)
    target = "completed" if score_bp >= pass_bp else "failed"
    with store.transaction():
        update_record(
            store,
            registry,
            "safety-training",
            training_id,
            {"completed_on": completed_on, "expires_on": expires_on, "score_bp": score_bp},
            actor=actor,
        )
        return transition_record(
            store, registry, "safety-training", training_id, target, actor=actor
        )


def expire_trainings(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> list[dict[str, object]]:
    """Expire completed training whose validity has passed."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id FROM safety_trainings WHERE status = 'completed' "
        "AND expires_on != '' AND expires_on < ? ORDER BY expires_on, id",
        (on_date,),
    )
    expired: list[dict[str, object]] = []
    with store.transaction():
        for row in rows:
            expired.append(
                transition_record(
                    store,
                    registry,
                    "safety-training",
                    row_int(row, "id"),
                    "expired",
                    actor=actor,
                )
            )
    return expired


def permit_status_totals(store: Store) -> list[dict[str, object]]:
    """Permit count per lifecycle status."""
    return store.query(
        "SELECT status, COUNT(*) AS permits FROM safety_permits GROUP BY status ORDER BY status"
    )


def permits_expiring(
    store: Store, *, on_date: str, within_days: int = 7
) -> list[dict[str, object]]:
    """Active/suspended permits expiring within the window, soonest first."""
    require_date("on_date", on_date)
    require_non_negative("within_days", within_days)
    horizon = add_days("on_date", on_date, within_days)
    return store.query(
        "SELECT code, facility_id, equipment_id, permit_type, valid_to, status, "
        "CAST(julianday(valid_to) - julianday(?) AS INTEGER) AS days_left "
        "FROM safety_permits WHERE status IN ('active', 'suspended') "
        "AND valid_to >= ? AND valid_to <= ? ORDER BY valid_to, code",
        (on_date, on_date, horizon),
    )


def overdue_incident_actions(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Open actions past due, with exact days overdue, oldest first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT code, incident_id, owner_user_id, title, priority, due_on, status, "
        "CAST(julianday(?) - julianday(due_on) AS INTEGER) AS days_overdue "
        "FROM incident_actions WHERE status IN ('open', 'in_progress', 'overdue') "
        "AND due_on < ? ORDER BY due_on, code",
        (on_date, on_date),
    )


def risk_band_totals(store: Store) -> list[dict[str, object]]:
    """Approved assessment count and peak score per risk band."""
    return store.query(
        "SELECT band, COUNT(*) AS assessments, MAX(risk_score) AS peak_score "
        "FROM risk_assessments WHERE status = 'approved' "
        "GROUP BY band ORDER BY peak_score"
    )


def hazard_status_totals(store: Store) -> list[dict[str, object]]:
    """Hazard count per status and severity."""
    return store.query(
        "SELECT status, severity, COUNT(*) AS hazards FROM hazards "
        "GROUP BY status, severity ORDER BY status, severity"
    )


def active_lockouts(store: Store) -> list[dict[str, object]]:
    """Applied lockouts with the locked equipment code, oldest first."""
    return store.query(
        "SELECT l.code, l.equipment_id, e.code AS equipment_code, "
        "l.applied_by_user_id, l.reason, l.applied_on "
        "FROM lockout_tagouts l JOIN equipment e ON e.id = l.equipment_id "
        "WHERE l.status = 'applied' ORDER BY l.applied_on, l.code"
    )


def inspection_scores_by_facility(store: Store) -> list[dict[str, object]]:
    """Completed inspections and exact average score bp per facility.

    The average divides the summed stored scores by the count,
    half-up through :mod:`sortmark.money`, so it reproduces from
    the same rows the report lists.
    """
    rows = store.query(
        "SELECT facility_id, COUNT(*) AS inspections, SUM(score_bp) AS score_bp_total, "
        "SUM(items_total) AS items_total, SUM(items_passed) AS items_passed "
        "FROM safety_inspections WHERE status = 'completed' "
        "GROUP BY facility_id ORDER BY facility_id"
    )
    return [
        {
            **row,
            "average_score_bp": div_half_up(
                row_int(row, "score_bp_total"), row_int(row, "inspections")
            ),
            "item_pass_bp": ratio_bp(row_int(row, "items_passed"), row_int(row, "items_total")),
        }
        for row in rows
    ]


def drill_compliance_by_facility(store: Store) -> list[dict[str, object]]:
    """Conducted drills and turnout compliance bp per facility."""
    rows = store.query(
        "SELECT facility_id, COUNT(*) AS drills, "
        "SUM(expected_participants) AS expected_participants, "
        "SUM(participants) AS participants "
        "FROM safety_drills WHERE status = 'conducted' "
        "GROUP BY facility_id ORDER BY facility_id"
    )
    return [
        {
            **row,
            "compliance_bp": drill_compliance_bp(
                row_int(row, "participants"), row_int(row, "expected_participants")
            ),
        }
        for row in rows
    ]


def ppe_cost_by_item(store: Store) -> list[dict[str, object]]:
    """Issued PPE quantity and exact spend in cents per item."""
    return store.query(
        "SELECT item, COUNT(*) AS issues, SUM(quantity) AS quantity, "
        "SUM(total_cents) AS total_cents FROM ppe_issues "
        "WHERE status = 'issued' GROUP BY item ORDER BY item"
    )


def trainings_expiring(
    store: Store, *, on_date: str, within_days: int = 30
) -> list[dict[str, object]]:
    """Completed training expiring within the window, soonest first."""
    require_date("on_date", on_date)
    require_non_negative("within_days", within_days)
    horizon = add_days("on_date", on_date, within_days)
    return store.query(
        "SELECT code, user_id, course, expires_on, score_bp, "
        "CAST(julianday(expires_on) - julianday(?) AS INTEGER) AS days_left "
        "FROM safety_trainings WHERE status = 'completed' "
        "AND expires_on >= ? AND expires_on <= ? ORDER BY expires_on, code",
        (on_date, on_date, horizon),
    )


def safety_summary(store: Store, *, on_date: str) -> dict[str, object]:
    """One-screen compliance position on ``on_date``.

    Counts only what needs attention or proves cover: active
    permits, permits expiring within a week, overdue actions,
    uncontrolled hazards, applied lockouts, overdue drills and
    training expiring within a month.
    """
    require_date("on_date", on_date)

    def count(sql: str, params: tuple[object, ...] = ()) -> int:
        return int(str(store.scalar(sql, params)))

    return {
        "on_date": on_date,
        "active_permits": count("SELECT COUNT(*) FROM safety_permits WHERE status = 'active'"),
        "permits_expiring_7d": len(permits_expiring(store, on_date=on_date, within_days=7)),
        "overdue_actions": len(overdue_incident_actions(store, on_date=on_date)),
        "uncontrolled_hazards": count("SELECT COUNT(*) FROM hazards WHERE status = 'identified'"),
        "active_lockouts": count("SELECT COUNT(*) FROM lockout_tagouts WHERE status = 'applied'"),
        "overdue_drills": count(
            "SELECT COUNT(*) FROM safety_drills WHERE status = 'scheduled' AND scheduled_on < ?",
            (on_date,),
        ),
        "trainings_expiring_30d": len(trainings_expiring(store, on_date=on_date, within_days=30)),
        "approved_risk_assessments": count(
            "SELECT COUNT(*) FROM risk_assessments WHERE status = 'approved'"
        ),
    }
