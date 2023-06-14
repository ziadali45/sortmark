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
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_records, row_int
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
    shipment = get_record(store, registry, "shipment", int(str(values["shipment_id"])))
    if row_int(shipment, "party_id") != int(str(values["party_id"])):
        raise ConflictError(f"shipment {shipment['code']} was not sold to this buyer")
    if row_int(shipment, "material_id") != int(str(values["material_id"])):
        raise ConflictError(f"shipment {shipment['code']} is not the claimed material")
    certificate_id = _optional_id(values, "certificate_id")
    if certificate_id is not None:
        certificate = get_record(store, registry, "quality-certificate", certificate_id)
        if row_int(certificate, "shipment_id") != row_int(shipment, "id"):
            raise ConflictError(f"certificate {certificate['code']} covers another shipment")
    valuation = claim_valuation(
        int(str(values["claimed_kg"])),
        int(str(values["price_cents_per_tonne"])),
        int(str(values["excess_bp"])),
    )
    prepared = {key: value for key, value in values.items() if value is not None}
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
    claim = get_record(store, registry, "buyer-claim", int(str(values["claim_id"])))
    if claim["status"] not in ("open", "under_review", "evidence_requested"):
        raise ConflictError(f"claim {claim['code']} is {claim['status']}, evidence is closed")
    prepared = {key: value for key, value in values.items() if value is not None}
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
    return list_records(
        store, registry, "claim-evidence", filters={"claim_id": claim_id}, limit=1000
    )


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
    verdict, deviation = calibration_verdict(
        int(str(values["measured_value"])),
        int(str(values["reference_value"])),
        int(str(values.get("tolerance_value") or 0)),
    )
    checked_on = require_date("checked_on", values["checked_on"])
    next_due_on = str(values.get("next_due_on") or "")
    if next_due_on:
        require_date("next_due_on", next_due_on)
        if next_due_on < checked_on:
            raise ValidationError("next_due_on is before checked_on")
    prepared = {key: value for key, value in values.items() if value is not None}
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


def shipment_results(
    store: Store, registry: SpecRegistry, shipment_id: int, *, verified_only: bool = True
) -> list[dict[str, object]]:
    """Results behind a shipment, through its samples, in id order."""
    get_record(store, registry, "shipment", shipment_id)
    status_clause = "AND r.status = 'verified'" if verified_only else "AND r.status != 'void'"
    return store.query(
        "SELECT r.* FROM test_results r "
        "JOIN lab_samples s ON s.id = r.sample_id "
        f"WHERE s.shipment_id = ? {status_clause} ORDER BY r.id",
        (shipment_id,),
    )


def certificate_blockers(results: list[dict[str, object]]) -> tuple[str, ...]:
    """Reasons verified results cannot support a certificate."""
    if not results:
        return ("no verified test results for this shipment",)
    blockers: list[str] = []
    for result in results:
        if result["verdict"] == "fail":
            blockers.append(
                f"result {result['code']} failed {result['parameter']} "
                f"by {result['deviation_value']} {result['unit']}"
            )
    return tuple(blockers)


def issue_certificate(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    shipment_id: int,
    issued_on: str,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Issue a quality certificate gated on passing verified results.

    At least one verified result must stand behind the shipment and
    none may have failed; marginal results are counted and shown,
    not hidden. Counts and the worst deviation are snapshotted,
    and creation plus the move to issued are one transaction.
    """
    shipment = get_record(store, registry, "shipment", shipment_id)
    if shipment["status"] == "cancelled":
        raise ConflictError(f"shipment {shipment['code']} is cancelled")
    require_date("issued_on", issued_on)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < issued_on:
            raise ValidationError("expires_on is before issued_on")
    results = shipment_results(store, registry, shipment_id)
    blockers = certificate_blockers(results)
    if blockers:
        raise ConflictError("; ".join(blockers))
    samples = list_records(
        store, registry, "lab-sample", filters={"shipment_id": shipment_id}, limit=1000
    )
    with store.transaction():
        certificate = create_record(
            store,
            registry,
            "quality-certificate",
            {
                "code": code,
                "shipment_id": shipment_id,
                "facility_id": row_int(shipment, "facility_id"),
                "material_id": row_int(shipment, "material_id"),
                "party_id": row_int(shipment, "party_id"),
                "sample_id": row_int(samples[0], "id") if samples else None,
                "issued_on": issued_on,
                "expires_on": expires_on,
                "result_count": len(results),
                "pass_count": sum(1 for r in results if r["verdict"] == "pass"),
                "marginal_count": sum(1 for r in results if r["verdict"] == "marginal"),
                "fail_count": 0,
                "worst_deviation_bp": max(row_int(r, "deviation_bp") for r in results),
            },
            actor=actor,
        )
        return transition_record(
            store,
            registry,
            "quality-certificate",
            row_int(certificate, "id"),
            "issued",
            actor=actor,
        )


def revoke_certificate(
    store: Store, registry: SpecRegistry, certificate_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Revoke a draft or issued certificate."""
    return transition_record(
        store, registry, "quality-certificate", certificate_id, "revoked", actor=actor
    )
