"""Fleet read models: tank levels, consumption, due services, tyres.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact litres, kilometres and cents in one pass.
Consumption uses the odometer span covered by a vehicle's fuel
issues, so a vehicle with one issue reports no rate rather than
inventing a distance.
"""

from __future__ import annotations

from sortmark.fleet import (
    LEGAL_TREAD_MM_X10,
    consumption_ml_per_100km,
    licence_status,
    tank_level_bp,
    tyre_life_bp,
)
from sortmark.records import list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import parse_date, require_date


def tank_levels(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Every tank with fill share, ullage and reorder flag."""
    rows: list[dict[str, object]] = []
    for tank in list_all_records(store, registry, "fuel-tank"):
        capacity = row_int(tank, "capacity_litres")
        level = row_int(tank, "level_litres")
        rows.append(
            {
                "tank_id": row_int(tank, "id"),
                "code": str(tank["code"]),
                "fuel_kind": str(tank["fuel_kind"]),
                "status": str(tank["status"]),
                "capacity_litres": capacity,
                "level_litres": level,
                "ullage_litres": capacity - level,
                "level_bp": tank_level_bp(capacity, level),
                "low": str(tank["status"]) == "active" and level <= row_int(tank, "reorder_litres"),
                "value_cents": level * row_int(tank, "last_cost_cents_per_litre"),
            }
        )
    rows.sort(key=lambda row: (str(row["fuel_kind"]), row_int(row, "tank_id")))
    return rows


def fuel_consumption(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Per-vehicle litres, cost and consumption over issue odometers.

    Distance is the span between the lowest and highest issue
    odometer; litres issued at the first reading are excluded
    from the rate numerator only in the sense that the whole
    period's litres are reported alongside, with the rate using
    litres after the first issue where the span is known.
    """
    grouped: dict[int, list[dict[str, object]]] = {}
    for status in ("recorded", "verified"):
        issues = list_all_records(store, registry, "fuel-issue", filters={"status": status})
        for issue in issues:
            grouped.setdefault(row_int(issue, "vehicle_id"), []).append(issue)
    rows: list[dict[str, object]] = []
    for vehicle_id in sorted(grouped):
        issues = sorted(
            grouped[vehicle_id], key=lambda row: (row_int(row, "odometer_km"), row_int(row, "id"))
        )
        litres = sum(row_int(issue, "litres") for issue in issues)
        cost = sum(row_int(issue, "cost_cents") for issue in issues)
        distance = row_int(issues[-1], "odometer_km") - row_int(issues[0], "odometer_km")
        rate_litres = litres - row_int(issues[0], "litres")
        rows.append(
            {
                "vehicle_id": vehicle_id,
                "issues": len(issues),
                "litres": litres,
                "cost_cents": cost,
                "distance_km": distance,
                "consumption_ml_per_100km": (
                    consumption_ml_per_100km(rate_litres, distance) if distance > 0 else 0
                ),
            }
        )
    return rows


def services_due(
    store: Store, registry: SpecRegistry, *, on_date: str, odometer_km: int = 0
) -> list[dict[str, object]]:
    """Scheduled services due by date or by a current odometer."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    scheduled = list_all_records(store, registry, "fleet-service", filters={"status": "scheduled"})
    for service in scheduled:
        by_date = str(service["due_on"]) <= on_date
        by_distance = odometer_km > 0 and row_int(service, "due_odometer_km") <= odometer_km
        if by_date or by_distance:
            rows.append(
                {
                    "service_id": row_int(service, "id"),
                    "code": str(service["code"]),
                    "vehicle_id": row_int(service, "vehicle_id"),
                    "kind": str(service["kind"]),
                    "due_on": str(service["due_on"]),
                    "due_odometer_km": row_int(service, "due_odometer_km"),
                    "due_by": "date" if by_date else "distance",
                }
            )
    rows.sort(key=lambda row: (str(row["due_on"]), row_int(row, "service_id")))
    return rows


def tyre_alerts(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Fitted tyres at or below 3.0mm tread, thinnest first."""
    rows: list[dict[str, object]] = []
    fitted = list_all_records(store, registry, "tyre-record", filters={"status": "fitted"})
    for tyre in fitted:
        tread = row_int(tyre, "tread_mm_x10")
        if tread > 30:
            continue
        rows.append(
            {
                "tyre_id": row_int(tyre, "id"),
                "code": str(tyre["code"]),
                "vehicle_id": row_int(tyre, "vehicle_id"),
                "position": str(tyre["position"]),
                "tread_mm_x10": tread,
                "legal": tread > LEGAL_TREAD_MM_X10,
                "life_bp": tyre_life_bp(tread, row_int(tyre, "new_tread_mm_x10")),
            }
        )
    rows.sort(key=lambda row: (row_int(row, "tread_mm_x10"), row_int(row, "tyre_id")))
    return rows


def licence_expiry(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Driver checks expiring within 90 days or already expired."""
    require_date("on_date", on_date)
    on = parse_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    for check in list_all_records(store, registry, "driver-check"):
        expires = parse_date("licence_expires_on", str(check["licence_expires_on"]))
        days = (expires - on).days
        if days > 90:
            continue
        rows.append(
            {
                "check_id": row_int(check, "id"),
                "code": str(check["code"]),
                "driver_name": str(check["driver_name"]),
                "licence_expires_on": str(check["licence_expires_on"]),
                "days_remaining": days,
                "standing": licence_status(str(check["licence_expires_on"]), on_date),
                "penalty_points": row_int(check, "penalty_points"),
            }
        )
    rows.sort(key=lambda row: (row_int(row, "days_remaining"), row_int(row, "check_id")))
    return rows


def inspection_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Completed and failed vehicle inspections, worst score first."""
    rows: list[dict[str, object]] = []
    for status in ("completed", "failed"):
        inspections = list_all_records(
            store, registry, "vehicle-inspection", filters={"status": status}
        )
        for inspection in inspections:
            rows.append(
                {
                    "inspection_id": row_int(inspection, "id"),
                    "code": str(inspection["code"]),
                    "vehicle_id": row_int(inspection, "vehicle_id"),
                    "inspected_on": str(inspection["inspected_on"]),
                    "score_bp": row_int(inspection, "score_bp"),
                    "defects": row_int(inspection, "defects"),
                    "outcome": status,
                }
            )
    rows.sort(key=lambda row: (row_int(row, "score_bp"), row_int(row, "inspection_id")))
    return rows


def delivery_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Received fuel deliveries grouped by tank: litres and cents."""
    grouped: dict[int, dict[str, object]] = {}
    received = list_all_records(store, registry, "fuel-delivery", filters={"status": "received"})
    for delivery in received:
        tank_id = row_int(delivery, "tank_id")
        entry = grouped.setdefault(
            tank_id,
            {"tank_id": tank_id, "deliveries": 0, "litres": 0, "total_cents": 0},
        )
        entry["deliveries"] = row_int(entry, "deliveries") + 1
        entry["litres"] = row_int(entry, "litres") + row_int(delivery, "litres")
        entry["total_cents"] = row_int(entry, "total_cents") + row_int(delivery, "total_cents")
    rows = list(grouped.values())
    for row in rows:
        litres = row_int(row, "litres")
        row["average_cents_per_litre"] = row_int(row, "total_cents") // litres if litres else 0
    rows.sort(key=lambda row: row_int(row, "tank_id"))
    return rows
