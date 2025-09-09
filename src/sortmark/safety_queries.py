"""Safety report queries: permits, actions, risks, inspections."""

from __future__ import annotations

from sortmark.money import BP_WHOLE, div_half_up, ratio_bp, require_non_negative
from sortmark.records import row_int
from sortmark.reports import status_totals
from sortmark.store import Store
from sortmark.validation import add_days, require_date


def permit_status_totals(store: Store) -> list[dict[str, object]]:
    """Permit count per lifecycle status."""
    return status_totals(store, "safety_permits", "permits")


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


def drill_compliance_bp(participants: int, expected_participants: int) -> int:
    """Turnout share in bp, floored and capped at 10000.

    Extra attendees beyond the expected roster are welcome on the
    day but do not inflate compliance past 100%.
    """
    require_non_negative("participants", participants)
    require_non_negative("expected_participants", expected_participants)
    return min(ratio_bp(participants, expected_participants), BP_WHOLE)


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
