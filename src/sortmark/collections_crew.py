"""Collections crew and service points: reschedule, shifts, dues."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import add_days, require_date

STANDARD_SHIFT_MINUTES = 480


def overtime_minutes(minutes_worked: int) -> int:
    """Crew minutes past a standard shift."""
    require_non_negative("minutes_worked", minutes_worked)
    return max(0, minutes_worked - STANDARD_SHIFT_MINUTES)


def next_due_date(last_collected_on: str, frequency_days: int) -> str:
    """Next service due date one frequency after a collection."""
    require_positive("frequency_days", frequency_days)
    return add_days("last_collected_on", last_collected_on, frequency_days)


def reschedule_missed(
    store: Store,
    registry: SpecRegistry,
    missed_id: int,
    *,
    rescheduled_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Reschedule a reported missed collection."""
    require_date("rescheduled_on", rescheduled_on)
    with store.transaction():
        missed = get_record(store, registry, "missed-collection", missed_id)
        if str(missed["status"]) != "reported":
            raise ConflictError(f"missed collection {missed['code']} is {missed['status']}")
        if rescheduled_on < str(missed["reported_on"]):
            raise ValidationError("rescheduled_on must not be before reported_on")
        update_record(
            store,
            registry,
            "missed-collection",
            missed_id,
            {"rescheduled_on": rescheduled_on},
            actor=actor,
        )
        return transition_record(
            store, registry, "missed-collection", missed_id, "rescheduled", actor=actor
        )


def complete_crew_shift(
    store: Store,
    registry: SpecRegistry,
    crew_id: int,
    *,
    minutes_worked: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a rostered crew shift with its worked minutes."""
    require_non_negative("minutes_worked", minutes_worked)
    if minutes_worked > 1440:
        raise ValidationError("minutes_worked cannot exceed 1440")
    with store.transaction():
        crew = get_record(store, registry, "collection-crew", crew_id)
        if str(crew["status"]) != "rostered":
            raise ConflictError(f"crew record {crew['code']} is {crew['status']}")
        update_record(
            store,
            registry,
            "collection-crew",
            crew_id,
            {"minutes_worked": minutes_worked},
            actor=actor,
        )
        worked = transition_record(
            store, registry, "collection-crew", crew_id, "worked", actor=actor
        )
    return {"crew": worked, "overtime_minutes": overtime_minutes(minutes_worked)}


def collect_service_point(
    store: Store,
    registry: SpecRegistry,
    point_id: int,
    *,
    collected_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Collect a service point and roll its next due date."""
    require_date("collected_on", collected_on)
    with store.transaction():
        point = get_record(store, registry, "service-point", point_id)
        if str(point["status"]) != "active":
            raise ConflictError(f"service point {point['code']} is {point['status']}")
        last = str(point["last_collected_on"])
        if last and collected_on < last:
            raise ValidationError("collected_on must not be before the last collection")
        due = next_due_date(collected_on, row_int(point, "frequency_days"))
        updated = update_record(
            store,
            registry,
            "service-point",
            point_id,
            {"last_collected_on": collected_on, "next_due_on": due},
            actor=actor,
        )
    return {"service_point": updated, "next_due_on": due}
