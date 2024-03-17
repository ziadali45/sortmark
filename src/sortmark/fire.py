"""Fire prevention operations: services, alarms, hot loads, watches.

Checks and writes share one transaction so a zone cannot be
restricted, an extinguisher serviced or an alarm cleared on the
strength of a stale read. Temperatures are tenths of a degree
Celsius throughout; a thermal alarm only exists past its
camera's threshold, and a fire watch only completes when every
required check was walked. Reports live in
:mod:`sortmark.fire_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import ratio_bp, require_non_negative, require_positive
from sortmark.validation import add_days, days_between

RATING_WEIGHTS = {"low": 1, "medium": 2, "high": 4}
SERVICE_INTERVAL_DAYS = {"water": 365, "foam": 365, "co2": 365, "dry_powder": 365}
MIN_PRESSURE_BP = 8000
HYDRANT_MIN_FLOW_LPM = 1000
HYDRANT_MIN_PRESSURE_BAR_X10 = 15


def zone_stock_bp(max_stock_kg: int, current_stock_kg: int) -> int:
    """Zone fill share in basis points, floored."""
    require_positive("max_stock_kg", max_stock_kg)
    require_non_negative("current_stock_kg", current_stock_kg)
    if current_stock_kg > max_stock_kg:
        raise ValidationError("current_stock_kg cannot exceed max_stock_kg")
    return ratio_bp(current_stock_kg, max_stock_kg)


def zone_risk_score(risk_rating: str, max_stock_kg: int, current_stock_kg: int) -> int:
    """Weighted zone risk: rating weight times fill, in points.

    A full high-rated zone scores 40000; an empty zone scores 0
    whatever its rating, so the register sorts by live exposure.
    """
    if risk_rating not in RATING_WEIGHTS:
        raise ValidationError(f"unknown risk_rating {risk_rating}")
    return RATING_WEIGHTS[risk_rating] * zone_stock_bp(max_stock_kg, current_stock_kg) // 100


def extinguisher_due(next_service_on: str, on_date: str) -> str:
    """Service standing on a date: overdue, due_soon or ok."""
    days = days_between("on_date", on_date, "next_service_on", next_service_on)
    if days < 0:
        return "overdue"
    if days <= 30:
        return "due_soon"
    return "ok"


def pressure_ok(pressure_bp: int) -> bool:
    """Whether an extinguisher holds enough charge to rely on."""
    require_non_negative("pressure_bp", pressure_bp)
    if pressure_bp > 10000:
        raise ValidationError("pressure_bp cannot exceed 10000")
    return pressure_bp >= MIN_PRESSURE_BP


def next_service_date(kind: str, serviced_on: str) -> str:
    """Next service date one interval after a service."""
    if kind not in SERVICE_INTERVAL_DAYS:
        raise ValidationError(f"unknown extinguisher kind {kind}")
    return add_days("serviced_on", serviced_on, SERVICE_INTERVAL_DAYS[kind])


def alarm_pass_bp(devices_tested: int, devices_failed: int) -> int:
    """Share of tested alarm devices that passed, in basis points."""
    require_non_negative("devices_tested", devices_tested)
    require_non_negative("devices_failed", devices_failed)
    if devices_failed > devices_tested:
        raise ValidationError("devices_failed cannot exceed devices_tested")
    if devices_tested == 0:
        return 0
    return ratio_bp(devices_tested - devices_failed, devices_tested)


def hydrant_adequate(flow_litres_per_minute: int, pressure_bar_x10: int) -> bool:
    """Whether a hydrant meets flow and pressure minima together."""
    require_non_negative("flow_litres_per_minute", flow_litres_per_minute)
    require_non_negative("pressure_bar_x10", pressure_bar_x10)
    return (
        flow_litres_per_minute >= HYDRANT_MIN_FLOW_LPM
        and pressure_bar_x10 >= HYDRANT_MIN_PRESSURE_BAR_X10
    )


def thermal_excess_x10(peak_celsius_x10: int, threshold_celsius_x10: int) -> int:
    """Tenths of a degree a reading sits past its threshold."""
    require_non_negative("peak_celsius_x10", peak_celsius_x10)
    require_non_negative("threshold_celsius_x10", threshold_celsius_x10)
    return peak_celsius_x10 - threshold_celsius_x10


def thermal_severity(peak_celsius_x10: int, threshold_celsius_x10: int) -> str:
    """Alarm severity band from the excess over threshold."""
    excess = thermal_excess_x10(peak_celsius_x10, threshold_celsius_x10)
    if excess <= 0:
        return "none"
    if excess < 100:
        return "watch"
    if excess < 300:
        return "urgent"
    return "critical"


def hot_load_band(temperature_celsius_x10: int) -> str:
    """Handling band for a hot load by detected temperature."""
    require_non_negative("temperature_celsius_x10", temperature_celsius_x10)
    if temperature_celsius_x10 < 500:
        return "warm"
    if temperature_celsius_x10 < 800:
        return "hot"
    return "burning"


def watch_checks_required(duration_minutes: int, interval_minutes: int = 60) -> int:
    """Checks a fire watch owes: one per interval, rounded up."""
    require_positive("duration_minutes", duration_minutes)
    require_positive("interval_minutes", interval_minutes)
    return -(-duration_minutes // interval_minutes)


def watch_coverage_bp(checks_completed: int, checks_required: int) -> int:
    """Share of required watch checks walked, capped at full."""
    require_non_negative("checks_completed", checks_completed)
    require_non_negative("checks_required", checks_required)
    if checks_required == 0:
        return 10000
    return min(10000, ratio_bp(checks_completed, checks_required))
