"""Water read models: tank standings, use by area, open leaks.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact litres and basis points in one pass. Open
leaks age from their reported date; a tank below its low level
is visible beside the sources that could refill it.
"""

from __future__ import annotations

from sortmark.records import list_all_records, row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import days_between, require_date
from sortmark.water import (
    leak_priority,
    quality_verdict,
    tank_clean_due,
    tank_fill_bp,
    tank_standing,
    target_progress_bp,
    water_cost_cents,
)


def tank_standings(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Every live tank by fill share, emptiest first."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    tanks = rows_by_status(store, registry, "water-tank", ("in_service", "cleaning", "repair"))
    for tank in tanks:
        capacity = row_int(tank, "capacity_litres")
        current = row_int(tank, "current_litres")
        rows.append(
            {
                "tank_id": row_int(tank, "id"),
                "code": str(tank["code"]),
                "label": str(tank["label"]),
                "facility_id": row_int(tank, "facility_id"),
                "status": str(tank["status"]),
                "capacity_litres": capacity,
                "current_litres": current,
                "headroom_litres": capacity - current,
                "fill_bp": tank_fill_bp(capacity, current),
                "standing": tank_standing(capacity, current, row_int(tank, "low_level_litres")),
                "cleaning": tank_clean_due(str(tank["cleaned_on"]), on_date),
            }
        )
    rows.sort(key=lambda row: (row_int(row, "fill_bp"), str(row["code"])))
    return rows


def use_by_area(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Dust and washdown litres grouped by area, heaviest first."""
    totals: dict[str, dict[str, int]] = {}
    for entity, key in (("dust-suppression-run", "dust_litres"), ("washdown-event", "wash_litres")):
        for row in list_all_records(store, registry, entity, filters={"status": "recorded"}):
            area = str(row["area"])
            bucket = totals.setdefault(area, {"dust_litres": 0, "wash_litres": 0, "events": 0})
            bucket[key] += row_int(row, "litres_used")
            bucket["events"] += 1
    rows: list[dict[str, object]] = [
        {
            "area": area,
            "dust_litres": bucket["dust_litres"],
            "wash_litres": bucket["wash_litres"],
            "total_litres": bucket["dust_litres"] + bucket["wash_litres"],
            "events": bucket["events"],
        }
        for area, bucket in totals.items()
    ]
    rows.sort(key=lambda row: (-row_int(row, "total_litres"), str(row["area"])))
    return rows


def source_use(store: Store, registry: SpecRegistry, *, on_date: str) -> list[dict[str, object]]:
    """Each source with its daily limit, cost rate and standing."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    for source in list_all_records(store, registry, "water-source"):
        limit = row_int(source, "daily_limit_litres")
        rows.append(
            {
                "source_id": row_int(source, "id"),
                "code": str(source["code"]),
                "label": str(source["label"]),
                "kind": str(source["kind"]),
                "status": str(source["status"]),
                "daily_limit_litres": limit,
                "cost_cents_per_kilolitre": row_int(source, "cost_cents_per_kilolitre"),
                "full_limit_cost_cents": water_cost_cents(
                    limit, row_int(source, "cost_cents_per_kilolitre")
                ),
            }
        )
    rows.sort(key=lambda row: (str(row["status"]), str(row["code"])))
    return rows


def open_leaks(store: Store, registry: SpecRegistry, *, on_date: str) -> list[dict[str, object]]:
    """Open leaks by priority points, most urgent first."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    leaks = rows_by_status(store, registry, "leak-report", ("reported", "investigating"))
    for leak in leaks:
        days_open = days_between("reported_on", str(leak["reported_on"]), "on_date", on_date)
        loss = row_int(leak, "loss_litres_per_day")
        rows.append(
            {
                "leak_id": row_int(leak, "id"),
                "code": str(leak["code"]),
                "location": str(leak["location"]),
                "severity": str(leak["severity"]),
                "status": str(leak["status"]),
                "reported_on": str(leak["reported_on"]),
                "days_open": days_open,
                "loss_litres_per_day": loss,
                "litres_lost": loss * max(days_open, 0),
                "priority": leak_priority(str(leak["severity"]), loss, max(days_open, 0)),
            }
        )
    rows.sort(key=lambda row: (-row_int(row, "priority"), str(row["code"])))
    return rows


def quality_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Quality test verdict counts across recorded tests."""
    counts = {"pass": 0, "marginal": 0, "fail": 0}
    tests = list_all_records(store, registry, "water-quality-test", filters={"status": "recorded"})
    for test in tests:
        verdict = quality_verdict(
            row_int(test, "ph_x10"),
            row_int(test, "turbidity_ntu_x10"),
            row_int(test, "conductivity_us_cm"),
        )
        counts[verdict] += 1
    return {"tests": len(tests), **counts}


def target_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Water targets by period, with progress against each cap."""
    rows: list[dict[str, object]] = []
    for target in list_all_records(store, registry, "water-target"):
        cap = row_int(target, "target_litres")
        actual = row_int(target, "actual_litres")
        rows.append(
            {
                "target_id": row_int(target, "id"),
                "code": str(target["code"]),
                "facility_id": row_int(target, "facility_id"),
                "period_start": str(target["period_start"]),
                "period_days": row_int(target, "period_days"),
                "target_litres": cap,
                "actual_litres": actual,
                "headroom_litres": cap - actual,
                "progress_bp": target_progress_bp(cap, actual) if cap else 0,
                "status": str(target["status"]),
            }
        )
    rows.sort(key=lambda row: (str(row["period_start"]), str(row["code"])))
    return rows


def water_report(store: Store, registry: SpecRegistry, *, on_date: str) -> dict[str, object]:
    """Combined water report: tanks, use, sources, leaks, quality."""
    require_date("on_date", on_date)
    tanks = tank_standings(store, registry, on_date=on_date)
    leaks = open_leaks(store, registry, on_date=on_date)
    return {
        "on_date": on_date,
        "tanks": tanks,
        "low_tanks": sum(1 for row in tanks if row["standing"] in ("empty", "low")),
        "stored_litres": sum(row_int(row, "current_litres") for row in tanks),
        "use_by_area": use_by_area(store, registry),
        "sources": source_use(store, registry, on_date=on_date),
        "open_leaks": leaks,
        "leak_loss_litres_per_day": sum(row_int(row, "loss_litres_per_day") for row in leaks),
        "quality": quality_summary(store, registry),
        "targets": target_standings(store, registry),
    }
