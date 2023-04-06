"""Outbound logistics: carriers, rates, haulage quotes, bookings.

Haulage is priced per tonne-kilometre in integer cents: kilograms
times kilometres times the rate, divided by 1000, rounded half-up
exactly once through :mod:`sortmark.money`. A minimum charge floors
the base before the fuel surcharge (basis points) is added, so a
quote can always be reproduced from its stored inputs.

A dispatch booking moves one shipment with one carrier, optionally
on an agreed rate and a named trailer or container, and is created
and moved to ``booked`` atomically. Executing the booking (bale
allocation, loading, dispatch, delivery, cancellation) lives in
:mod:`sortmark.dispatch`; its document checklist lives in
:mod:`sortmark.export_docs`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import bp_share_cents, div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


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
    return ratio_bp(booked_kg, capacity_kg)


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
