"""Buyer claim and claim evidence entity specs.

Split from :mod:`sortmark.domain_lab`, which re-exports
these names. Buyer claims price a delivered shortfall in
exact cents, and claim evidence carries the proof behind
the decision.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    kg_field,
    material_ref,
    optional_ref_field,
    optional_text_field,
    party_ref,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

CLAIM_KINDS = (
    "contamination",
    "moisture",
    "short_weight",
    "grade",
    "foreign_material",
)

CLAIM_STATUSES = (
    "open",
    "under_review",
    "evidence_requested",
    "accepted",
    "partially_accepted",
    "rejected",
    "settled",
    "withdrawn",
)

BUYER_CLAIM_SPEC = EntitySpec(
    name="buyer-claim",
    table="buyer_claims",
    fields=(
        code_field(),
        ref_field("shipment_id", "shipment"),
        party_ref(),
        material_ref(),
        optional_ref_field("certificate_id", "quality-certificate"),
        choice_field("claim_kind", CLAIM_KINDS, default="contamination"),
        date_field("claimed_on"),
        kg_field("claimed_kg", default=0),
        cents_field("price_cents_per_tonne"),
        bp_field("excess_bp"),
        bp_field("deduction_bp"),
        cents_field("claimed_cents"),
        cents_field("assessed_cents"),
        cents_field("approved_cents"),
        optional_text_field("decision"),
        optional_text_field("decided_on"),
        status_field(CLAIM_STATUSES, "open"),
    ),
    transitions={
        "open": ("under_review", "withdrawn"),
        "under_review": (
            "evidence_requested",
            "accepted",
            "partially_accepted",
            "rejected",
            "withdrawn",
        ),
        "evidence_requested": ("under_review", "rejected", "withdrawn"),
        "accepted": ("settled",),
        "partially_accepted": ("settled",),
        "rejected": (),
        "settled": (),
        "withdrawn": (),
    },
    order_by="claimed_on, id",
)

EVIDENCE_KINDS = (
    "lab_report",
    "photo",
    "weighbridge",
    "correspondence",
    "retained_sample",
    "third_party",
)

CLAIM_EVIDENCE_SPEC = EntitySpec(
    name="claim-evidence",
    table="claim_evidence",
    fields=(
        code_field(),
        ref_field("claim_id", "buyer-claim"),
        optional_ref_field("sample_id", "lab-sample"),
        optional_ref_field("result_id", "test-result"),
        choice_field("evidence_kind", EVIDENCE_KINDS, default="lab_report"),
        text_field("reference"),
        optional_text_field("received_on"),
        status_field(("pending", "received", "verified", "rejected"), "pending"),
    ),
    transitions={
        "pending": ("received", "rejected"),
        "received": ("verified", "rejected"),
        "verified": (),
        "rejected": (),
    },
)
