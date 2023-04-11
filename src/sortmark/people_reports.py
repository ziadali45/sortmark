"""People, shift and gate reports (SQL aggregates only).

Every report aggregates in SQLite; no whole-table Python scans.
Net shift minutes reuse the expression from :mod:`sortmark.shift_reports`
so overnight shifts and breaks are counted identically everywhere.
"""

from __future__ import annotations

from sortmark.shift_reports import NET_MINUTES_SQL
from sortmark.shift_rules import STANDARD_SHIFT_MINUTES
from sortmark.store import Store
from sortmark.validation import require_date, require_int


def headcount_by_role(store: Store) -> list[dict[str, object]]:
    """Users holding each role, split by how many are active."""
    return store.query(
        "SELECT r.code AS role_code, r.name AS role_name, r.status AS role_status, "
        "COUNT(DISTINCT ur.user_id) AS assigned_users, "
        "COUNT(DISTINCT CASE WHEN u.status = 'active' THEN u.id END) AS active_users "
        "FROM roles r "
        "LEFT JOIN user_roles ur ON ur.role_id = r.id AND ur.revoked_on = '' "
        "LEFT JOIN users u ON u.id = ur.user_id "
        "GROUP BY r.id ORDER BY r.code"
    )


def headcount_by_status(store: Store, facility_id: int | None = None) -> list[dict[str, object]]:
    clause = "WHERE facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        f"SELECT status, COUNT(*) AS users FROM users {clause} GROUP BY status ORDER BY status",
        params,
    )


def users_without_role(store: Store) -> list[dict[str, object]]:
    """Invited/active users holding no active role assignment."""
    return store.query(
        "SELECT u.* FROM users u WHERE u.status IN ('invited', 'active') "
        "AND NOT EXISTS (SELECT 1 FROM user_roles ur "
        "WHERE ur.user_id = u.id AND ur.revoked_on = '') ORDER BY u.code"
    )


def shift_minutes_by_facility_week(store: Store, week_start: str) -> list[dict[str, object]]:
    """Net and overtime minutes per facility for a 7-day week."""
    require_date("week_start", week_start)
    return store.query(
        "SELECT s.facility_id, COUNT(*) AS shifts, "
        "COUNT(DISTINCT s.user_id) AS users, "
        f"COALESCE(SUM({NET_MINUTES_SQL}), 0) AS net_minutes, "
        f"COALESCE(SUM(CASE WHEN {NET_MINUTES_SQL} > {STANDARD_SHIFT_MINUTES} "
        f"THEN {NET_MINUTES_SQL} - {STANDARD_SHIFT_MINUTES} ELSE 0 END), 0) "
        "AS overtime_minutes "
        "FROM shifts s WHERE s.shift_date BETWEEN ? AND date(?, '+6 days') "
        "AND s.status IN ('scheduled', 'confirmed', 'completed') "
        "GROUP BY s.facility_id ORDER BY s.facility_id",
        (week_start, week_start),
    )


def gate_movements_by_day(
    store: Store, facility_id: int, from_date: str, to_date: str
) -> list[dict[str, object]]:
    """Vehicle movements and payload per day and direction."""
    require_date("from_date", from_date)
    require_date("to_date", to_date)
    return store.query(
        "SELECT date(moved_at) AS day, direction, COUNT(*) AS movements, "
        "COALESCE(SUM(payload_kg), 0) AS payload_kg, "
        "COALESCE(SUM(gross_kg), 0) AS gross_kg "
        "FROM gate_movements WHERE facility_id = ? "
        "AND date(moved_at) BETWEEN ? AND ? "
        "GROUP BY day, direction ORDER BY day, direction",
        (facility_id, from_date, to_date),
    )


def overdue_passes(store: Store, on_date: str) -> list[dict[str, object]]:
    """Issued passes whose window has ended; ready to expire."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT * FROM gate_passes WHERE status = 'issued' AND valid_to < ? "
        "ORDER BY valid_to, code",
        (on_date,),
    )


def pass_status_counts(store: Store, facility_id: int | None = None) -> list[dict[str, object]]:
    clause = "WHERE facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        f"SELECT status, COUNT(*) AS passes FROM gate_passes {clause} "
        "GROUP BY status ORDER BY status",
        params,
    )


def visitors_on_site_by_facility(store: Store) -> list[dict[str, object]]:
    return store.query(
        "SELECT facility_id, COUNT(*) AS visitors FROM visitors "
        "WHERE status = 'signed_in' GROUP BY facility_id ORDER BY facility_id"
    )


def vehicles_on_site_by_facility(store: Store) -> list[dict[str, object]]:
    return store.query(
        "SELECT facility_id, COUNT(*) AS vehicles, "
        "COALESCE(SUM(last_payload_kg), 0) AS payload_kg FROM vehicles "
        "WHERE status = 'on_site' GROUP BY facility_id ORDER BY facility_id"
    )


def passes_expiring_within(store: Store, on_date: str, within_days: int) -> list[dict[str, object]]:
    """Issued passes expiring in the next ``within_days`` days."""
    require_date("on_date", on_date)
    require_int("within_days", within_days, minimum=0)
    return store.query(
        "SELECT * FROM gate_passes WHERE status = 'issued' "
        "AND valid_to BETWEEN ? AND date(?, '+' || ? || ' days') "
        "ORDER BY valid_to, code",
        (on_date, on_date, within_days),
    )


def active_passes(store: Store, facility_id: int, on_date: str) -> list[dict[str, object]]:
    """Passes usable at a facility on a date."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT * FROM gate_passes WHERE facility_id = ? AND status = 'issued' "
        "AND valid_from <= ? AND valid_to >= ? ORDER BY code",
        (facility_id, on_date, on_date),
    )


def vehicles_on_site(store: Store, facility_id: int) -> list[dict[str, object]]:
    return store.query(
        "SELECT * FROM vehicles WHERE facility_id = ? AND status = 'on_site' "
        "ORDER BY checked_in_at, code",
        (facility_id,),
    )
