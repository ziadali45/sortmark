"""Safety report queries: permits, actions, risks, inspections."""

from __future__ import annotations

from sortmark.money import div_half_up, ratio_bp, require_non_negative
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
