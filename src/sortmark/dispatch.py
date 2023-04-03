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

from sortmark.errors import ConflictError
from sortmark.records import create_record, get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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
    shipment = get_record(store, registry, "shipment", int(str(booking["shipment_id"])))
    if int(str(bale["facility_id"])) != int(str(shipment["facility_id"])):
        raise ConflictError(f"bale {bale['code']} is not at the shipment facility")
    if int(str(bale["material_id"])) != int(str(shipment["material_id"])):
        raise ConflictError(f"bale {bale['code']} is not the shipment material")
    existing = list_records(
        store, registry, "booking-bale", filters={"bale_id": bale_id}, limit=10000
    )
    if any(row["status"] in ("allocated", "loaded") for row in existing):
        raise ConflictError(f"bale {bale['code']} is already allocated to a booking")
    weight = int(str(bale["weight_kg"]))
    booked_kg = int(str(booking["booked_kg"])) + weight
    if booked_kg > int(str(booking["capacity_kg"])):
        raise ConflictError(
            f"booking {booking['code']} capacity {booking['capacity_kg']} kg "
            f"would be exceeded at {booked_kg} kg"
        )
    if int(str(shipment["total_kg"])) > 0 and booked_kg > int(str(shipment["total_kg"])):
        raise ConflictError(
            f"shipment {shipment['code']} total {shipment['total_kg']} kg "
            f"would be exceeded at {booked_kg} kg"
        )
    bale_count = int(str(booking["bale_count"])) + 1
    if int(str(shipment["bale_count"])) > 0 and bale_count > int(str(shipment["bale_count"])):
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
    booking = get_record(store, registry, "dispatch-booking", int(str(allocation["booking_id"])))
    if booking["status"] not in ("booked", "loading"):
        raise ConflictError(f"booking {booking['code']} is {booking['status']}")
    with store.transaction():
        removed = transition_record(
            store, registry, "booking-bale", allocation_id, "removed", actor=actor
        )
        transition_record(
            store, registry, "bale", int(str(allocation["bale_id"])), "stored", actor=actor
        )
        update_record(
            store,
            registry,
            "dispatch-booking",
            int(str(booking["id"])),
            {
                "booked_kg": int(str(booking["booked_kg"])) - int(str(allocation["weight_kg"])),
                "bale_count": int(str(booking["bale_count"])) - 1,
            },
            actor=actor,
        )
    return removed
