"""Planning capacity reservations on live plans.

Split from :mod:`sortmark.planning_reports`, which
re-exports these names. Each operation runs in one
transaction through the declared status transitions.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.planning import LIVE_RESERVATION_STATUSES, dates_overlap
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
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
    existing = list_all_records(
        store, registry, "capacity-reservation", filters={"line_id": line_id}
    )
    live = [
        row
        for row in existing
        if str(row["status"]) in LIVE_RESERVATION_STATUSES
        and dates_overlap(str(row["starts_on"]), str(row["ends_on"]), starts_on, ends_on)
    ]
    if capacity_id is not None:
        capacity = get_record(store, registry, "line-capacity", capacity_id)
        productive = row_int(capacity, "available_minutes") - row_int(capacity, "downtime_minutes")
        booked = sum(row_int(row, "reserved_minutes") for row in live)
        if booked + reserved_minutes > productive:
            conflicts.append(
                f"line reservations {booked + reserved_minutes} minutes "
                f"exceed productive capacity {productive} minutes"
            )
    windows = list_all_records(
        store, registry, "downtime-window-plan", filters={"line_id": line_id}
    )
    for window in windows:
        if str(window["status"]) == "approved" and dates_overlap(
            str(window["starts_on"]), str(window["ends_on"]), starts_on, ends_on
        ):
            conflicts.append(f"approved downtime window {window['code']} overlaps the reservation")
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
        reservation = create_record(store, registry, "capacity-reservation", values, actor=actor)
        if str(line["status"]) == "planned":
            transition_record(store, registry, "plan-line", plan_line_id, "scheduled", actor=actor)
    return reservation
