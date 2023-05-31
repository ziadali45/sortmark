"""Buyer claims and instrument calibration for the quality lab.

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

from sortmark.errors import ConflictError
from sortmark.lab import _optional_id, claim_valuation
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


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
