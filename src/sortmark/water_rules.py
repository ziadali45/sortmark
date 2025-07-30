"""Pure water rules: tank levels, quality, leaks, targets.

Volumes are integer litres; pH and turbidity are tenths.
Quality verdicts flag readings drifting toward a limit as
marginal before they breach, and leak priority weights
severity by standing loss. Operations live in
:mod:`sortmark.water`, which re-exports these names.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.validation import add_days, days_between

PH_MIN_X10 = 60
PH_MAX_X10 = 90
TURBIDITY_MAX_NTU_X10 = 50
CONDUCTIVITY_MAX_US_CM = 2500
TANK_CLEAN_INTERVAL_DAYS = 180
LEAK_SEVERITY_WEIGHTS = {"minor": 1, "major": 3, "burst": 9}


def tank_fill_bp(capacity_litres: int, current_litres: int) -> int:
    """Tank fill share in basis points, floored."""
    require_positive("capacity_litres", capacity_litres)
    require_non_negative("current_litres", current_litres)
    if current_litres > capacity_litres:
        raise ValidationError("current_litres cannot exceed capacity_litres")
    return ratio_bp(current_litres, capacity_litres)


def tank_standing(capacity_litres: int, current_litres: int, low_level_litres: int) -> str:
    """Tank standing: empty, low, ok or full."""
    require_non_negative("low_level_litres", low_level_litres)
    fill = tank_fill_bp(capacity_litres, current_litres)
    if current_litres == 0:
        return "empty"
    if current_litres <= low_level_litres:
        return "low"
    if fill >= 9500:
        return "full"
    return "ok"


def days_of_supply(current_litres: int, daily_use_litres: int) -> int:
    """Whole days a tank lasts at a daily draw, floored."""
    require_non_negative("current_litres", current_litres)
    require_positive("daily_use_litres", daily_use_litres)
    return current_litres // daily_use_litres


def source_headroom_bp(daily_limit_litres: int, used_litres: int) -> int:
    """Share of a source daily limit still unused, in bp."""
    require_positive("daily_limit_litres", daily_limit_litres)
    require_non_negative("used_litres", used_litres)
    if used_litres > daily_limit_litres:
        raise ValidationError("used_litres cannot exceed daily_limit_litres")
    return ratio_bp(daily_limit_litres - used_litres, daily_limit_litres)


def water_cost_cents(litres: int, cost_cents_per_kilolitre: int) -> int:
    """Cost of a volume at a per-kilolitre rate, rounded half up."""
    require_non_negative("litres", litres)
    require_non_negative("cost_cents_per_kilolitre", cost_cents_per_kilolitre)
    return div_half_up(litres * cost_cents_per_kilolitre, 1000)


def dust_rate_litres_per_minute(litres_used: int, duration_minutes: int) -> int:
    """Dust suppression application rate, litres per minute floored."""
    require_non_negative("litres_used", litres_used)
    require_positive("duration_minutes", duration_minutes)
    return litres_used // duration_minutes


def quality_verdict(ph_x10: int, turbidity_ntu_x10: int, conductivity_us_cm: int) -> str:
    """Water quality verdict: pass, marginal or fail.

    Fail is any reading past its hard limit; marginal is a pass
    within ten percent of a limit, so recycled water drifting
    toward the edge is visible before it breaches.
    """
    require_non_negative("ph_x10", ph_x10)
    require_non_negative("turbidity_ntu_x10", turbidity_ntu_x10)
    require_non_negative("conductivity_us_cm", conductivity_us_cm)
    if ph_x10 < PH_MIN_X10 or ph_x10 > PH_MAX_X10:
        return "fail"
    if turbidity_ntu_x10 > TURBIDITY_MAX_NTU_X10:
        return "fail"
    if conductivity_us_cm > CONDUCTIVITY_MAX_US_CM:
        return "fail"
    if ph_x10 <= PH_MIN_X10 + 3 or ph_x10 >= PH_MAX_X10 - 3:
        return "marginal"
    if turbidity_ntu_x10 * 10 >= TURBIDITY_MAX_NTU_X10 * 9:
        return "marginal"
    if conductivity_us_cm * 10 >= CONDUCTIVITY_MAX_US_CM * 9:
        return "marginal"
    return "pass"


def leak_priority(severity: str, loss_litres_per_day: int, days_open: int) -> int:
    """Leak priority points: severity weight times standing loss.

    Standing loss is the daily rate accumulated over the days
    open, so an old minor leak can outrank a fresh major one.
    """
    if severity not in LEAK_SEVERITY_WEIGHTS:
        raise ValidationError(f"unknown leak severity {severity}")
    require_non_negative("loss_litres_per_day", loss_litres_per_day)
    require_non_negative("days_open", days_open)
    return LEAK_SEVERITY_WEIGHTS[severity] * loss_litres_per_day * max(days_open, 1) // 100


def target_progress_bp(target_litres: int, actual_litres: int) -> int:
    """Share of a water target used, in bp, uncapped."""
    require_positive("target_litres", target_litres)
    require_non_negative("actual_litres", actual_litres)
    return ratio_bp(actual_litres, target_litres)


def tank_clean_due(cleaned_on: str, on_date: str) -> str:
    """Tank cleaning standing: overdue, due_soon or ok."""
    due_on = add_days("cleaned_on", cleaned_on, TANK_CLEAN_INTERVAL_DAYS)
    days = days_between("on_date", on_date, "due_on", due_on)
    if days < 0:
        return "overdue"
    if days <= 14:
        return "due_soon"
    return "ok"
