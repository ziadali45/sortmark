"""Planning operations on live plans, and planning reports.

Reserving capacity, recording actuals against a plan line,
raising a variance review, scoring a forecast, approving a
planned downtime window and completing or sweeping plans are
the operations that keep a frozen plan honest; each runs in one
transaction through the declared status transitions, with exact
figures from :mod:`sortmark.planning`. The reports aggregate in
SQL and only divide in Python, so a reported utilisation, MAPE
or coverage figure reproduces from stored totals.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.planning import (
    LIVE_RESERVATION_STATUSES,
    breach_threshold_bp,
    coverage_bp,
    dates_overlap,
    forecast_bias_bp,
    forecast_error_bp,
    refresh_plan_totals,
    shortage_kg,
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
    """Why a new reservation would clash on one sorting line.

    Live reservations overlapping the dates share the line, so
    their minutes plus the new minutes must fit the capacity
    period's productive minutes when a capacity row is named;
    an approved downtime window overlapping the dates is a hard
    clash regardless of minutes.
    """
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
    """Hold line minutes for a planned or scheduled plan line.

    Refuses on any reservation conflict; the reservation is
    created ``held`` and a still-planned line moves to
    ``scheduled`` in the same transaction.
    """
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
    """Record aggregate actual kg against a plan line.

    This is the plan-versus-actual figure for the line, supplied
    in aggregate; sorting runs themselves stay in the stock
    domain. Variance kg/bp and plan totals refresh in the same
    transaction, and ``complete`` closes the line through its
    transition. The plan must be frozen or active.
    """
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
    """Open a variance review when a line breaches its threshold.

    Returns ``None`` when the line is inside the plan threshold,
    so a routine review sweep creates reviews only where the
    drift is real. The stored review carries the exact planned,
    actual and variance figures it was raised on.
    """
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
    """Confirm availability, storing shortage and coverage exactly.

    A named forecast must be published or scored and cover the
    same facility and material; availability never restates a
    forecast it does not match.
    """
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
