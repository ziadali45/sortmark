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

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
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
