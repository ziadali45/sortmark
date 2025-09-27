"""Certificates, buyer claims and calibration for the quality lab.

A claim is priced at open by the deduction schedule in
:mod:`sortmark.lab`: claimed cents are the gross shortfall value,
assessed cents the gross less the scheduled deduction. Evidence is
attached while the claim is undecided, and no approval moves money
without at least one verified evidence row. Calibration checks
record whether the instruments behind lab results were reading
within tolerance of a reference value. Split from
:mod:`sortmark.lab` at the claim seam so neither module grows past
the size the rest of the codebase keeps.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.lab import _optional_id, claim_valuation
from sortmark.lab_certificates import certificate_blockers as certificate_blockers
from sortmark.lab_certificates import issue_certificate as issue_certificate
from sortmark.lab_certificates import revoke_certificate as revoke_certificate
from sortmark.lab_certificates import shipment_results as shipment_results
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, drop_none, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def open_claim(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Open a buyer claim priced by the deduction schedule.

    The claimant must be the shipment's buyer and the material the
    shipment's material. Claimed cents are the gross shortfall
    value; assessed cents are the gross less the scheduled
    deduction for the measured excess, both snapshotted at open.
    """
    shipment = get_record(store, registry, "shipment", row_int(values, "shipment_id"))
    if row_int(shipment, "party_id") != row_int(values, "party_id"):
        raise ConflictError(f"shipment {shipment['code']} was not sold to this buyer")
    if row_int(shipment, "material_id") != row_int(values, "material_id"):
        raise ConflictError(f"shipment {shipment['code']} is not the claimed material")
    certificate_id = _optional_id(values, "certificate_id")
    if certificate_id is not None:
        certificate = get_record(store, registry, "quality-certificate", certificate_id)
        if row_int(certificate, "shipment_id") != row_int(shipment, "id"):
            raise ConflictError(f"certificate {certificate['code']} covers another shipment")
    valuation = claim_valuation(
        row_int(values, "claimed_kg"),
        row_int(values, "price_cents_per_tonne"),
        row_int(values, "excess_bp"),
    )
    prepared = drop_none(values)
    prepared["deduction_bp"] = valuation.deduction_bp
    prepared["claimed_cents"] = valuation.gross_cents
    prepared["assessed_cents"] = valuation.net_cents
    return create_record(store, registry, "buyer-claim", prepared, actor=actor)


def add_claim_evidence(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Attach evidence to a claim that is still being decided."""
    claim = get_record(store, registry, "buyer-claim", row_int(values, "claim_id"))
    if claim["status"] not in ("open", "under_review", "evidence_requested"):
        raise ConflictError(f"claim {claim['code']} is {claim['status']}, evidence is closed")
    prepared = drop_none(values)
    with store.transaction():
        evidence = create_record(store, registry, "claim-evidence", prepared, actor=actor)
        if str(prepared.get("received_on") or ""):
            evidence = transition_record(
                store, registry, "claim-evidence", row_int(evidence, "id"), "received", actor=actor
            )
        return evidence


def verify_claim_evidence(
    store: Store, registry: SpecRegistry, evidence_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify received claim evidence."""
    return transition_record(
        store, registry, "claim-evidence", evidence_id, "verified", actor=actor
    )


def review_claim(
    store: Store, registry: SpecRegistry, claim_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Move an open or evidence-awaiting claim under review."""
    return transition_record(store, registry, "buyer-claim", claim_id, "under_review", actor=actor)


def request_claim_evidence(
    store: Store, registry: SpecRegistry, claim_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Ask the buyer for more evidence on a claim under review."""
    return transition_record(
        store, registry, "buyer-claim", claim_id, "evidence_requested", actor=actor
    )


def claim_evidence_rows(
    store: Store, registry: SpecRegistry, claim_id: int
) -> list[dict[str, object]]:
    """Every evidence row on one claim, in id order."""
    get_record(store, registry, "buyer-claim", claim_id)
    return list_all_records(store, registry, "claim-evidence", filters={"claim_id": claim_id})


DECISIONS = ("accepted", "partially_accepted", "rejected")


def decide_claim(
    store: Store,
    registry: SpecRegistry,
    claim_id: int,
    *,
    decision: str,
    decided_on: str,
    approved_cents: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Decide a claim under review, in one transaction.

    Accepting in full approves the assessed cents; accepting in
    part approves a stated amount below the assessment; rejecting
    approves nothing. Any approval needs at least one verified
    evidence row, so money never moves on an unsupported claim.
    """
    claim = get_record(store, registry, "buyer-claim", claim_id)
    if decision not in DECISIONS:
        raise ValidationError(f"decision must be one of {', '.join(DECISIONS)}")
    require_date("decided_on", decided_on)
    if decided_on < str(claim["claimed_on"]):
        raise ValidationError("decided_on is before claimed_on")
    assessed = row_int(claim, "assessed_cents")
    if decision == "accepted":
        approved = assessed if approved_cents is None else approved_cents
        if approved != assessed:
            raise ValidationError("an accepted claim approves the assessed cents")
    elif decision == "partially_accepted":
        if approved_cents is None:
            raise ValidationError("a partial acceptance needs approved_cents")
        approved = approved_cents
        if not 0 < approved < assessed:
            raise ValidationError("approved_cents must be below the assessed cents")
    else:
        if approved_cents not in (None, 0):
            raise ValidationError("a rejected claim approves no cents")
        approved = 0
    if approved > 0:
        verified = [
            row
            for row in claim_evidence_rows(store, registry, claim_id)
            if row["status"] == "verified"
        ]
        if not verified:
            raise ConflictError(f"claim {claim['code']} has no verified evidence")
    with store.transaction():
        update_record(
            store,
            registry,
            "buyer-claim",
            claim_id,
            {"decision": decision, "decided_on": decided_on, "approved_cents": approved},
            actor=actor,
        )
        return transition_record(store, registry, "buyer-claim", claim_id, decision, actor=actor)


def settle_claim(
    store: Store, registry: SpecRegistry, claim_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Settle an accepted or partially accepted claim."""
    return transition_record(store, registry, "buyer-claim", claim_id, "settled", actor=actor)


def activate_spec_limit(
    store: Store, registry: SpecRegistry, limit_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Activate a draft spec limit whose window is coherent."""
    limit = get_record(store, registry, "spec-limit", limit_id)
    effective_to = str(limit["effective_to"])
    if effective_to and effective_to < str(limit["effective_from"]):
        raise ValidationError("effective_to is before effective_from")
    return transition_record(store, registry, "spec-limit", limit_id, "active", actor=actor)


def calibration_verdict(measured: int, reference: int, tolerance: int) -> tuple[str, int]:
    """Pass when the instrument reads within tolerance of reference.

    Returns the verdict and the signed deviation (measured minus
    reference) in the measured unit.
    """
    _require_non_negative("measured", measured)
    _require_non_negative("reference", reference)
    _require_non_negative("tolerance", tolerance)
    deviation = measured - reference
    return ("pass" if abs(deviation) <= tolerance else "fail", deviation)


def record_calibration(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Record an instrument calibration check with its verdict.

    The deviation and verdict are computed from the reference and
    measured values, never taken from the caller, and a next-due
    date before the check date is refused.
    """
    tolerance = row_int(values, "tolerance_value") if values.get("tolerance_value") else 0
    verdict, deviation = calibration_verdict(
        row_int(values, "measured_value"),
        row_int(values, "reference_value"),
        tolerance,
    )
    checked_on = require_date("checked_on", values["checked_on"])
    next_due_on = str(values.get("next_due_on") or "")
    if next_due_on:
        require_date("next_due_on", next_due_on)
        if next_due_on < checked_on:
            raise ValidationError("next_due_on is before checked_on")
    prepared = drop_none(values)
    prepared["deviation_value"] = deviation
    prepared["verdict"] = verdict
    return create_record(store, registry, "calibration-check", prepared, actor=actor)


def verify_calibration(
    store: Store, registry: SpecRegistry, check_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a recorded calibration check."""
    return transition_record(
        store, registry, "calibration-check", check_id, "verified", actor=actor
    )
