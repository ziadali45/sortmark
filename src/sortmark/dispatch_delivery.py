"""Dispatch delivery and cancellation."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def active_allocations(
    store: Store, registry: SpecRegistry, booking_id: int
) -> list[dict[str, object]]:
    """Bale allocations still counting against a booking's capacity."""
    return store.query(
        "SELECT * FROM booking_bales WHERE booking_id = ? "
        "AND status IN ('allocated', 'loaded') ORDER BY id",
        (booking_id,),
    )


def deliver_booking(
    store: Store,
    registry: SpecRegistry,
    booking_id: int,
    *,
    delivered_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Deliver a dispatched booking; shipment and unit follow."""
    require_date("delivered_on", delivered_on)
    booking = get_record(store, registry, "dispatch-booking", booking_id)
    if booking["status"] != "dispatched":
        raise ConflictError(f"booking {booking['code']} is {booking['status']}, not dispatched")
    if delivered_on < str(booking["dispatched_on"]):
        raise ValidationError("delivered_on is before dispatched_on")
    movements = list_all_records(
        store, registry, "unit-movement", filters={"booking_id": booking_id}
    )
    with store.transaction():
        transition_record(store, registry, "dispatch-booking", booking_id, "delivered", actor=actor)
        delivered = update_record(
            store,
            registry,
            "dispatch-booking",
            booking_id,
            {"delivered_on": delivered_on},
            actor=actor,
        )
        transition_record(
            store,
            registry,
            "shipment",
            row_int(booking, "shipment_id"),
            "delivered",
            actor=actor,
        )
        if booking["unit_id"] is not None:
            transition_record(
                store,
                registry,
                "transport-unit",
                row_int(booking, "unit_id"),
                "available",
                actor=actor,
            )
        for movement in movements:
            if movement["status"] == "in_transit":
                transition_record(
                    store,
                    registry,
                    "unit-movement",
                    row_int(movement, "id"),
                    "arrived",
                    actor=actor,
                )
                update_record(
                    store,
                    registry,
                    "unit-movement",
                    row_int(movement, "id"),
                    {"arrived_on": delivered_on},
                    actor=actor,
                )
    return delivered


def cancel_booking(
    store: Store, registry: SpecRegistry, booking_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Cancel a booking before dispatch, releasing bales and unit."""
    booking = get_record(store, registry, "dispatch-booking", booking_id)
    if booking["status"] not in ("draft", "booked", "loading"):
        raise ConflictError(f"booking {booking['code']} is {booking['status']}, cannot cancel")
    allocations = active_allocations(store, registry, booking_id)
    with store.transaction():
        cancelled = transition_record(
            store, registry, "dispatch-booking", booking_id, "cancelled", actor=actor
        )
        for allocation in allocations:
            transition_record(
                store, registry, "booking-bale", row_int(allocation, "id"), "removed", actor=actor
            )
            transition_record(
                store, registry, "bale", row_int(allocation, "bale_id"), "stored", actor=actor
            )
        if booking["unit_id"] is not None and booking["status"] == "loading":
            transition_record(
                store,
                registry,
                "transport-unit",
                row_int(booking, "unit_id"),
                "available",
                actor=actor,
            )
        cancelled = update_record(
            store,
            registry,
            "dispatch-booking",
            booking_id,
            {"booked_kg": 0, "bale_count": 0},
            actor=actor,
        )
    return cancelled
