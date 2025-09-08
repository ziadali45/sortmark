"""Warehouse loading slots: timing rules and booking."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_positive as _require_positive
from sortmark.records import get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def slot_end_minute(start_minute: int, duration_minutes: int) -> int:
    """Minute of day a loading slot ends, capped at midnight."""
    if isinstance(start_minute, bool) or not 0 <= start_minute <= 1439:
        raise ValidationError("start_minute must be between 0 and 1439")
    _require_positive("duration_minutes", duration_minutes)
    return min(1440, start_minute + duration_minutes)


def slots_overlap(
    first_start: int, first_duration: int, second_start: int, second_duration: int
) -> bool:
    """Whether two loading slots on one bay overlap in time."""
    first_end = slot_end_minute(first_start, first_duration)
    second_end = slot_end_minute(second_start, second_duration)
    return first_start < second_end and second_start < first_end


def book_loading_slot(
    store: Store, registry: SpecRegistry, slot_id: int, *, quantity_kg: int, actor: str = "cli"
) -> dict[str, object]:
    """Book kilograms against an open loading slot.

    Bookings accumulate up to slot capacity and the slot moves to
    booked on the first booking; overlapping booked slots on the
    same bay and day refuse a new booking at booking time.
    """
    _require_positive("quantity_kg", quantity_kg)
    with store.transaction():
        slot = get_record(store, registry, "loading-slot", slot_id)
        if str(slot["status"]) not in ("open", "booked"):
            raise ConflictError(f"loading slot {slot['code']} is {slot['status']}, not bookable")
        booked = row_int(slot, "booked_kg") + quantity_kg
        if booked > row_int(slot, "capacity_kg"):
            raise ConflictError(
                f"slot {slot['code']} capacity {slot['capacity_kg']} kg cannot take "
                f"{quantity_kg} kg more"
            )
        same_day = list_all_records(
            store, registry, "loading-slot", filters={"bay_id": row_int(slot, "bay_id")}
        )
        for other in same_day:
            if row_int(other, "id") == slot_id or str(other["status"]) not in ("booked", "loading"):
                continue
            if str(other["slot_on"]) != str(slot["slot_on"]):
                continue
            if slots_overlap(
                row_int(slot, "start_minute"),
                row_int(slot, "duration_minutes"),
                row_int(other, "start_minute"),
                row_int(other, "duration_minutes"),
            ):
                raise ConflictError(f"slot {slot['code']} overlaps booked slot {other['code']}")
        updated = update_record(
            store, registry, "loading-slot", slot_id, {"booked_kg": booked}, actor=actor
        )
        if str(updated["status"]) == "open":
            updated = transition_record(
                store, registry, "loading-slot", slot_id, "booked", actor=actor
            )
    return updated
