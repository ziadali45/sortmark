"""Dispatch execution: loading, gate checks, delivery, cancellation.

A booking created in :mod:`sortmark.logistics` is executed here.
Bales are allocated against its capacity, loading marks them
loaded, and dispatch moves the booking, the shipment, its bales
and the unit in one transaction once the carrier is still
compliant and the document checklist in
:mod:`sortmark.export_docs` is complete, so the gate never sees a
half-dispatched load. Delivery, cancellation and standalone unit
movements close the loop.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.export_docs import document_blockers, shipment_documents
from sortmark.logistics import carrier_blockers
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.unit_movements import arrive_unit_movement, record_unit_movement
from sortmark.validation import require_date

__all__ = ["arrive_unit_movement", "record_unit_movement"]


def active_allocations(
    store: Store, registry: SpecRegistry, booking_id: int
) -> list[dict[str, object]]:
    """Bale allocations still counting against a booking's capacity."""
    return store.query(
        "SELECT * FROM booking_bales WHERE booking_id = ? "
        "AND status IN ('allocated', 'loaded') ORDER BY id",
        (booking_id,),
    )


def allocate_bale(
    store: Store,
    registry: SpecRegistry,
    booking_id: int,
    bale_id: int,
    *,
    code: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Allocate a bale; checks and writes share one transaction."""
    with store.transaction():
        return _allocate_bale(store, registry, booking_id, bale_id, code=code, actor=actor)


def _allocate_bale(
    store: Store,
    registry: SpecRegistry,
    booking_id: int,
    bale_id: int,
    *,
    code: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Allocate a stored bale to a booking, reserving it atomically.

    The bale must match the shipment's facility and material, must
    not already be allocated anywhere, and the booking's booked
    weight and bale count must stay inside both its capacity and
    the shipment's declared totals. Booking totals are updated in
    the same transaction as the reservation.
    """
    booking = get_record(store, registry, "dispatch-booking", booking_id)
    if booking["status"] not in ("booked", "loading"):
        raise ConflictError(f"booking {booking['code']} is {booking['status']}, not bookable")
    bale = get_record(store, registry, "bale", bale_id)
    if bale["status"] != "stored":
        raise ConflictError(f"bale {bale['code']} is {bale['status']}, not stored")
    shipment = get_record(store, registry, "shipment", row_int(booking, "shipment_id"))
    if row_int(bale, "facility_id") != row_int(shipment, "facility_id"):
        raise ConflictError(f"bale {bale['code']} is not at the shipment facility")
    if row_int(bale, "material_id") != row_int(shipment, "material_id"):
        raise ConflictError(f"bale {bale['code']} is not the shipment material")
    existing = list_all_records(store, registry, "booking-bale", filters={"bale_id": bale_id})
    if any(row["status"] in ("allocated", "loaded") for row in existing):
        raise ConflictError(f"bale {bale['code']} is already allocated to a booking")
    weight = row_int(bale, "weight_kg")
    booked_kg = row_int(booking, "booked_kg") + weight
    if booked_kg > row_int(booking, "capacity_kg"):
        raise ConflictError(
            f"booking {booking['code']} capacity {booking['capacity_kg']} kg "
            f"would be exceeded at {booked_kg} kg"
        )
    if row_int(shipment, "total_kg") > 0 and booked_kg > row_int(shipment, "total_kg"):
        raise ConflictError(
            f"shipment {shipment['code']} total {shipment['total_kg']} kg "
            f"would be exceeded at {booked_kg} kg"
        )
    bale_count = row_int(booking, "bale_count") + 1
    if row_int(shipment, "bale_count") > 0 and bale_count > row_int(shipment, "bale_count"):
        raise ConflictError(f"shipment {shipment['code']} declares {shipment['bale_count']} bales")
    with store.transaction():
        allocation = create_record(
            store,
            registry,
            "booking-bale",
            {"code": code, "booking_id": booking_id, "bale_id": bale_id, "weight_kg": weight},
            actor=actor,
        )
        transition_record(store, registry, "bale", bale_id, "reserved", actor=actor)
        update_record(
            store,
            registry,
            "dispatch-booking",
            booking_id,
            {"booked_kg": booked_kg, "bale_count": bale_count},
            actor=actor,
        )
    return allocation


def remove_bale(
    store: Store,
    registry: SpecRegistry,
    allocation_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Remove an allocated bale, releasing it back to stored."""
    allocation = get_record(store, registry, "booking-bale", allocation_id)
    if allocation["status"] not in ("allocated", "loaded"):
        raise ConflictError(f"allocation {allocation['code']} is {allocation['status']}")
    booking = get_record(store, registry, "dispatch-booking", row_int(allocation, "booking_id"))
    if booking["status"] not in ("booked", "loading"):
        raise ConflictError(f"booking {booking['code']} is {booking['status']}")
    with store.transaction():
        removed = transition_record(
            store, registry, "booking-bale", allocation_id, "removed", actor=actor
        )
        transition_record(
            store, registry, "bale", row_int(allocation, "bale_id"), "stored", actor=actor
        )
        update_record(
            store,
            registry,
            "dispatch-booking",
            row_int(booking, "id"),
            {
                "booked_kg": row_int(booking, "booked_kg") - row_int(allocation, "weight_kg"),
                "bale_count": row_int(booking, "bale_count") - 1,
            },
            actor=actor,
        )
    return removed


def start_loading(
    store: Store, registry: SpecRegistry, booking_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Move a booked load to loading: unit and bales follow atomically."""
    booking = get_record(store, registry, "dispatch-booking", booking_id)
    allocations = active_allocations(store, registry, booking_id)
    if not allocations:
        raise ConflictError(f"booking {booking['code']} has no bales allocated")
    with store.transaction():
        loading = transition_record(
            store, registry, "dispatch-booking", booking_id, "loading", actor=actor
        )
        if booking["unit_id"] is not None:
            transition_record(
                store,
                registry,
                "transport-unit",
                row_int(booking, "unit_id"),
                "loading",
                actor=actor,
            )
        for allocation in allocations:
            if allocation["status"] == "allocated":
                transition_record(
                    store,
                    registry,
                    "booking-bale",
                    row_int(allocation, "id"),
                    "loaded",
                    actor=actor,
                )
    return loading


def dispatch_booking(
    store: Store,
    registry: SpecRegistry,
    booking_id: int,
    *,
    dispatched_on: str,
    movement_code: str | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a loading booking through every gate, atomically.

    The carrier must still be compliant on the dispatch date, the
    full shipment weight must be loaded, and the document checklist
    for the booking's domestic/export flag must be complete. Every
    gate check runs inside the write transaction, so the booking,
    carrier, documents and allocations cannot change between check
    and write; booking, shipment, bales, allocations and unit all
    move together, with a unit movement recorded when a unit
    travels.
    """
    with store.transaction():
        return _dispatch_booking_checked(
            store,
            registry,
            booking_id,
            dispatched_on=dispatched_on,
            movement_code=movement_code,
            actor=actor,
        )


def _dispatch_booking_checked(
    store: Store,
    registry: SpecRegistry,
    booking_id: int,
    *,
    dispatched_on: str,
    movement_code: str | None,
    actor: str,
) -> dict[str, object]:
    require_date("dispatched_on", dispatched_on)
    booking = get_record(store, registry, "dispatch-booking", booking_id)
    if booking["status"] != "loading":
        raise ConflictError(f"booking {booking['code']} is {booking['status']}, not loading")
    if dispatched_on < str(booking["planned_on"]):
        raise ValidationError("dispatched_on is before planned_on")
    carrier = get_record(store, registry, "carrier", row_int(booking, "carrier_id"))
    blockers = carrier_blockers(carrier, dispatched_on)
    if blockers:
        raise ConflictError("; ".join(blockers))
    shipment = get_record(store, registry, "shipment", row_int(booking, "shipment_id"))
    if row_int(booking, "booked_kg") != row_int(shipment, "total_kg"):
        raise ConflictError(
            f"booking {booking['code']} holds {booking['booked_kg']} kg of "
            f"shipment {shipment['code']} at {shipment['total_kg']} kg"
        )
    documents = shipment_documents(store, registry, row_int(shipment, "id"))
    doc_blockers = document_blockers(
        documents, export_flag=str(booking["export_flag"]), on_date=dispatched_on
    )
    if doc_blockers:
        raise ConflictError("; ".join(doc_blockers))
    allocations = active_allocations(store, registry, booking_id)
    if any(row["status"] != "loaded" for row in allocations):
        raise ConflictError(f"booking {booking['code']} has bales not yet loaded")
    facility = get_record(store, registry, "facility", row_int(booking, "facility_id"))
    with store.transaction():
        transition_record(
            store, registry, "dispatch-booking", booking_id, "dispatched", actor=actor
        )
        dispatched = update_record(
            store,
            registry,
            "dispatch-booking",
            booking_id,
            {"dispatched_on": dispatched_on},
            actor=actor,
        )
        transition_record(
            store, registry, "shipment", row_int(shipment, "id"), "dispatched", actor=actor
        )
        update_record(
            store,
            registry,
            "shipment",
            row_int(shipment, "id"),
            {"shipped_on": dispatched_on},
            actor=actor,
        )
        for allocation in allocations:
            transition_record(
                store, registry, "booking-bale", row_int(allocation, "id"), "shipped", actor=actor
            )
            transition_record(
                store, registry, "bale", row_int(allocation, "bale_id"), "shipped", actor=actor
            )
        if booking["unit_id"] is not None:
            unit_id = row_int(booking, "unit_id")
            transition_record(store, registry, "transport-unit", unit_id, "in_transit", actor=actor)
            if movement_code is not None:
                movement = create_record(
                    store,
                    registry,
                    "unit-movement",
                    {
                        "code": movement_code,
                        "unit_id": unit_id,
                        "booking_id": booking_id,
                        "from_location": str(facility["code"]),
                        "to_location": str(booking["destination"]),
                        "moved_on": dispatched_on,
                        "distance_km": row_int(booking, "distance_km"),
                    },
                    actor=actor,
                )
                transition_record(
                    store,
                    registry,
                    "unit-movement",
                    row_int(movement, "id"),
                    "in_transit",
                    actor=actor,
                )
    return dispatched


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
