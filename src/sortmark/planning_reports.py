"""Planning operations on live plans, and planning reports.

Each operation runs in one transaction through the declared
status transitions, with exact figures from
:mod:`sortmark.planning`; reports aggregate in SQL and only
divide in Python, so figures reproduce from stored totals.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.planning import (
    LIVE_RESERVATION_STATUSES,
    breach_threshold_bp,
    coverage_bp,
    dates_overlap,
    effective_capacity_kg,
    forecast_bias_bp,
    forecast_error_bp,
    mape_bp,
    mean_bias_bp,
    refresh_line_capacity,
    refresh_plan_totals,
    shortage_kg,
    utilisation_bp,
    variance_bp,
    variance_kg,
)
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def reservation_conflicts(
    store: Store,
    registry: SpecRegistry,
    *,
    line_id: int,
    starts_on: str,
    ends_on: str,
    reserved_minutes: int,
    capacity_id: int | None = None,
) -> tuple[str, ...]:
    """Why a new reservation would clash: overlapping live
    minutes beyond productive capacity, or approved downtime."""
    require_date("starts_on", starts_on)
    require_date("ends_on", ends_on)
    if ends_on < starts_on:
        raise ValidationError("ends_on must not be before starts_on")
    if isinstance(reserved_minutes, bool) or not isinstance(reserved_minutes, int):
        raise ValidationError("reserved_minutes must be an integer")
    if reserved_minutes <= 0:
        raise ValidationError("reserved_minutes must be positive")
    conflicts: list[str] = []
    existing = list_records(
        store, registry, "capacity-reservation", filters={"line_id": line_id}, limit=1000
    )
    live = [
        row
        for row in existing
        if str(row["status"]) in LIVE_RESERVATION_STATUSES
        and dates_overlap(str(row["starts_on"]), str(row["ends_on"]), starts_on, ends_on)
    ]
    if capacity_id is not None:
        capacity = get_record(store, registry, "line-capacity", capacity_id)
        productive = row_int(capacity, "available_minutes") - row_int(
            capacity, "downtime_minutes"
        )
        booked = sum(row_int(row, "reserved_minutes") for row in live)
        if booked + reserved_minutes > productive:
            conflicts.append(
                f"line reservations {booked + reserved_minutes} minutes "
                f"exceed productive capacity {productive} minutes"
            )
    windows = list_records(
        store, registry, "downtime-window-plan", filters={"line_id": line_id}, limit=1000
    )
    for window in windows:
        if str(window["status"]) == "approved" and dates_overlap(
            str(window["starts_on"]), str(window["ends_on"]), starts_on, ends_on
        ):
            conflicts.append(
                f"approved downtime window {window['code']} overlaps the reservation"
            )
    return tuple(conflicts)


def reserve_capacity(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    plan_line_id: int,
    reserved_minutes: int,
    reserved_kg: int,
    starts_on: str,
    ends_on: str,
    capacity_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Hold line minutes for a plan line; created ``held`` and
    a still-planned line moves to ``scheduled`` atomically."""
    line = get_record(store, registry, "plan-line", plan_line_id)
    if str(line["status"]) not in ("planned", "scheduled"):
        raise ConflictError(f"plan line {line['code']} is {line['status']}, not reservable")
    if isinstance(reserved_kg, bool) or not isinstance(reserved_kg, int) or reserved_kg < 0:
        raise ValidationError("reserved_kg must be a non-negative integer")
    conflicts = reservation_conflicts(
        store,
        registry,
        line_id=row_int(line, "line_id"),
        starts_on=starts_on,
        ends_on=ends_on,
        reserved_minutes=reserved_minutes,
        capacity_id=capacity_id,
    )
    if conflicts:
        raise ConflictError("; ".join(conflicts))
    values: dict[str, object] = {
        "code": code,
        "plan_line_id": plan_line_id,
        "line_id": row_int(line, "line_id"),
        "reserved_minutes": reserved_minutes,
        "reserved_kg": reserved_kg,
        "starts_on": starts_on,
        "ends_on": ends_on,
    }
    if capacity_id is not None:
        values["capacity_id"] = capacity_id
    with store.transaction():
        reservation = create_record(
            store, registry, "capacity-reservation", values, actor=actor
        )
        if str(line["status"]) == "planned":
            transition_record(
                store, registry, "plan-line", plan_line_id, "scheduled", actor=actor
            )
    return reservation


def record_actual(
    store: Store,
    registry: SpecRegistry,
    plan_line_id: int,
    *,
    actual_kg: int,
    on_date: str,
    complete: bool = False,
    actor: str = "cli",
) -> dict[str, object]:
    """Record aggregate actual kg against a plan line (runs
    stay in the stock domain); variance and totals refresh
    atomically, ``complete`` closes the line."""
    if isinstance(actual_kg, bool) or not isinstance(actual_kg, int) or actual_kg < 0:
        raise ValidationError("actual_kg must be a non-negative integer")
    require_date("on_date", on_date)
    line = get_record(store, registry, "plan-line", plan_line_id)
    if str(line["status"]) not in ("scheduled", "in_progress"):
        raise ConflictError(f"plan line {line['code']} is {line['status']}, not live")
    plan = get_record(store, registry, "production-plan", row_int(line, "plan_id"))
    if str(plan["status"]) not in ("frozen", "active"):
        raise ConflictError(f"plan {plan['code']} is {plan['status']}, not frozen or active")
    planned = row_int(line, "planned_kg")
    with store.transaction():
        if str(line["status"]) == "scheduled":
            transition_record(
                store, registry, "plan-line", plan_line_id, "in_progress", actor=actor
            )
        updated = update_record(
            store,
            registry,
            "plan-line",
            plan_line_id,
            {
                "actual_kg": actual_kg,
                "variance_kg": variance_kg(planned, actual_kg),
                "variance_bp": variance_bp(planned, actual_kg),
            },
            actor=actor,
        )
        if complete:
            updated = transition_record(
                store, registry, "plan-line", plan_line_id, "completed", actor=actor
            )
        refresh_plan_totals(store, registry, row_int(plan, "id"), actor=actor)
    return updated


def raise_variance_review(
    store: Store,
    registry: SpecRegistry,
    plan_line_id: int,
    *,
    code: str,
    reviewed_on: str,
    cause: str = "other",
    action: str = "",
    actor: str = "cli",
) -> dict[str, object] | None:
    """Open a variance review on threshold breach, else ``None``;
    the review carries the exact figures it was raised on."""
    require_date("reviewed_on", reviewed_on)
    line = get_record(store, registry, "plan-line", plan_line_id)
    plan = get_record(store, registry, "production-plan", row_int(line, "plan_id"))
    planned = row_int(line, "planned_kg")
    actual = row_int(line, "actual_kg")
    drift_bp = variance_bp(planned, actual)
    if not breach_threshold_bp(drift_bp, row_int(plan, "variance_threshold_bp")):
        return None
    return create_record(
        store,
        registry,
        "plan-variance-review",
        {
            "code": code,
            "plan_id": row_int(plan, "id"),
            "plan_line_id": plan_line_id,
            "reviewed_on": reviewed_on,
            "planned_kg": planned,
            "actual_kg": actual,
            "variance_kg": variance_kg(planned, actual),
            "variance_bp": drift_bp,
            "cause": cause,
            "action": action,
        },
        actor=actor,
    )


def score_forecast(
    store: Store,
    registry: SpecRegistry,
    forecast_id: int,
    *,
    actual_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Score a published forecast against the actual inbound kg."""
    if isinstance(actual_kg, bool) or not isinstance(actual_kg, int) or actual_kg < 0:
        raise ValidationError("actual_kg must be a non-negative integer")
    forecast = get_record(store, registry, "material-forecast", forecast_id)
    if str(forecast["status"]) != "published":
        raise ConflictError(
            f"forecast {forecast['code']} is {forecast['status']}, not published"
        )
    forecast_kg = row_int(forecast, "forecast_kg")
    with store.transaction():
        update_record(
            store,
            registry,
            "material-forecast",
            forecast_id,
            {
                "actual_kg": actual_kg,
                "error_bp": forecast_error_bp(forecast_kg, actual_kg),
                "bias_bp": forecast_bias_bp(forecast_kg, actual_kg),
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "material-forecast", forecast_id, "scored", actor=actor
        )


def confirm_availability(
    store: Store, registry: SpecRegistry, availability_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Confirm availability with exact shortage/coverage; a
    named forecast must be published and cover the same stream."""
    row = get_record(store, registry, "material-availability", availability_id)
    if str(row["status"]) != "draft":
        raise ConflictError(f"availability {row['code']} is {row['status']}, not draft")
    if row["forecast_id"] is not None:
        forecast = get_record(
            store, registry, "material-forecast", row_int(row, "forecast_id")
        )
        if str(forecast["status"]) not in ("published", "scored"):
            raise ConflictError(
                f"forecast {forecast['code']} is {forecast['status']}, not published"
            )
        if row_int(forecast, "material_id") != row_int(row, "material_id") or row_int(
            forecast, "facility_id"
        ) != row_int(row, "facility_id"):
            raise ConflictError(f"forecast {forecast['code']} covers another stream")
    available = row_int(row, "available_kg")
    committed = row_int(row, "committed_kg")
    with store.transaction():
        update_record(
            store,
            registry,
            "material-availability",
            availability_id,
            {
                "shortage_kg": shortage_kg(available, committed),
                "coverage_bp": coverage_bp(available, committed),
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "material-availability", availability_id, "confirmed", actor=actor
        )


def approve_downtime_window(
    store: Store, registry: SpecRegistry, window_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Approve a downtime window: minutes join the capacity
    row, exact kg impact stored, utilisation refreshed, all
    atomically; downtime past available minutes is refused."""
    window = get_record(store, registry, "downtime-window-plan", window_id)
    if str(window["status"]) != "proposed":
        raise ConflictError(f"downtime window {window['code']} is {window['status']}")
    planned_minutes = row_int(window, "planned_minutes")
    if planned_minutes <= 0:
        raise ValidationError("planned_minutes must be positive to approve")
    capacity = None
    impact_kg = 0
    if window["capacity_id"] is not None:
        capacity = get_record(store, registry, "line-capacity", row_int(window, "capacity_id"))
        if row_int(capacity, "line_id") != row_int(window, "line_id"):
            raise ConflictError(f"capacity {capacity['code']} is for another line")
        available = row_int(capacity, "available_minutes")
        new_downtime = row_int(capacity, "downtime_minutes") + planned_minutes
        if new_downtime > available:
            raise ConflictError(
                f"downtime {new_downtime} minutes exceeds available {available} minutes"
            )
        before = effective_capacity_kg(
            row_int(capacity, "capacity_kg"), available, row_int(capacity, "downtime_minutes")
        )
        after = effective_capacity_kg(row_int(capacity, "capacity_kg"), available, new_downtime)
        impact_kg = before - after
    with store.transaction():
        update_record(
            store,
            registry,
            "downtime-window-plan",
            window_id,
            {"capacity_impact_kg": impact_kg},
            actor=actor,
        )
        approved = transition_record(
            store, registry, "downtime-window-plan", window_id, "approved", actor=actor
        )
        if capacity is not None:
            update_record(
                store,
                registry,
                "line-capacity",
                row_int(capacity, "id"),
                {
                    "downtime_minutes": row_int(capacity, "downtime_minutes")
                    + planned_minutes
                },
                actor=actor,
            )
            refresh_line_capacity(store, registry, row_int(capacity, "id"), actor=actor)
    return approved


def complete_plan(
    store: Store, registry: SpecRegistry, plan_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Complete an active plan whose lines are all settled."""
    plan = get_record(store, registry, "production-plan", plan_id)
    if str(plan["status"]) != "active":
        raise ConflictError(f"plan {plan['code']} is {plan['status']}, not active")
    lines = list_records(
        store, registry, "plan-line", filters={"plan_id": plan_id}, limit=1000
    )
    open_lines = [
        row for row in lines if str(row["status"]) in ("planned", "scheduled", "in_progress")
    ]
    if open_lines:
        codes = ", ".join(str(row["code"]) for row in open_lines)
        raise ConflictError(f"plan {plan['code']} has open plan lines: {codes}")
    with store.transaction():
        refresh_plan_totals(store, registry, plan_id, actor=actor)
        return transition_record(
            store, registry, "production-plan", plan_id, "completed", actor=actor
        )


def sweep_reservations(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Expire stale held reservations; confirmed ones never sweep."""
    require_date("on_date", on_date)
    expired: list[dict[str, object]] = []
    with store.transaction():
        stale = store.query(
            "SELECT id FROM capacity_reservations "
            "WHERE status = 'held' AND ends_on < ? ORDER BY ends_on, id",
            (on_date,),
        )
        for row in stale:
            expired.append(
                transition_record(
                    store,
                    registry,
                    "capacity-reservation",
                    row_int(row, "id"),
                    "expired",
                    actor=actor,
                )
            )
    return {"expired": expired}


def plan_summary(store: Store) -> list[dict[str, object]]:
    """Planned versus actual kg per plan, with signed variance bp."""
    rows = store.query(
        "SELECT p.id AS plan_id, p.code, p.facility_id, p.horizon, p.starts_on, "
        "p.ends_on, p.status, COUNT(l.id) AS lines, "
        "COALESCE(SUM(l.planned_kg), 0) AS planned_kg, "
        "COALESCE(SUM(l.actual_kg), 0) AS actual_kg "
        "FROM production_plans p LEFT JOIN plan_lines l "
        "ON l.plan_id = p.id AND l.status != 'cancelled' "
        "GROUP BY p.id ORDER BY p.starts_on, p.code"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        planned, actual = row_int(row, "planned_kg"), row_int(row, "actual_kg")
        report.append(
            {**row, "variance_kg": variance_kg(planned, actual),
             "variance_bp": variance_bp(planned, actual)}
        )
    return report


def line_utilisation(store: Store) -> list[dict[str, object]]:
    """Effective capacity and utilisation per capacity row."""
    rows = store.query(
        "SELECT c.id AS capacity_id, c.code, c.line_id, c.starts_on, c.ends_on, "
        "c.available_minutes, c.downtime_minutes, c.capacity_kg, "
        "c.effective_capacity_kg, c.planned_kg, c.status "
        "FROM line_capacities c ORDER BY c.starts_on, c.code"
    )
    return [
        {
            **row,
            "utilisation_bp": utilisation_bp(
                row_int(row, "planned_kg"), row_int(row, "effective_capacity_kg")
            ),
            "headroom_kg": row_int(row, "effective_capacity_kg") - row_int(row, "planned_kg"),
        }
        for row in rows
    ]


def forecast_accuracy(store: Store) -> list[dict[str, object]]:
    """Exact MAPE and bias per material over scored forecasts."""
    rows = store.query(
        "SELECT material_id, forecast_kg, actual_kg FROM material_forecasts "
        "WHERE status = 'scored' AND forecast_kg > 0 ORDER BY material_id, starts_on, id"
    )
    by_material: dict[int, list[tuple[int, int]]] = {}
    for row in rows:
        by_material.setdefault(row_int(row, "material_id"), []).append(
            (row_int(row, "forecast_kg"), row_int(row, "actual_kg"))
        )
    return [
        {
            "material_id": material_id,
            "periods": len(pairs),
            "forecast_kg": sum(pair[0] for pair in pairs),
            "actual_kg": sum(pair[1] for pair in pairs),
            "mape_bp": mape_bp(pairs),
            "bias_bp": mean_bias_bp(pairs),
        }
        for material_id, pairs in sorted(by_material.items())
    ]


def open_variance_reviews(store: Store) -> list[dict[str, object]]:
    """Open/actioned variance reviews, largest drift first."""
    return store.query(
        "SELECT id AS review_id, code, plan_id, plan_line_id, reviewed_on, "
        "planned_kg, actual_kg, variance_kg, variance_bp, cause, status "
        "FROM plan_variance_reviews WHERE status IN ('open', 'actioned') "
        "ORDER BY ABS(variance_bp) DESC, reviewed_on, code"
    )


def material_coverage(store: Store) -> list[dict[str, object]]:
    """Availability versus commitment per material, with shortage."""
    rows = store.query(
        "SELECT material_id, COUNT(*) AS rows_count, SUM(available_kg) AS available_kg, "
        "SUM(committed_kg) AS committed_kg FROM material_availabilities "
        "WHERE status = 'confirmed' GROUP BY material_id ORDER BY material_id"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        available, committed = row_int(row, "available_kg"), row_int(row, "committed_kg")
        report.append(
            {**row, "shortage_kg": shortage_kg(available, committed),
             "coverage_bp": coverage_bp(available, committed)}
        )
    return report
