"""E-waste operations: gate, dismantle, lots, shipments, certs.

Checks and writes share one transaction so an intake cannot be
dismantled before it is accepted, a batch cannot recover more
than went in, a critical battery lot is quarantined in the same
write that classifies it, and a destruction certificate cannot
cover more data-bearing units than the intake held. Exact
figures come from :mod:`sortmark.ewaste`.
"""

from __future__ import annotations

from sortmark.domain_ewaste import BOARD_GRADES, CABLE_TYPES
from sortmark.errors import ConflictError, ValidationError
from sortmark.ewaste import (
    DESTRUCTION_FEE_CENTS_PER_UNIT,
    battery_disposal_fee_cents,
    battery_hazard_class,
    battery_risk_score,
    board_price_cents_per_kg,
    board_value_at_price_cents,
    cable_price_cents_per_kg,
    cable_value_cents,
    damaged_share_bp,
    data_bearing_share_bp,
    destruction_fee_at_rate_cents,
    destruction_fee_cents,
    dismantle_loss_grams,
    expected_recovered_grams,
    grams_per_unit,
    hazardous_disposal_cents,
    hazardous_rate_cents_per_kg,
    intake_value_cents,
    intake_verdict,
    recovery_yield_bp,
    shipment_net_cents,
    shipment_value_per_kg_cents,
    yield_verdict,
)
from sortmark.money import div_half_up, require_non_negative, require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_choice, require_date


def accept_device_intake(
    store: Store, registry: SpecRegistry, intake_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Gate a received intake and value its expected recovery.

    The verdict comes from the intake's own hazardous and
    contamination shares; the stored expectation and total use
    the category recovery share and value, priced in the same
    transaction that moves the status.
    """
    with store.transaction():
        intake = get_record(store, registry, "device-intake", intake_id)
        if str(intake["status"]) not in ("received", "quarantined"):
            raise ConflictError(f"device intake {intake['code']} is {intake['status']}")
        units = row_int(intake, "units")
        data_bearing = row_int(intake, "data_bearing_units")
        if data_bearing > units:
            raise ValidationError("data_bearing_units exceeds units")
        if row_int(intake, "battery_units") > units:
            raise ValidationError("battery_units exceeds units")
        hazardous = row_int(intake, "hazardous_bp")
        contamination = row_int(intake, "contamination_bp")
        verdict = intake_verdict(hazardous, contamination)
        category = str(intake["category"])
        gross = row_int(intake, "gross_grams")
        expected = expected_recovered_grams(gross, category)
        total = intake_value_cents(gross, category)
        update_record(
            store,
            registry,
            "device-intake",
            intake_id,
            {"expected_recovered_grams": expected, "total_cents": total},
            actor=actor,
        )
        target = {"accept": "accepted", "quarantine": "quarantined", "reject": "rejected"}[
            verdict
        ]
        if target == str(intake["status"]):
            updated = get_record(store, registry, "device-intake", intake_id)
        else:
            updated = transition_record(
                store, registry, "device-intake", intake_id, target, actor=actor
            )
    return {
        "intake": updated,
        "verdict": verdict,
        "expected_recovered_grams": expected,
        "total_cents": total,
        "grams_per_unit": grams_per_unit(gross, units) if units else 0,
        "data_bearing_share_bp": data_bearing_share_bp(data_bearing, units),
    }


def complete_dismantle_batch(
    store: Store,
    registry: SpecRegistry,
    batch_id: int,
    *,
    recovered_grams: int,
    residue_grams: int = 0,
    hazardous_grams: int = 0,
    units_processed: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a dismantle batch with its recovered yield.

    Recovered, residue and hazardous grams together may not
    exceed the batch input; the unaccounted rest is reported
    as loss. When the batch belongs to an accepted intake at
    the same facility, the intake is marked dismantled in the
    same transaction.
    """
    require_non_negative("recovered_grams", recovered_grams)
    require_non_negative("residue_grams", residue_grams)
    require_non_negative("hazardous_grams", hazardous_grams)
    require_non_negative("units_processed", units_processed)
    with store.transaction():
        batch = get_record(store, registry, "dismantle-batch", batch_id)
        if str(batch["status"]) not in ("planned", "in_progress"):
            raise ConflictError(f"dismantle batch {batch['code']} is {batch['status']}")
        input_grams = row_int(batch, "input_grams")
        require_positive("input_grams", input_grams)
        loss = dismantle_loss_grams(
            input_grams, recovered_grams, residue_grams, hazardous_grams
        )
        category = "mixed"
        intake_id = batch["device_intake_id"]
        if intake_id is not None:
            intake = get_record(store, registry, "device-intake", int(str(intake_id)))
            require_at_facility(intake, row_int(batch, "facility_id"), "device intake")
            if str(intake["status"]) not in ("accepted", "dismantled"):
                raise ConflictError(f"device intake {intake['code']} is {intake['status']}")
            if input_grams > row_int(intake, "gross_grams"):
                raise ValidationError("input_grams exceeds the intake gross_grams")
            if units_processed > row_int(intake, "units"):
                raise ValidationError("units_processed exceeds the intake units")
            category = str(intake["category"])
        update_record(
            store,
            registry,
            "dismantle-batch",
            batch_id,
            {
                "recovered_grams": recovered_grams,
                "residue_grams": residue_grams,
                "hazardous_grams": hazardous_grams,
                "units_processed": units_processed,
            },
            actor=actor,
        )
        updated = transition_record(
            store, registry, "dismantle-batch", batch_id, "completed", actor=actor
        )
        if intake_id is not None and str(intake["status"]) == "accepted":
            transition_record(
                store,
                registry,
                "device-intake",
                int(str(intake_id)),
                "dismantled",
                actor=actor,
            )
    yield_bp = recovery_yield_bp(recovered_grams, input_grams)
    return {
        "batch": updated,
        "yield_bp": yield_bp,
        "yield_verdict": yield_verdict(yield_bp, category),
        "category": category,
        "loss_grams": loss,
    }


def _batch_at_facility(
    store: Store, registry: SpecRegistry, batch_id: int | None, facility_id: int
) -> None:
    """Refuse a lot booked against another facility's batch."""
    if batch_id is None:
        return
    batch = get_record(store, registry, "dismantle-batch", batch_id)
    require_at_facility(batch, facility_id, "dismantle batch")


def book_circuit_board_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    grade: str,
    grams: int,
    contamination_bp: int = 0,
    price_cents_per_kg: int = 0,
    dismantle_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book a circuit-board lot priced by grade at booking.

    With no agreed price the grade band price stands; either
    way the stored total deducts contamination exactly once.
    """
    require_choice("grade", grade, BOARD_GRADES)
    require_positive("grams", grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    price = price_cents_per_kg or board_price_cents_per_kg(grade)
    total = board_value_at_price_cents(grams, price, contamination_bp)
    with store.transaction():
        _batch_at_facility(store, registry, dismantle_batch_id, facility_id)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "grade": grade,
            "grams": grams,
            "contamination_bp": contamination_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if dismantle_batch_id is not None:
            values["dismantle_batch_id"] = dismantle_batch_id
        lot = create_record(store, registry, "circuit-board-lot", values, actor=actor)
    return {"lot": lot, "price_cents_per_kg": price, "total_cents": total}


def classify_battery_lot(
    store: Store, registry: SpecRegistry, lot_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Classify a stored battery lot and price its disposal.

    The hazard band comes from chemistry, damaged share and
    state of charge; high and critical lots are quarantined in
    the same transaction that stores the class and fee.
    """
    with store.transaction():
        lot = get_record(store, registry, "battery-lot", lot_id)
        if str(lot["status"]) not in ("stored", "quarantined"):
            raise ConflictError(f"battery lot {lot['code']} is {lot['status']}")
        chemistry = str(lot["chemistry"])
        units = row_int(lot, "units")
        damaged = row_int(lot, "damaged_units")
        charge = row_int(lot, "state_of_charge_bp")
        hazard = battery_hazard_class(chemistry, damaged, units, charge)
        fee = battery_disposal_fee_cents(row_int(lot, "grams"), hazard)
        update_record(
            store,
            registry,
            "battery-lot",
            lot_id,
            {"hazard_class": hazard, "total_cents": fee},
            actor=actor,
        )
        if hazard in ("high", "critical") and str(lot["status"]) == "stored":
            updated = transition_record(
                store, registry, "battery-lot", lot_id, "quarantined", actor=actor
            )
        else:
            updated = get_record(store, registry, "battery-lot", lot_id)
    return {
        "lot": updated,
        "hazard_class": hazard,
        "risk_score": battery_risk_score(chemistry, damaged, units, charge),
        "damaged_share_bp": damaged_share_bp(damaged, units),
        "disposal_fee_cents": fee,
    }


def book_cable_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    cable_type: str,
    grams: int,
    copper_bp: int = 0,
    insulation_bp: int = 0,
    dismantle_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Book a cable lot valued on its metal content.

    The stored per-kilogram rate is the effective rate from
    the same content rule, so rate and total always agree.
    """
    require_choice("cable_type", cable_type, CABLE_TYPES)
    require_positive("grams", grams)
    total = cable_value_cents(grams, cable_type, copper_bp, insulation_bp)
    price = cable_price_cents_per_kg(cable_type, copper_bp, insulation_bp)
    with store.transaction():
        _batch_at_facility(store, registry, dismantle_batch_id, facility_id)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "label": label,
            "cable_type": cable_type,
            "grams": grams,
            "copper_bp": copper_bp,
            "insulation_bp": insulation_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if dismantle_batch_id is not None:
            values["dismantle_batch_id"] = dismantle_batch_id
        lot = create_record(store, registry, "cable-lot", values, actor=actor)
    return {"lot": lot, "price_cents_per_kg": price, "total_cents": total}


def manifest_hazardous_component(
    store: Store, registry: SpecRegistry, component_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Manifest a hazardous component at its disposal rate.

    With no agreed rate the kind's indicative rate stands;
    the stored total and the manifested status land together.
    """
    with store.transaction():
        component = get_record(store, registry, "hazardous-component", component_id)
        if str(component["status"]) not in ("stored", "quarantined"):
            raise ConflictError(
                f"hazardous component {component['code']} is {component['status']}"
            )
        kind = str(component["kind"])
        grams = row_int(component, "grams")
        require_positive("grams", grams)
        rate = row_int(component, "disposal_cents_per_kg")
        if rate == 0:
            rate = hazardous_rate_cents_per_kg(kind)
            total = hazardous_disposal_cents(grams, kind)
        else:
            total = div_half_up(grams * rate, 1000)
        update_record(
            store,
            registry,
            "hazardous-component",
            component_id,
            {"disposal_cents_per_kg": rate, "total_cents": total},
            actor=actor,
        )
        updated = transition_record(
            store, registry, "hazardous-component", component_id, "manifested", actor=actor
        )
    return {
        "component": updated,
        "disposal_cents_per_kg": rate,
        "total_cents": total,
    }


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
        intake = get_record(
            store, registry, "device-intake", row_int(cert, "device_intake_id")
        )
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
