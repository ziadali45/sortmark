"""Water operations: tank levels, dust runs, quality, leaks, targets.

Checks and writes share one transaction so a tank cannot be
drawn below empty, a source cannot be used while offline, and a
target cannot close on a stale actual. Volumes are integer
litres; pH and turbidity are tenths. Reports live in
:mod:`sortmark.water_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import ratio_bp, require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import add_days, days_between, require_date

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
    return (litres * cost_cents_per_kilolitre + 500) // 1000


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


def record_tank_reading(
    store: Store,
    registry: SpecRegistry,
    tank_id: int,
    *,
    code: str,
    read_on: str,
    reader: str,
    level_litres: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a tank level reading and restate the tank level.

    A reading past capacity is a gauge or transcription error,
    refused rather than stored; reading and restatement land in
    one transaction so the tank never disagrees with its last
    reading.
    """
    require_date("read_on", read_on)
    require_non_negative("level_litres", level_litres)
    with store.transaction():
        tank = get_record(store, registry, "water-tank", tank_id)
        if str(tank["status"]) == "retired":
            raise ConflictError(f"tank {tank['code']} is retired")
        capacity = row_int(tank, "capacity_litres")
        if level_litres > capacity:
            raise ValidationError(f"level {level_litres} exceeds capacity {capacity}")
        reading = create_record(
            store,
            registry,
            "tank-reading",
            {
                "code": code,
                "tank_id": tank_id,
                "read_on": read_on,
                "reader": reader,
                "level_litres": level_litres,
            },
            actor=actor,
        )
        updated = update_record(
            store,
            registry,
            "water-tank",
            tank_id,
            {"current_litres": level_litres},
            actor=actor,
        )
    return {
        "reading": reading,
        "tank": updated,
        "fill_bp": tank_fill_bp(capacity, level_litres),
        "standing": tank_standing(capacity, level_litres, row_int(tank, "low_level_litres")),
    }


def _draw_from_tank(
    store: Store,
    registry: SpecRegistry,
    tank_id: int,
    litres: int,
    *,
    actor: str,
) -> dict[str, object]:
    """Draw litres from an in-service tank inside a transaction."""
    tank = get_record(store, registry, "water-tank", tank_id)
    if str(tank["status"]) != "in_service":
        raise ConflictError(f"tank {tank['code']} is {tank['status']}")
    current = row_int(tank, "current_litres")
    if litres > current:
        raise ConflictError(f"tank {tank['code']} holds {current} litres, cannot draw {litres}")
    return update_record(
        store,
        registry,
        "water-tank",
        tank_id,
        {"current_litres": current - litres},
        actor=actor,
    )


def record_dust_run(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    area: str,
    run_on: str,
    operator: str,
    duration_minutes: int,
    litres_used: int,
    tank_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a dust suppression run, drawing its tank down.

    The run and the tank draw land together: a run that would
    empty the tank past zero is refused whole, never recorded
    against water that was not there.
    """
    require_date("run_on", run_on)
    require_non_negative("litres_used", litres_used)
    rate = dust_rate_litres_per_minute(litres_used, duration_minutes)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "area": area,
            "run_on": run_on,
            "operator": operator,
            "duration_minutes": duration_minutes,
            "litres_used": litres_used,
        }
        tank: dict[str, object] | None = None
        if tank_id is not None:
            tank = _draw_from_tank(store, registry, tank_id, litres_used, actor=actor)
            values["tank_id"] = tank_id
        run = create_record(store, registry, "dust-suppression-run", values, actor=actor)
    return {"run": run, "tank": tank, "rate_litres_per_minute": rate}


def record_washdown(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    area: str,
    washed_on: str,
    operator: str,
    litres_used: int,
    detergent_ml: int = 0,
    tank_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a washdown, drawing its tank down in one transaction."""
    require_date("washed_on", washed_on)
    require_non_negative("litres_used", litres_used)
    require_non_negative("detergent_ml", detergent_ml)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "area": area,
            "washed_on": washed_on,
            "operator": operator,
            "litres_used": litres_used,
            "detergent_ml": detergent_ml,
        }
        tank: dict[str, object] | None = None
        if tank_id is not None:
            tank = _draw_from_tank(store, registry, tank_id, litres_used, actor=actor)
            values["tank_id"] = tank_id
        event = create_record(store, registry, "washdown-event", values, actor=actor)
    return {"event": event, "tank": tank}


def record_quality_test(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    tested_on: str,
    tester: str,
    ph_x10: int,
    turbidity_ntu_x10: int,
    conductivity_us_cm: int,
    source_id: int | None = None,
    tank_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a water quality test, restricting a failing source.

    A source whose water fails cannot supply dust suppression
    until a passing test lifts the restriction, so the test and
    the source transition land in one transaction.
    """
    require_date("tested_on", tested_on)
    verdict = quality_verdict(ph_x10, turbidity_ntu_x10, conductivity_us_cm)
    with store.transaction():
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "tested_on": tested_on,
            "tester": tester,
            "ph_x10": ph_x10,
            "turbidity_ntu_x10": turbidity_ntu_x10,
            "conductivity_us_cm": conductivity_us_cm,
        }
        if source_id is not None:
            source = get_record(store, registry, "water-source", source_id)
            if row_int(source, "facility_id") != facility_id:
                raise ConflictError(f"source {source['code']} is at another facility")
            values["source_id"] = source_id
        if tank_id is not None:
            values["tank_id"] = tank_id
        test = create_record(store, registry, "water-quality-test", values, actor=actor)
        source_status = ""
        if source_id is not None:
            source = get_record(store, registry, "water-source", source_id)
            if verdict == "fail" and str(source["status"]) == "active":
                source = transition_record(
                    store, registry, "water-source", source_id, "restricted", actor=actor
                )
            elif verdict == "pass" and str(source["status"]) == "restricted":
                source = transition_record(
                    store, registry, "water-source", source_id, "active", actor=actor
                )
            source_status = str(source["status"])
    return {"test": test, "verdict": verdict, "source_status": source_status}
