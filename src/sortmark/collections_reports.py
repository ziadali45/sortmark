"""Collections read models: rounds, missed stops, containers, due points.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact stops, kilograms and minutes in one pass.
Missed stops group by reason so a blocked street is visible
beside a contaminated bin.
"""

from __future__ import annotations

from sortmark.collections import (
    completion_bp,
    container_fill_bp,
    kg_per_stop,
    missed_rate_bp,
    overdue_days,
    overtime_minutes,
    yield_bp,
)
from sortmark.records import list_all_records, row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


def round_performance(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Completed rounds with completion, yield and kg per stop."""
    rows: list[dict[str, object]] = []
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


def missed_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Missed collections grouped by reason with open counts."""
    grouped: dict[str, dict[str, object]] = {}
    for missed in list_all_records(store, registry, "missed-collection"):
        reason = str(missed["reason"])
        entry = grouped.setdefault(
            reason, {"reason": reason, "reports": 0, "open": 0, "rescheduled": 0, "collected": 0}
        )
        entry["reports"] = row_int(entry, "reports") + 1
        if str(missed["status"]) in ("reported", "rescheduled"):
            entry["open"] = row_int(entry, "open") + 1
        if str(missed["status"]) == "rescheduled":
            entry["rescheduled"] = row_int(entry, "rescheduled") + 1
        if str(missed["status"]) == "collected":
            entry["collected"] = row_int(entry, "collected") + 1
    rows = list(grouped.values())
    rows.sort(key=lambda row: str(row["reason"]))
    return rows


def container_status(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Every container with fill share, fullest first."""
    rows: list[dict[str, object]] = []
    for container in list_all_records(store, registry, "container-asset"):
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


def crew_hours(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Worked crew minutes and overtime grouped by member."""
    grouped: dict[str, dict[str, object]] = {}
    for crew in rows_by_status(store, registry, "collection-crew", ("worked",)):
        member = str(crew["member"])
        entry = grouped.setdefault(
            member, {"member": member, "shifts": 0, "minutes_worked": 0, "overtime_minutes": 0}
        )
        entry["shifts"] = row_int(entry, "shifts") + 1
        entry["minutes_worked"] = row_int(entry, "minutes_worked") + row_int(crew, "minutes_worked")
        entry["overtime_minutes"] = row_int(entry, "overtime_minutes") + overtime_minutes(
            row_int(crew, "minutes_worked")
        )
    rows = list(grouped.values())
    rows.sort(key=lambda row: str(row["member"]))
    return rows


def service_points_due(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Active service points due on or before a date, most overdue first."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    for point in rows_by_status(store, registry, "service-point", ("active",)):
        due = str(point["next_due_on"])
        if not due or due > on_date:
            continue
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


def weighing_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Round weighings grouped by round with net totals."""
    grouped: dict[int, dict[str, object]] = {}
    weighings = rows_by_status(store, registry, "round-weighing", ("recorded", "verified"))
    for weighing in weighings:
        round_id = row_int(weighing, "round_id")
        entry = grouped.setdefault(round_id, {"round_id": round_id, "weighings": 0, "net_kg": 0})
        entry["weighings"] = row_int(entry, "weighings") + 1
        entry["net_kg"] = row_int(entry, "net_kg") + row_int(weighing, "net_kg")
    rows = list(grouped.values())
    rows.sort(key=lambda row: row_int(row, "round_id"))
    return rows


def collections_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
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
