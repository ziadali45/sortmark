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
from sortmark.money import BP_WHOLE, ratio_bp, require_non_negative
from sortmark.records import create_record, drop_none, get_record, row_int
from sortmark.safety_queries import active_lockouts as active_lockouts
from sortmark.safety_queries import drill_compliance_bp as drill_compliance_bp
from sortmark.safety_queries import drill_compliance_by_facility as drill_compliance_by_facility
from sortmark.safety_queries import hazard_status_totals as hazard_status_totals
from sortmark.safety_queries import inspection_scores_by_facility as inspection_scores_by_facility
from sortmark.safety_queries import overdue_incident_actions as overdue_incident_actions
from sortmark.safety_queries import permit_status_totals as permit_status_totals
from sortmark.safety_queries import permits_expiring as permits_expiring
from sortmark.safety_queries import ppe_cost_by_item as ppe_cost_by_item
from sortmark.safety_queries import risk_band_totals as risk_band_totals
from sortmark.safety_queries import safety_summary as safety_summary
from sortmark.safety_queries import trainings_expiring as trainings_expiring
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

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
    user = get_record(store, registry, "user", row_int(values, "user_id"))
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
    prepared = drop_none(values)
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
