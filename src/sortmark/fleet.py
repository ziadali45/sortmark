"""Fleet operations: fuel balance, consumption, inspections, services.

Tank level is an exact running balance: deliveries add litres,
issues draw them down, and neither may cross the tank's capacity
or empty. Consumption is millilitres per 100 kilometres rounded
half-up once from whole litres and kilometres. Checks run inside
the write transaction, so a refused issue leaves the level and
the register exactly as they were. Reports live in
:mod:`sortmark.fleet_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import parse_date, require_date

LEGAL_TREAD_MM_X10 = 16
EXPIRING_WITHIN_DAYS = 30
INSPECTION_PASS_BP = 8000


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def consumption_ml_per_100km(litres: int, distance_km: int) -> int:
    """Fuel consumption in millilitres per 100 km, half-up once."""
    _require_non_negative("litres", litres)
    _require_positive("distance_km", distance_km)
    return div_half_up(litres * 100_000, distance_km)


def tank_ullage_litres(capacity_litres: int, level_litres: int) -> int:
    """Free space left in a tank, in whole litres."""
    _require_positive("capacity_litres", capacity_litres)
    _require_non_negative("level_litres", level_litres)
    if level_litres > capacity_litres:
        raise ValidationError("level_litres cannot exceed capacity_litres")
    return capacity_litres - level_litres


def tank_level_bp(capacity_litres: int, level_litres: int) -> int:
    """Tank fill share in basis points, floored."""
    tank_ullage_litres(capacity_litres, level_litres)
    return ratio_bp(level_litres, capacity_litres)


def days_of_cover(level_litres: int, daily_use_litres: int) -> int:
    """Whole days a tank level lasts at a daily draw, floored."""
    _require_non_negative("level_litres", level_litres)
    _require_positive("daily_use_litres", daily_use_litres)
    return level_litres // daily_use_litres


def fuel_value_cents(litres: int, cents_per_litre: int) -> int:
    """Exact value of a fuel quantity at a per-litre price."""
    _require_positive("litres", litres)
    _require_non_negative("cents_per_litre", cents_per_litre)
    return litres * cents_per_litre


def tyre_life_bp(tread_mm_x10: int, new_tread_mm_x10: int) -> int:
    """Usable tread life remaining, floored in basis points.

    Life runs from new tread down to the legal minimum; at or
    below legal the tyre has no usable life left.
    """
    _require_non_negative("tread_mm_x10", tread_mm_x10)
    _require_positive("new_tread_mm_x10", new_tread_mm_x10)
    if new_tread_mm_x10 <= LEGAL_TREAD_MM_X10:
        raise ValidationError("new_tread_mm_x10 must exceed the legal minimum")
    if tread_mm_x10 <= LEGAL_TREAD_MM_X10:
        return 0
    usable = tread_mm_x10 - LEGAL_TREAD_MM_X10
    return ratio_bp(usable, new_tread_mm_x10 - LEGAL_TREAD_MM_X10)


def licence_status(licence_expires_on: str, on_date: str) -> str:
    """Driver licence standing on a date: valid, expiring or expired."""
    expires = parse_date("licence_expires_on", licence_expires_on)
    on = parse_date("on_date", on_date)
    if on > expires:
        return "expired"
    if (expires - on).days <= EXPIRING_WITHIN_DAYS:
        return "expiring"
    return "valid"


@dataclass(frozen=True)
class ServiceDue:
    """Next service due point by date and by odometer."""

    due_on: str
    due_odometer_km: int


def next_service_due(
    *, completed_on: str, odometer_km: int, interval_days: int, interval_km: int
) -> ServiceDue:
    """Next due point one interval after a completed service."""
    require_date("completed_on", completed_on)
    _require_non_negative("odometer_km", odometer_km)
    _require_positive("interval_days", interval_days)
    _require_positive("interval_km", interval_km)
    due = parse_date("completed_on", completed_on) + timedelta(days=interval_days)
    return ServiceDue(due_on=due.isoformat(), due_odometer_km=odometer_km + interval_km)


def inspection_outcome(checks_passed: int, checks_total: int, defects: int) -> tuple[int, str]:
    """Inspection score in bp and its completed/failed outcome.

    A vehicle passes at 8000 bp or better with no defects; any
    defect fails it however many checks passed.
    """
    _require_non_negative("checks_passed", checks_passed)
    _require_positive("checks_total", checks_total)
    _require_non_negative("defects", defects)
    if checks_passed > checks_total:
        raise ValidationError("checks_passed cannot exceed checks_total")
    score = div_half_up(checks_passed * 10_000, checks_total)
    outcome = "completed" if score >= INSPECTION_PASS_BP and defects == 0 else "failed"
    return score, outcome


def receive_fuel_delivery(
    store: Store, registry: SpecRegistry, delivery_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Receive a scheduled fuel delivery into its tank.

    The delivery must fit the tank's ullage; the level rises by
    exactly the delivered litres, the tank remembers the per-litre
    cost, and the delivery total is priced in the same transaction.
    """
    with store.transaction():
        delivery = get_record(store, registry, "fuel-delivery", delivery_id)
        if str(delivery["status"]) != "scheduled":
            raise ConflictError(
                f"fuel delivery {delivery['code']} is {delivery['status']}, not scheduled"
            )
        tank = get_record(store, registry, "fuel-tank", row_int(delivery, "tank_id"))
        if str(tank["status"]) != "active":
            raise ConflictError(f"fuel tank {tank['code']} is {tank['status']}, not active")
        litres = row_int(delivery, "litres")
        ullage = tank_ullage_litres(row_int(tank, "capacity_litres"), row_int(tank, "level_litres"))
        if litres > ullage:
            raise ConflictError(
                f"delivery of {litres} litres exceeds ullage {ullage} on tank {tank['code']}"
            )
        update_record(
            store,
            registry,
            "fuel-delivery",
            delivery_id,
            {"total_cents": fuel_value_cents(litres, row_int(delivery, "unit_cost_cents"))},
            actor=actor,
        )
        update_record(
            store,
            registry,
            "fuel-tank",
            row_int(tank, "id"),
            {
                "level_litres": row_int(tank, "level_litres") + litres,
                "last_cost_cents_per_litre": row_int(delivery, "unit_cost_cents"),
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "fuel-delivery", delivery_id, "received", actor=actor
        )


def last_odometer_km(store: Store, registry: SpecRegistry, vehicle_id: int) -> int:
    """Highest recorded odometer for a vehicle, or zero if none."""
    readings = list_all_records(
        store, registry, "odometer-reading", filters={"vehicle_id": vehicle_id}
    )
    issues = list_all_records(store, registry, "fuel-issue", filters={"vehicle_id": vehicle_id})
    values = [row_int(row, "odometer_km") for row in readings if str(row["status"]) != "void"]
    values += [row_int(row, "odometer_km") for row in issues if str(row["status"]) != "void"]
    return max(values, default=0)


def issue_fuel(
    store: Store,
    registry: SpecRegistry,
    tank_id: int,
    *,
    code: str,
    vehicle_id: int,
    issued_on: str,
    litres: int,
    odometer_km: int,
    driver_name: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue fuel from a tank to a vehicle, drawing the level down.

    The tank must be active and hold the litres; the odometer
    cannot run backwards against the vehicle's last recorded
    reading. Cost is litres at the tank's last delivery price.
    """
    require_date("issued_on", issued_on)
    _require_positive("litres", litres)
    _require_non_negative("odometer_km", odometer_km)
    with store.transaction():
        tank = get_record(store, registry, "fuel-tank", tank_id)
        if str(tank["status"]) != "active":
            raise ConflictError(f"fuel tank {tank['code']} is {tank['status']}, not active")
        if litres > row_int(tank, "level_litres"):
            raise ConflictError(
                f"tank {tank['code']} holds {tank['level_litres']} litres, cannot issue {litres}"
            )
        get_record(store, registry, "vehicle", vehicle_id)
        previous = last_odometer_km(store, registry, vehicle_id)
        if odometer_km < previous:
            raise ValidationError(f"odometer_km {odometer_km} is below last recorded {previous}")
        issue = create_record(
            store,
            registry,
            "fuel-issue",
            {
                "code": code,
                "tank_id": tank_id,
                "vehicle_id": vehicle_id,
                "issued_on": issued_on,
                "litres": litres,
                "odometer_km": odometer_km,
                "driver_name": driver_name,
                "cost_cents": fuel_value_cents(litres, row_int(tank, "last_cost_cents_per_litre")),
            },
            actor=actor,
        )
        update_record(
            store,
            registry,
            "fuel-tank",
            tank_id,
            {"level_litres": row_int(tank, "level_litres") - litres},
            actor=actor,
        )
    return issue


def record_odometer(
    store: Store,
    registry: SpecRegistry,
    vehicle_id: int,
    *,
    code: str,
    read_on: str,
    odometer_km: int,
    source: str = "manual",
    actor: str = "cli",
) -> dict[str, object]:
    """Record an odometer reading that never runs backwards.

    Returns the reading plus the exact distance since the previous
    highest recorded reading for the vehicle.
    """
    require_date("read_on", read_on)
    _require_non_negative("odometer_km", odometer_km)
    with store.transaction():
        get_record(store, registry, "vehicle", vehicle_id)
        previous = last_odometer_km(store, registry, vehicle_id)
        if odometer_km < previous:
            raise ValidationError(f"odometer_km {odometer_km} is below last recorded {previous}")
        reading = create_record(
            store,
            registry,
            "odometer-reading",
            {
                "code": code,
                "vehicle_id": vehicle_id,
                "read_on": read_on,
                "odometer_km": odometer_km,
                "source": source,
            },
            actor=actor,
        )
    return {"reading": reading, "distance_km": odometer_km - previous}


def complete_vehicle_inspection(
    store: Store,
    registry: SpecRegistry,
    inspection_id: int,
    *,
    checks_passed: int,
    defects: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a planned inspection with its exact score/outcome."""
    with store.transaction():
        inspection = get_record(store, registry, "vehicle-inspection", inspection_id)
        if str(inspection["status"]) != "planned":
            raise ConflictError(
                f"vehicle inspection {inspection['code']} is {inspection['status']}, not planned"
            )
        score, outcome = inspection_outcome(
            checks_passed, row_int(inspection, "checks_total"), defects
        )
        update_record(
            store,
            registry,
            "vehicle-inspection",
            inspection_id,
            {"checks_passed": checks_passed, "defects": defects, "score_bp": score},
            actor=actor,
        )
        return transition_record(
            store, registry, "vehicle-inspection", inspection_id, outcome, actor=actor
        )


def complete_fleet_service(
    store: Store,
    registry: SpecRegistry,
    service_id: int,
    *,
    completed_on: str,
    odometer_km: int,
    cost_cents: int = 0,
    interval_days: int = 180,
    interval_km: int = 20000,
    next_code: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a scheduled service and book the next one.

    The next service is due one interval after completion by date
    and odometer; with no ``next_code`` only completion is stored.
    """
    require_date("completed_on", completed_on)
    _require_non_negative("odometer_km", odometer_km)
    _require_non_negative("cost_cents", cost_cents)
    due = next_service_due(
        completed_on=completed_on,
        odometer_km=odometer_km,
        interval_days=interval_days,
        interval_km=interval_km,
    )
    with store.transaction():
        service = get_record(store, registry, "fleet-service", service_id)
        if str(service["status"]) != "scheduled":
            raise ConflictError(
                f"fleet service {service['code']} is {service['status']}, not scheduled"
            )
        update_record(
            store,
            registry,
            "fleet-service",
            service_id,
            {
                "completed_on": completed_on,
                "completed_odometer_km": odometer_km,
                "cost_cents": cost_cents,
            },
            actor=actor,
        )
        completed = transition_record(
            store, registry, "fleet-service", service_id, "completed", actor=actor
        )
        following = None
        if next_code:
            following = create_record(
                store,
                registry,
                "fleet-service",
                {
                    "code": next_code,
                    "vehicle_id": row_int(service, "vehicle_id"),
                    "kind": str(service["kind"]),
                    "due_on": due.due_on,
                    "due_odometer_km": due.due_odometer_km,
                },
                actor=actor,
            )
    return {"service": completed, "next_service": following, "next_due": due}


def sweep_driver_checks(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Move licence checks to expiring/expired as their dates land.

    Suspended checks are a management state and are left alone;
    every other check follows its expiry date exactly.
    """
    require_date("on_date", on_date)
    moved: list[dict[str, object]] = []
    with store.transaction():
        checks = list_all_records(store, registry, "driver-check")
        for check in checks:
            if str(check["status"]) == "suspended":
                continue
            target = licence_status(str(check["licence_expires_on"]), on_date)
            if target != str(check["status"]):
                moved.append(
                    transition_record(
                        store, registry, "driver-check", row_int(check, "id"), target, actor=actor
                    )
                )
    return {"on_date": on_date, "moved": len(moved), "checks": moved}
