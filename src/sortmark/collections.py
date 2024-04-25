"""Collections operations: rounds, stops, containers, service points.

Round totals move only through stop collections and weighings,
each in one transaction with its checks under the write lock.
A missed stop creates its missed-collection record in the same
commit, and a service point's next due date rolls from the
collection that actually happened. Reports live in
:mod:`sortmark.collections_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import add_days, days_between, require_date

STANDARD_SHIFT_MINUTES = 480


def completion_bp(completed_stops: int, planned_stops: int) -> int:
    """Share of planned stops completed, in basis points."""
    require_non_negative("completed_stops", completed_stops)
    require_non_negative("planned_stops", planned_stops)
    if completed_stops > planned_stops:
        raise ValidationError("completed_stops cannot exceed planned_stops")
    if planned_stops == 0:
        return 0
    return ratio_bp(completed_stops, planned_stops)


def kg_per_stop(collected_kg: int, completed_stops: int) -> int:
    """Average kilograms per completed stop, half-up."""
    require_non_negative("collected_kg", collected_kg)
    require_positive("completed_stops", completed_stops)
    return div_half_up(collected_kg, completed_stops)


def yield_bp(collected_kg: int, planned_kg: int) -> int:
    """Collected weight against plan, in basis points."""
    require_non_negative("collected_kg", collected_kg)
    require_non_negative("planned_kg", planned_kg)
    if planned_kg == 0:
        return 0
    return ratio_bp(collected_kg, planned_kg)


def missed_rate_bp(missed_stops: int, planned_stops: int) -> int:
    """Missed share of planned stops, in basis points."""
    require_non_negative("missed_stops", missed_stops)
    require_non_negative("planned_stops", planned_stops)
    if missed_stops > planned_stops:
        raise ValidationError("missed_stops cannot exceed planned_stops")
    if planned_stops == 0:
        return 0
    return ratio_bp(missed_stops, planned_stops)


def container_fill_bp(current_kg: int, capacity_kg: int) -> int:
    """Container fill share in basis points, floored."""
    require_non_negative("current_kg", current_kg)
    require_positive("capacity_kg", capacity_kg)
    if current_kg > capacity_kg:
        raise ValidationError("current_kg cannot exceed capacity_kg")
    return ratio_bp(current_kg, capacity_kg)


def net_weight_kg(gross_kg: int, tare_kg: int) -> int:
    """Weighbridge net from gross and tare."""
    require_non_negative("gross_kg", gross_kg)
    require_non_negative("tare_kg", tare_kg)
    if tare_kg > gross_kg:
        raise ValidationError("tare_kg cannot exceed gross_kg")
    return gross_kg - tare_kg


def overtime_minutes(minutes_worked: int) -> int:
    """Crew minutes past a standard shift."""
    require_non_negative("minutes_worked", minutes_worked)
    return max(0, minutes_worked - STANDARD_SHIFT_MINUTES)


def next_due_date(last_collected_on: str, frequency_days: int) -> str:
    """Next service due date one frequency after a collection."""
    require_positive("frequency_days", frequency_days)
    return add_days("last_collected_on", last_collected_on, frequency_days)


def overdue_days(next_due_on: str, on_date: str) -> int:
    """Whole days a service point is past due, never negative."""
    return max(0, days_between("next_due_on", next_due_on, "on_date", on_date))


def start_round(
    store: Store, registry: SpecRegistry, round_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Start a planned collection round."""
    with store.transaction():
        round_row = get_record(store, registry, "collection-round", round_id)
        if str(round_row["status"]) != "planned":
            raise ConflictError(f"round {round_row['code']} is {round_row['status']}")
        return transition_record(
            store, registry, "collection-round", round_id, "in_progress", actor=actor
        )


def collect_stop(
    store: Store,
    registry: SpecRegistry,
    stop_id: int,
    *,
    collected_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Collect one stop and roll its weight into the round totals."""
    require_non_negative("collected_kg", collected_kg)
    with store.transaction():
        stop = get_record(store, registry, "collection-stop", stop_id)
        if str(stop["status"]) not in ("pending", "missed"):
            raise ConflictError(f"stop {stop['code']} is {stop['status']}")
        round_row = get_record(store, registry, "collection-round", row_int(stop, "round_id"))
        if str(round_row["status"]) != "in_progress":
            raise ConflictError(f"round {round_row['code']} is {round_row['status']}")
        update_record(
            store,
            registry,
            "collection-stop",
            stop_id,
            {"collected_kg": collected_kg},
            actor=actor,
        )
        collected = transition_record(
            store, registry, "collection-stop", stop_id, "collected", actor=actor
        )
        updated_round = update_record(
            store,
            registry,
            "collection-round",
            row_int(round_row, "id"),
            {
                "completed_stops": row_int(round_row, "completed_stops") + 1,
                "collected_kg": row_int(round_row, "collected_kg") + collected_kg,
            },
            actor=actor,
        )
    return {"stop": collected, "round": updated_round}


def miss_stop(
    store: Store,
    registry: SpecRegistry,
    stop_id: int,
    *,
    code: str,
    reported_on: str,
    reason: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Miss one stop and raise its missed-collection record."""
    require_date("reported_on", reported_on)
    with store.transaction():
        stop = get_record(store, registry, "collection-stop", stop_id)
        if str(stop["status"]) != "pending":
            raise ConflictError(f"stop {stop['code']} is {stop['status']}")
        round_row = get_record(store, registry, "collection-round", row_int(stop, "round_id"))
        if str(round_row["status"]) != "in_progress":
            raise ConflictError(f"round {round_row['code']} is {round_row['status']}")
        missed = transition_record(
            store, registry, "collection-stop", stop_id, "missed", actor=actor
        )
        record = create_record(
            store,
            registry,
            "missed-collection",
            {
                "code": code,
                "stop_id": stop_id,
                "round_id": row_int(round_row, "id"),
                "party_id": row_int(round_row, "party_id"),
                "reported_on": reported_on,
                "reason": reason,
            },
            actor=actor,
        )
    return {"stop": missed, "missed_collection": record}


def complete_round(
    store: Store, registry: SpecRegistry, round_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Complete a round once no stop is still pending."""
    with store.transaction():
        round_row = get_record(store, registry, "collection-round", round_id)
        if str(round_row["status"]) != "in_progress":
            raise ConflictError(f"round {round_row['code']} is {round_row['status']}")
        stops = list_all_records(store, registry, "collection-stop", filters={"round_id": round_id})
        pending = [stop for stop in stops if str(stop["status"]) == "pending"]
        if pending:
            raise ConflictError(f"round {round_row['code']} has {len(pending)} pending stops")
        completed = transition_record(
            store, registry, "collection-round", round_id, "completed", actor=actor
        )
    return {
        "round": completed,
        "completion_bp": completion_bp(
            row_int(completed, "completed_stops"), row_int(completed, "planned_stops")
        ),
        "yield_bp": yield_bp(row_int(completed, "collected_kg"), row_int(completed, "planned_kg")),
    }


def complete_container_delivery(
    store: Store, registry: SpecRegistry, delivery_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Complete a container delivery, exchange or removal.

    Deliver puts an available container on site for the party,
    exchange empties a full one back to available, and remove
    takes an on-site container back to the yard.
    """
    with store.transaction():
        delivery = get_record(store, registry, "container-delivery", delivery_id)
        if str(delivery["status"]) != "scheduled":
            raise ConflictError(f"delivery {delivery['code']} is {delivery['status']}")
        container = get_record(
            store, registry, "container-asset", row_int(delivery, "container_id")
        )
        action = str(delivery["action"])
        status = str(container["status"])
        if action == "deliver":
            if status != "available":
                raise ConflictError(f"container {container['code']} is {status}")
            update_record(
                store,
                registry,
                "container-asset",
                row_int(container, "id"),
                {"party_id": row_int(delivery, "party_id"), "current_kg": 0},
                actor=actor,
            )
            target = "on_site"
        elif action == "exchange":
            if status not in ("on_site", "full"):
                raise ConflictError(f"container {container['code']} is {status}")
            update_record(
                store,
                registry,
                "container-asset",
                row_int(container, "id"),
                {"current_kg": 0},
                actor=actor,
            )
            target = "available"
            if status == "on_site":
                transition_record(
                    store,
                    registry,
                    "container-asset",
                    row_int(container, "id"),
                    "full",
                    actor=actor,
                )
        else:
            if status not in ("on_site", "full"):
                raise ConflictError(f"container {container['code']} is {status}")
            target = "available"
        updated = transition_record(
            store, registry, "container-asset", row_int(container, "id"), target, actor=actor
        )
        completed = transition_record(
            store, registry, "container-delivery", delivery_id, "completed", actor=actor
        )
    return {"delivery": completed, "container": updated}


def weigh_round(
    store: Store,
    registry: SpecRegistry,
    round_id: int,
    *,
    code: str,
    weighed_on: str,
    gross_kg: int,
    tare_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Weigh a round back at the plant and store the net."""
    require_date("weighed_on", weighed_on)
    net = net_weight_kg(gross_kg, tare_kg)
    with store.transaction():
        round_row = get_record(store, registry, "collection-round", round_id)
        if str(round_row["status"]) not in ("in_progress", "completed"):
            raise ConflictError(f"round {round_row['code']} is {round_row['status']}")
        weighing = create_record(
            store,
            registry,
            "round-weighing",
            {
                "code": code,
                "round_id": round_id,
                "weighed_on": weighed_on,
                "gross_kg": gross_kg,
                "tare_kg": tare_kg,
                "net_kg": net,
            },
            actor=actor,
        )
    return {
        "weighing": weighing,
        "net_kg": net,
        "variance_kg": net - row_int(round_row, "collected_kg"),
    }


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
