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

from sortmark.errors import ValidationError
from sortmark.money import bp_share_cents, div_half_up
from sortmark.money import require_non_negative as _require_non_negative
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
