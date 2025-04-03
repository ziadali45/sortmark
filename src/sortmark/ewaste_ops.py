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
from sortmark.money import require_non_negative, require_positive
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
