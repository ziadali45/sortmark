"""Shift staffing reports: crew, understaffing and weekly minutes.

Reports read stored shifts only; rostering and lifecycle changes
live in :mod:`sortmark.shifts`.
"""

from __future__ import annotations

from sortmark.store import Store
from sortmark.validation import require_date, require_int

# SQL expression for net minutes of a shifts row aliased ``s``.
NET_MINUTES_SQL = (
    "(CASE WHEN s.end_minute > s.start_minute "
    "THEN s.end_minute - s.start_minute "
    "ELSE s.end_minute + 1440 - s.start_minute END) - s.break_minutes"
)


def crew_on_line(store: Store, line_id: int, shift_date: str) -> list[dict[str, object]]:
    """Users rostered on a line for a date, in shift start order."""
    require_date("shift_date", shift_date)
    return store.query(
        "SELECT s.id AS shift_id, s.code AS shift_code, s.start_minute, "
        "s.end_minute, s.kind, s.status, u.id AS user_id, u.code AS user_code, "
        "u.name AS user_name FROM shifts s JOIN users u ON u.id = s.user_id "
        "WHERE s.line_id = ? AND s.shift_date = ? "
        "AND s.status IN ('scheduled', 'confirmed', 'completed') "
        "ORDER BY s.start_minute, u.code",
        (line_id, shift_date),
    )


def understaffed_check(
    store: Store, line_id: int, shift_date: str, required_crew: int
) -> dict[str, object]:
    """Distinct rostered crew vs the line's required crew for a date."""
    require_date("shift_date", shift_date)
    require_int("required_crew", required_crew, minimum=0)
    value = store.scalar(
        "SELECT COUNT(DISTINCT user_id) FROM shifts WHERE line_id = ? "
        "AND shift_date = ? AND status IN ('scheduled', 'confirmed', 'completed')",
        (line_id, shift_date),
    )
    assigned = int(str(value))
    shortfall = max(0, required_crew - assigned)
    return {
        "line_id": line_id,
        "shift_date": shift_date,
        "required_crew": required_crew,
        "assigned_crew": assigned,
        "shortfall": shortfall,
        "understaffed": shortfall > 0,
    }


def weekly_minutes(store: Store, user_id: int, week_start: str) -> int:
    """Net rostered minutes for a user in the 7 days from week_start."""
    require_date("week_start", week_start)
    value = store.scalar(
        f"SELECT COALESCE(SUM({NET_MINUTES_SQL}), 0) FROM shifts s "
        "WHERE s.user_id = ? AND s.shift_date BETWEEN ? AND date(?, '+6 days') "
        "AND s.status IN ('scheduled', 'confirmed', 'completed')",
        (user_id, week_start, week_start),
    )
    return int(str(value))


def weekly_overtime_minutes(
    store: Store, user_id: int, week_start: str, *, standard_week: int = 2400
) -> int:
    """Weekly minutes beyond the standard week (default 40 hours)."""
    require_int("standard_week", standard_week, minimum=1)
    return max(0, weekly_minutes(store, user_id, week_start) - standard_week)
