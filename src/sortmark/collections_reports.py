"""Collections read models: rounds, missed stops, containers, due points.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact stops, kilograms and minutes with SQL
``GROUP BY``/``SUM``/``COUNT`` over bound parameters; per-row
listings select only the columns they print. Missed stops group
by reason so a blocked street is visible beside a contaminated
bin.
"""

from sortmark.collections import (
    STANDARD_SHIFT_MINUTES,
    completion_bp,
    container_fill_bp,
    kg_per_stop,
    missed_rate_bp,
    overdue_days,
    yield_bp,
)
from sortmark.records import row_int, rows_by_status
from sortmark.store import Record, Records, Registry, Store
from sortmark.validation import require_date


def round_performance(store: Store, registry: Registry) -> Records:
    """Completed rounds with completion, yield and kg per stop."""
    rows: Records = []
    for round_row in rows_by_status(store, registry, "collection-round", ("completed",)):
        completed = row_int(round_row, "completed_stops")
        planned = row_int(round_row, "planned_stops")
        collected = row_int(round_row, "collected_kg")
        rows.append(
            {
                "round_id": row_int(round_row, "id"),
                "code": str(round_row["code"]),
                "round_on": str(round_row["round_on"]),
                "party_id": row_int(round_row, "party_id"),
                "planned_stops": planned,
                "completed_stops": completed,
                "completion_bp": completion_bp(completed, planned),
                "planned_kg": row_int(round_row, "planned_kg"),
                "collected_kg": collected,
                "yield_bp": yield_bp(collected, row_int(round_row, "planned_kg")),
                "kg_per_stop": kg_per_stop(collected, completed) if completed else 0,
            }
        )
    rows.sort(key=lambda row: (str(row["round_on"]), str(row["code"])))
    return rows


def missed_summary(store: Store, registry: Registry) -> Records:
    """Missed collections grouped by reason with open counts, in SQL."""
    return store.query(
        "SELECT reason, COUNT(*) AS reports, "
        "COALESCE(SUM(CASE WHEN status IN (?, ?) THEN 1 ELSE 0 END), 0) AS open, "
        "COALESCE(SUM(CASE WHEN status = ? THEN 1 ELSE 0 END), 0) AS rescheduled, "
        "COALESCE(SUM(CASE WHEN status = ? THEN 1 ELSE 0 END), 0) AS collected "
        "FROM missed_collections GROUP BY reason ORDER BY reason",
        ("reported", "rescheduled", "rescheduled", "collected"),
    )


def container_status(store: Store, registry: Registry) -> Records:
    """Every container with fill share, fullest first."""
    rows: Records = []
    containers = store.query(
        "SELECT id, code, kind, location, status, capacity_kg, current_kg FROM container_assets"
    )
    for container in containers:
        capacity = row_int(container, "capacity_kg")
        current = row_int(container, "current_kg")
        rows.append(
            {
                "container_id": row_int(container, "id"),
                "code": str(container["code"]),
                "kind": str(container["kind"]),
                "location": str(container["location"]),
                "status": str(container["status"]),
                "capacity_kg": capacity,
                "current_kg": current,
                "fill_bp": container_fill_bp(current, capacity) if capacity else 0,
            }
        )
    rows.sort(key=lambda row: (-row_int(row, "fill_bp"), str(row["code"])))
    return rows


def crew_hours(store: Store, registry: Registry) -> Records:
    """Worked crew minutes and overtime grouped by member, in SQL.

    Overtime per shift is the minutes past a standard shift, the
    same rule as :func:`sortmark.collections.overtime_minutes`.
    """
    return store.query(
        "SELECT member, COUNT(*) AS shifts, "
        "COALESCE(SUM(minutes_worked), 0) AS minutes_worked, "
        "COALESCE(SUM(CASE WHEN minutes_worked > ? "
        "THEN minutes_worked - ? ELSE 0 END), 0) AS overtime_minutes "
        "FROM collection_crews WHERE status = ? "
        "GROUP BY member ORDER BY member",
        (STANDARD_SHIFT_MINUTES, STANDARD_SHIFT_MINUTES, "worked"),
    )


def service_points_due(store: Store, registry: Registry, *, on_date: str) -> Records:
    """Active service points due on or before a date, most overdue first."""
    require_date("on_date", on_date)
    points = store.query(
        "SELECT id, code, label, party_id, material_id, containers, next_due_on "
        "FROM service_points WHERE status = ? "
        "AND next_due_on > '' AND next_due_on <= ?",
        ("active", on_date),
    )
    rows: Records = []
    for point in points:
        due = str(point["next_due_on"])
        rows.append(
            {
                "service_point_id": row_int(point, "id"),
                "code": str(point["code"]),
                "label": str(point["label"]),
                "party_id": row_int(point, "party_id"),
                "material_id": row_int(point, "material_id"),
                "containers": row_int(point, "containers"),
                "next_due_on": due,
                "overdue_days": overdue_days(due, on_date),
            }
        )
    rows.sort(key=lambda row: (-row_int(row, "overdue_days"), str(row["code"])))
    return rows


def weighing_summary(store: Store, registry: Registry) -> Records:
    """Round weighings grouped by round with net totals, in SQL."""
    return store.query(
        "SELECT round_id, COUNT(*) AS weighings, "
        "COALESCE(SUM(net_kg), 0) AS net_kg FROM round_weighings "
        "WHERE status IN (?, ?) GROUP BY round_id ORDER BY round_id",
        ("recorded", "verified"),
    )


def collections_report(store: Store, registry: Registry, *, on_date: str) -> Record:
    """Combined collections report for one date."""
    require_date("on_date", on_date)
    rounds = round_performance(store, registry)
    planned = sum(row_int(row, "planned_stops") for row in rounds)
    completed = sum(row_int(row, "completed_stops") for row in rounds)
    missed = missed_summary(store, registry)
    missed_total = sum(row_int(row, "reports") for row in missed)
    return {
        "on_date": on_date,
        "rounds": rounds,
        "completion_bp": completion_bp(completed, planned),
        "missed": missed,
        "missed_rate_bp": missed_rate_bp(min(missed_total, planned), planned),
        "containers": container_status(store, registry),
        "crew_hours": crew_hours(store, registry),
        "service_points_due": service_points_due(store, registry, on_date=on_date),
        "weighings": weighing_summary(store, registry),
    }
