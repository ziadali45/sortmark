"""E-waste dispatch: shipments and destruction certificates."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.ewaste import (
    DESTRUCTION_FEE_CENTS_PER_UNIT,
    destruction_fee_at_rate_cents,
    destruction_fee_cents,
    shipment_net_cents,
    shipment_value_per_kg_cents,
)
from sortmark.money import require_positive
from sortmark.records import get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def dispatch_ewaste_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    shipped_on: str | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a planned shipment at its net value.

    Freight and handling are deducted from gross value in the
    same transaction; a shipment that would net zero or less
    is refused and stays planned.
    """
    if shipped_on is not None:
        require_date("shipped_on", shipped_on)
    with store.transaction():
        shipment = get_record(store, registry, "ewaste-shipment", shipment_id)
        if str(shipment["status"]) != "planned":
            raise ConflictError(f"ewaste shipment {shipment['code']} is {shipment['status']}")
        grams = row_int(shipment, "grams")
        require_positive("grams", grams)
        value = row_int(shipment, "value_cents")
        require_positive("value_cents", value)
        net = shipment_net_cents(
            value, row_int(shipment, "freight_cents"), row_int(shipment, "handling_bp")
        )
        if net <= 0:
            raise ValidationError("shipment freight and handling exceed its value")
        values: dict[str, object] = {"total_cents": net}
        if shipped_on is not None:
            values["shipped_on"] = shipped_on
        update_record(store, registry, "ewaste-shipment", shipment_id, values, actor=actor)
        updated = transition_record(
            store, registry, "ewaste-shipment", shipment_id, "dispatched", actor=actor
        )
    return {
        "shipment": updated,
        "net_cents": net,
        "value_cents_per_kg": shipment_value_per_kg_cents(value, grams),
    }


def issue_destruction_cert(
    store: Store, registry: SpecRegistry, cert_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Issue a draft destruction certificate at its exact fee.

    The certificate may not cover more units than the intake's
    data-bearing count, and the intake must sit at the same
    facility; fee, rate and issued status land together.
    """
    with store.transaction():
        cert = get_record(store, registry, "data-destruction-cert", cert_id)
        if str(cert["status"]) != "draft":
            raise ConflictError(f"destruction cert {cert['code']} is {cert['status']}")
        intake = get_record(store, registry, "device-intake", row_int(cert, "device_intake_id"))
        require_at_facility(intake, row_int(cert, "facility_id"), "device intake")
        units = row_int(cert, "units")
        require_positive("units", units)
        if units > row_int(intake, "data_bearing_units"):
            raise ValidationError("units exceeds the intake data_bearing_units")
        method = str(cert["method"])
        rate = row_int(cert, "fee_cents_per_unit")
        if rate == 0:
            total = destruction_fee_cents(units, method)
            rate = DESTRUCTION_FEE_CENTS_PER_UNIT[method]
        else:
            total = destruction_fee_at_rate_cents(units, rate)
        update_record(
            store,
            registry,
            "data-destruction-cert",
            cert_id,
            {"fee_cents_per_unit": rate, "total_cents": total},
            actor=actor,
        )
        updated = transition_record(
            store, registry, "data-destruction-cert", cert_id, "issued", actor=actor
        )
    return {"cert": updated, "fee_cents_per_unit": rate, "total_cents": total}
