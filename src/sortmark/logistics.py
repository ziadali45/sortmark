"""Outbound logistics logic: haulage pricing, bookings, dispatch.

Haulage is priced per tonne-kilometre in integer cents: kilograms
times kilometres times the rate, divided by 1000, rounded half-up
exactly once through :mod:`sortmark.money`. A minimum charge floors
the base before the fuel surcharge (basis points) is added, so a
quote can always be reproduced from its stored inputs.

A dispatch booking moves one shipment with one carrier, optionally
on an agreed rate and a named trailer or container. Bales are
allocated to the booking against its capacity; export bookings
cannot dispatch until every required document is verified or
waived. Dispatch, delivery and cancellation move the booking, the
shipment, its bales and the unit in one transaction, so the gate
never sees a half-dispatched load.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import bp_share_cents, div_half_up
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

DOMESTIC_DOC_TYPES = ("waste_transfer_note", "packing_list")
EXPORT_DOC_TYPES_REQUIRED = (
    "customs_declaration",
    "bill_of_lading",
    "packing_list",
    "certificate_of_origin",
    "waste_transfer_note",
    "commercial_invoice",
)
OPTIONAL_DOC_TYPES = ("insurance_certificate", "phytosanitary_certificate")


@dataclass(frozen=True)
class HaulageQuote:
    """Itemised haulage charge for one booking, in integer cents."""

    base_cents: int
    surcharge_cents: int
    total_cents: int
    min_charge_applied: bool


def haulage_base_cents(kg: int, distance_km: int, rate_cents_per_tonne_km: int) -> int:
    """Weight-distance charge: kg x km x rate / 1000, half-up."""
    _require_non_negative("kg", kg)
    _require_non_negative("distance_km", distance_km)
    _require_non_negative("rate_cents_per_tonne_km", rate_cents_per_tonne_km)
    return div_half_up(kg * distance_km * rate_cents_per_tonne_km, 1000)


def quote_haulage(
    kg: int,
    distance_km: int,
    *,
    rate_cents_per_tonne_km: int,
    min_charge_cents: int = 0,
    fuel_surcharge_bp: int = 0,
) -> HaulageQuote:
    """Full quote: minimum-charge floor, then fuel surcharge on top."""
    _require_non_negative("min_charge_cents", min_charge_cents)
    if isinstance(fuel_surcharge_bp, bool) or not isinstance(fuel_surcharge_bp, int):
        raise ValidationError("fuel_surcharge_bp must be an integer")
    if not 0 <= fuel_surcharge_bp <= 10_000:
        raise ValidationError("fuel_surcharge_bp must be between 0 and 10000")
    weight_distance = haulage_base_cents(kg, distance_km, rate_cents_per_tonne_km)
    base = max(weight_distance, min_charge_cents)
    surcharge = bp_share_cents(base, fuel_surcharge_bp)
    return HaulageQuote(
        base_cents=base,
        surcharge_cents=surcharge,
        total_cents=base + surcharge,
        min_charge_applied=base > weight_distance,
    )


def cost_per_tonne_cents(total_cents: int, kg: int) -> int:
    """Exact cents per tonne for a charge over ``kg``, half-up."""
    _require_non_negative("total_cents", total_cents)
    if isinstance(kg, bool) or not isinstance(kg, int) or kg <= 0:
        raise ValidationError("kg must be a positive integer")
    return div_half_up(total_cents * 1000, kg)


def utilisation_bp(booked_kg: int, capacity_kg: int) -> int:
    """Booked share of capacity in basis points, floored.

    Flooring is deliberate: a reported fill rate never overstates
    how full the unit is. Zero capacity reports zero.
    """
    _require_non_negative("booked_kg", booked_kg)
    _require_non_negative("capacity_kg", capacity_kg)
    if capacity_kg == 0:
        return 0
    return booked_kg * 10_000 // capacity_kg


def carrier_blockers(carrier: dict[str, object], on_date: str) -> tuple[str, ...]:
    """Reasons a carrier may not take a load on ``on_date``.

    A suspended or retired carrier takes nothing. Licence and
    insurance must both be declared and unexpired on the planned
    date; an empty date is undeclared, not perpetual cover.
    """
    require_date("on_date", on_date)
    blockers: list[str] = []
    if carrier["status"] != "active":
        blockers.append(f"carrier {carrier['code']} is {carrier['status']}")
    licence = str(carrier["licence_expires_on"])
    if not licence:
        blockers.append(f"carrier {carrier['code']} has no licence expiry declared")
    elif licence < on_date:
        blockers.append(f"carrier {carrier['code']} licence expired {licence}")
    insurance = str(carrier["insurance_expires_on"])
    if not insurance:
        blockers.append(f"carrier {carrier['code']} has no insurance expiry declared")
    elif insurance < on_date:
        blockers.append(f"carrier {carrier['code']} insurance expired {insurance}")
    return tuple(blockers)


def rate_blockers(rate: dict[str, object], *, carrier_id: int, on_date: str) -> tuple[str, ...]:
    """Reasons a haulage rate cannot price a booking on ``on_date``."""
    require_date("on_date", on_date)
    blockers: list[str] = []
    if int(str(rate["carrier_id"])) != carrier_id:
        blockers.append(f"rate {rate['code']} belongs to another carrier")
    if rate["status"] != "active":
        blockers.append(f"rate {rate['code']} is {rate['status']}, not active")
    if str(rate["valid_from"]) > on_date:
        blockers.append(f"rate {rate['code']} is not valid until {rate['valid_from']}")
    if str(rate["valid_to"]) < on_date:
        blockers.append(f"rate {rate['code']} expired {rate['valid_to']}")
    return tuple(blockers)


def required_doc_types(export_flag: str) -> tuple[str, ...]:
    """Document types a shipment must clear before dispatch."""
    if export_flag == "export":
        return EXPORT_DOC_TYPES_REQUIRED
    if export_flag == "domestic":
        return DOMESTIC_DOC_TYPES
    raise ValidationError(f"export_flag must be domestic or export, not {export_flag}")


@dataclass(frozen=True)
class ChecklistStatus:
    """Completeness of one shipment's document checklist."""

    required: int
    cleared: int
    outstanding: tuple[str, ...]
    complete: bool


def checklist_status(
    documents: list[dict[str, object]], *, export_flag: str, on_date: str
) -> ChecklistStatus:
    """Judge a checklist against the required types for its flag.

    A required type clears only when a document of that type is
    verified (and unexpired on ``on_date``) or explicitly waived.
    Pending, prepared, rejected and expired documents, and types
    with no document at all, stay outstanding by name so the gate
    can say exactly what is missing.
    """
    require_date("on_date", on_date)
    required = required_doc_types(export_flag)
    cleared_types: set[str] = set()
    for document in documents:
        if document["requirement"] != "required":
            continue
        doc_type = str(document["doc_type"])
        if document["status"] == "waived":
            cleared_types.add(doc_type)
        elif document["status"] == "verified":
            expires = str(document["expires_on"])
            if not expires or expires >= on_date:
                cleared_types.add(doc_type)
    outstanding = tuple(doc_type for doc_type in required if doc_type not in cleared_types)
    return ChecklistStatus(
        required=len(required),
        cleared=len(required) - len(outstanding),
        outstanding=outstanding,
        complete=not outstanding,
    )


def document_blockers(
    documents: list[dict[str, object]], *, export_flag: str, on_date: str
) -> tuple[str, ...]:
    """Human-readable dispatch blockers from an incomplete checklist."""
    status = checklist_status(documents, export_flag=export_flag, on_date=on_date)
    return tuple(f"export document {doc_type} is not verified" for doc_type in status.outstanding)


def _booking_capacity(
    values: dict[str, object],
    carrier: dict[str, object],
    unit: dict[str, object] | None,
    shipment_kg: int,
) -> int:
    """Declared capacity, else unit, else carrier payload, else load."""
    declared = int(str(values.get("capacity_kg") or 0))
    if declared > 0:
        return declared
    if unit is not None and int(str(unit["capacity_kg"])) > 0:
        return int(str(unit["capacity_kg"]))
    if int(str(carrier["max_payload_kg"])) > 0:
        return int(str(carrier["max_payload_kg"]))
    return shipment_kg


def book_dispatch(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Book a confirmed shipment with a compliant carrier, quoted.

    The carrier must be active with licence and insurance covering
    the planned date. An agreed rate must belong to the carrier, be
    active and cover the date; it then fixes distance and quote. A
    named unit must be available, belong to the carrier when owned,
    and the resolved capacity must hold the whole shipment weight,
    so an under-sized trailer is refused at booking, not loading.
    The booking is created and moved to ``booked`` atomically.
    """
    shipment = get_record(store, registry, "shipment", int(str(values["shipment_id"])))
    if shipment["status"] != "confirmed":
        raise ConflictError(f"shipment {shipment['code']} is {shipment['status']}, not confirmed")
    if int(str(shipment["facility_id"])) != int(str(values["facility_id"])):
        raise ConflictError(f"shipment {shipment['code']} is not at the booking facility")
    carrier = get_record(store, registry, "carrier", int(str(values["carrier_id"])))
    planned_on = require_date("planned_on", values["planned_on"])
    blockers = carrier_blockers(carrier, planned_on)
    if blockers:
        raise ConflictError("; ".join(blockers))
    export_flag = str(values.get("export_flag") or "domestic")
    if export_flag == "export" and not str(values.get("destination_country") or ""):
        raise ValidationError("export bookings need a destination_country")
    unit = None
    if values.get("unit_id") is not None:
        unit = get_record(store, registry, "transport-unit", int(str(values["unit_id"])))
        if unit["status"] != "available":
            raise ConflictError(f"transport unit {unit['code']} is {unit['status']}")
        owner = unit["carrier_id"]
        if owner is not None and int(str(owner)) != int(str(carrier["id"])):
            raise ConflictError(f"transport unit {unit['code']} belongs to another carrier")
    shipment_kg = int(str(shipment["total_kg"]))
    capacity = _booking_capacity(values, carrier, unit, shipment_kg)
    if capacity < shipment_kg:
        raise ConflictError(
            f"capacity {capacity} kg cannot hold shipment {shipment['code']} at {shipment_kg} kg"
        )
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared["planned_on"] = planned_on
    prepared["capacity_kg"] = capacity
    if values.get("rate_id") is not None:
        rate = get_record(store, registry, "haulage-rate", int(str(values["rate_id"])))
        rate_issues = rate_blockers(rate, carrier_id=int(str(carrier["id"])), on_date=planned_on)
        if rate_issues:
            raise ConflictError("; ".join(rate_issues))
        quote = quote_haulage(
            shipment_kg,
            int(str(rate["distance_km"])),
            rate_cents_per_tonne_km=int(str(rate["rate_cents_per_tonne_km"])),
            min_charge_cents=int(str(rate["min_charge_cents"])),
            fuel_surcharge_bp=int(str(rate["fuel_surcharge_bp"])),
        )
        prepared["distance_km"] = int(str(rate["distance_km"]))
        prepared["quoted_cents"] = quote.base_cents
        prepared["surcharge_cents"] = quote.surcharge_cents
        prepared["total_cents"] = quote.total_cents
    with store.transaction():
        booking = create_record(store, registry, "dispatch-booking", prepared, actor=actor)
        return transition_record(
            store, registry, "dispatch-booking", int(str(booking["id"])), "booked", actor=actor
        )


def active_allocations(
    store: Store, registry: SpecRegistry, booking_id: int
) -> list[dict[str, object]]:
    """Bale allocations still counting against a booking's capacity."""
    rows = list_records(
        store, registry, "booking-bale", filters={"booking_id": booking_id}, limit=10000
    )
    return [row for row in rows if row["status"] in ("allocated", "loaded")]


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


def shipment_documents(
    store: Store, registry: SpecRegistry, shipment_id: int
) -> list[dict[str, object]]:
    """Every checklist document recorded against a shipment."""
    return list_records(
        store, registry, "export-document", filters={"shipment_id": shipment_id}, limit=10000
    )


def create_export_checklist(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    code_prefix: str,
    export_flag: str,
    booking_id: int | None = None,
    include_optional: bool = False,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Create the required checklist for a shipment in one transaction.

    Types already on the checklist are skipped, so re-running after
    adding a booking tops the list up instead of duplicating it.
    Optional types are added only when asked for, marked optional
    so they never block dispatch.
    """
    get_record(store, registry, "shipment", shipment_id)
    required = required_doc_types(export_flag)
    existing = {str(row["doc_type"]) for row in shipment_documents(store, registry, shipment_id)}
    created: list[dict[str, object]] = []
    with store.transaction():
        for doc_type in required:
            if doc_type in existing:
                continue
            created.append(
                create_record(
                    store,
                    registry,
                    "export-document",
                    {
                        "code": f"{code_prefix}-{doc_type.upper()}",
                        "shipment_id": shipment_id,
                        "booking_id": booking_id,
                        "doc_type": doc_type,
                        "requirement": "required",
                    },
                    actor=actor,
                )
            )
        if include_optional:
            for doc_type in OPTIONAL_DOC_TYPES:
                if doc_type in existing:
                    continue
                created.append(
                    create_record(
                        store,
                        registry,
                        "export-document",
                        {
                            "code": f"{code_prefix}-{doc_type.upper()}",
                            "shipment_id": shipment_id,
                            "booking_id": booking_id,
                            "doc_type": doc_type,
                            "requirement": "optional",
                        },
                        actor=actor,
                    )
                )
    return created


def prepare_document(
    store: Store,
    registry: SpecRegistry,
    document_id: int,
    *,
    reference: str,
    issued_on: str,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a pending or rejected document prepared with its dates."""
    require_date("issued_on", issued_on)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < issued_on:
            raise ValidationError("expires_on is before issued_on")
    if not reference.strip():
        raise ValidationError("reference must be a non-empty string")
    with store.transaction():
        transition_record(store, registry, "export-document", document_id, "prepared", actor=actor)
        return update_record(
            store,
            registry,
            "export-document",
            document_id,
            {"reference": reference, "issued_on": issued_on, "expires_on": expires_on},
            actor=actor,
        )


def verify_document(
    store: Store,
    registry: SpecRegistry,
    document_id: int,
    *,
    verified_by: str,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Verify a prepared document; expired paper cannot verify."""
    require_date("on_date", on_date)
    document = get_record(store, registry, "export-document", document_id)
    expires = str(document["expires_on"])
    if expires and expires < on_date:
        raise ConflictError(f"document {document['code']} expired {expires}")
    if not verified_by.strip():
        raise ValidationError("verified_by must be a non-empty string")
    with store.transaction():
        transition_record(store, registry, "export-document", document_id, "verified", actor=actor)
        return update_record(
            store,
            registry,
            "export-document",
            document_id,
            {"verified_by": verified_by},
            actor=actor,
        )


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
                int(str(booking["unit_id"])),
                "loading",
                actor=actor,
            )
        for allocation in allocations:
            if allocation["status"] == "allocated":
                transition_record(
                    store,
                    registry,
                    "booking-bale",
                    int(str(allocation["id"])),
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
    for the booking's domestic/export flag must be complete. The
    booking, shipment, bales, allocations and unit all move in one
    transaction, with a unit movement recorded when a unit travels.
    """
    require_date("dispatched_on", dispatched_on)
    booking = get_record(store, registry, "dispatch-booking", booking_id)
    if booking["status"] != "loading":
        raise ConflictError(f"booking {booking['code']} is {booking['status']}, not loading")
    if dispatched_on < str(booking["planned_on"]):
        raise ValidationError("dispatched_on is before planned_on")
    carrier = get_record(store, registry, "carrier", int(str(booking["carrier_id"])))
    blockers = carrier_blockers(carrier, dispatched_on)
    if blockers:
        raise ConflictError("; ".join(blockers))
    shipment = get_record(store, registry, "shipment", int(str(booking["shipment_id"])))
    if int(str(booking["booked_kg"])) != int(str(shipment["total_kg"])):
        raise ConflictError(
            f"booking {booking['code']} holds {booking['booked_kg']} kg of "
            f"shipment {shipment['code']} at {shipment['total_kg']} kg"
        )
    documents = shipment_documents(store, registry, int(str(shipment["id"])))
    doc_blockers = document_blockers(
        documents, export_flag=str(booking["export_flag"]), on_date=dispatched_on
    )
    if doc_blockers:
        raise ConflictError("; ".join(doc_blockers))
    allocations = active_allocations(store, registry, booking_id)
    if any(row["status"] != "loaded" for row in allocations):
        raise ConflictError(f"booking {booking['code']} has bales not yet loaded")
    facility = get_record(store, registry, "facility", int(str(booking["facility_id"])))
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
            store, registry, "shipment", int(str(shipment["id"])), "dispatched", actor=actor
        )
        update_record(
            store,
            registry,
            "shipment",
            int(str(shipment["id"])),
            {"shipped_on": dispatched_on},
            actor=actor,
        )
        for allocation in allocations:
            transition_record(
                store, registry, "booking-bale", int(str(allocation["id"])), "shipped", actor=actor
            )
            transition_record(
                store, registry, "bale", int(str(allocation["bale_id"])), "shipped", actor=actor
            )
        if booking["unit_id"] is not None:
            unit_id = int(str(booking["unit_id"]))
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
                        "distance_km": int(str(booking["distance_km"])),
                    },
                    actor=actor,
                )
                transition_record(
                    store,
                    registry,
                    "unit-movement",
                    int(str(movement["id"])),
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
    movements = list_records(
        store, registry, "unit-movement", filters={"booking_id": booking_id}, limit=10000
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
            int(str(booking["shipment_id"])),
            "delivered",
            actor=actor,
        )
        if booking["unit_id"] is not None:
            transition_record(
                store,
                registry,
                "transport-unit",
                int(str(booking["unit_id"])),
                "available",
                actor=actor,
            )
        for movement in movements:
            if movement["status"] == "in_transit":
                transition_record(
                    store,
                    registry,
                    "unit-movement",
                    int(str(movement["id"])),
                    "arrived",
                    actor=actor,
                )
                update_record(
                    store,
                    registry,
                    "unit-movement",
                    int(str(movement["id"])),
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
                store, registry, "booking-bale", int(str(allocation["id"])), "removed", actor=actor
            )
            transition_record(
                store, registry, "bale", int(str(allocation["bale_id"])), "stored", actor=actor
            )
        if booking["unit_id"] is not None and booking["status"] == "loading":
            transition_record(
                store,
                registry,
                "transport-unit",
                int(str(booking["unit_id"])),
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


def record_unit_movement(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a standalone unit repositioning move, in transit.

    Empty running (returning a trailer, staging a container) is a
    movement without a booking. The unit must be available; it
    moves to in_transit with the movement in one transaction.
    """
    unit = get_record(store, registry, "transport-unit", int(str(values["unit_id"])))
    if unit["status"] != "available":
        raise ConflictError(f"transport unit {unit['code']} is {unit['status']}")
    if str(values["from_location"]) == str(values["to_location"]):
        raise ValidationError("from_location and to_location must differ")
    with store.transaction():
        movement = create_record(store, registry, "unit-movement", values, actor=actor)
        transition_record(
            store, registry, "transport-unit", int(str(unit["id"])), "loading", actor=actor
        )
        transition_record(
            store, registry, "transport-unit", int(str(unit["id"])), "in_transit", actor=actor
        )
        return transition_record(
            store, registry, "unit-movement", int(str(movement["id"])), "in_transit", actor=actor
        )


def arrive_unit_movement(
    store: Store,
    registry: SpecRegistry,
    movement_id: int,
    *,
    arrived_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Arrive an in-transit movement and free its unit."""
    require_date("arrived_on", arrived_on)
    movement = get_record(store, registry, "unit-movement", movement_id)
    if movement["status"] != "in_transit":
        raise ConflictError(f"movement {movement['code']} is {movement['status']}")
    if arrived_on < str(movement["moved_on"]):
        raise ValidationError("arrived_on is before moved_on")
    with store.transaction():
        transition_record(store, registry, "unit-movement", movement_id, "arrived", actor=actor)
        arrived = update_record(
            store, registry, "unit-movement", movement_id, {"arrived_on": arrived_on}, actor=actor
        )
        unit = get_record(store, registry, "transport-unit", int(str(movement["unit_id"])))
        if unit["status"] == "in_transit":
            transition_record(
                store, registry, "transport-unit", int(str(unit["id"])), "available", actor=actor
            )
    return arrived
