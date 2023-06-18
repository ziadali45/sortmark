"""Contracts and tenders entity specs.

The ``contract`` entity itself lives in the stock domain (one
party, one material, a price per tonne, a term); this module
declares the commercial machinery around it and references that
contract rather than duplicating it. A tender invites bids for a
material stream at a facility and scores them on weighted price,
quality and service basis points. The winning bid becomes a draft
contract with committed contract lines; signed amendments carry
the insurance cover activation checks; milestones measure delivery
against the commitment and earn service credits when missed; price
reviews move the contract price with a published index inside a
cap/floor collar. Settlements, pricing and payments stay in the
commercial domain — a contract line is a commitment, not an
invoice.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    int_field,
    kg_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

TENDER_KINDS = ("offtake", "supply", "service")

TENDER_STATUSES = ("draft", "open", "evaluating", "awarded", "cancelled")

TENDER_SPEC = EntitySpec(
    name="tender",
    table="tenders",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        text_field("title"),
        choice_field("kind", TENDER_KINDS, default="offtake"),
        kg_field("estimated_kg", default=0),
        date_field("opens_on"),
        date_field("closes_on"),
        bp_field("price_weight_bp", default=6000),
        bp_field("quality_weight_bp", default=2500),
        bp_field("service_weight_bp", default=1500),
        optional_ref_field("awarded_contract_id", "contract"),
        status_field(TENDER_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("open", "cancelled"),
        "open": ("evaluating", "cancelled"),
        "evaluating": ("awarded", "cancelled"),
        "awarded": (),
        "cancelled": (),
    },
    order_by="closes_on, id",
)

BID_STATUSES = ("submitted", "shortlisted", "won", "lost", "withdrawn", "rejected")

TENDER_BID_SPEC = EntitySpec(
    name="tender-bid",
    table="tender_bids",
    fields=(
        code_field(),
        ref_field("tender_id", "tender"),
        ref_field("party_id", "party"),
        cents_field("price_cents_per_tonne"),
        kg_field("offered_kg", default=0),
        bp_field("quality_score_bp"),
        bp_field("service_score_bp"),
        bp_field("price_score_bp"),
        bp_field("total_score_bp"),
        date_field("submitted_on"),
        optional_text_field("valid_until"),
        status_field(BID_STATUSES, "submitted"),
    ),
    status_field="status",
    transitions={
        "submitted": ("shortlisted", "won", "lost", "withdrawn", "rejected"),
        "shortlisted": ("won", "lost", "withdrawn", "rejected"),
        "won": (),
        "lost": (),
        "withdrawn": (),
        "rejected": (),
    },
    order_by="total_score_bp DESC, price_cents_per_tonne, id",
)

LINE_STATUSES = ("pending", "active", "fulfilled", "cancelled")

CONTRACT_LINE_SPEC = EntitySpec(
    name="contract-line",
    table="contract_lines",
    fields=(
        code_field(),
        ref_field("contract_id", "contract"),
        ref_field("material_id", "material"),
        optional_ref_field("facility_id", "facility"),
        kg_field("committed_kg", default=0),
        kg_field("delivered_kg", default=0),
        cents_field("price_cents_per_tonne"),
        date_field("starts_on"),
        date_field("ends_on"),
        status_field(LINE_STATUSES, "pending"),
    ),
    status_field="status",
    transitions={
        "pending": ("active", "cancelled"),
        "active": ("fulfilled", "cancelled"),
        "fulfilled": (),
        "cancelled": (),
    },
    order_by="starts_on, id",
)

AMENDMENT_KINDS = (
    "extension",
    "price_change",
    "volume_change",
    "insurance_renewal",
    "other",
)

AMENDMENT_STATUSES = ("draft", "signed", "applied", "rejected", "void")

CONTRACT_AMENDMENT_SPEC = EntitySpec(
    name="contract-amendment",
    table="contract_amendments",
    fields=(
        code_field(),
        ref_field("contract_id", "contract"),
        optional_ref_field("line_id", "contract-line"),
        choice_field("kind", AMENDMENT_KINDS, default="other"),
        text_field("summary"),
        date_field("effective_on"),
        optional_text_field("signed_on"),
        optional_text_field("insurance_expires_on"),
        optional_text_field("new_ends_on"),
        cents_field("new_price_cents_per_tonne"),
        int_field("delta_kg", default=0),
        status_field(AMENDMENT_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("signed", "rejected", "void"),
        "signed": ("applied", "void"),
        "applied": (),
        "rejected": (),
        "void": (),
    },
    order_by="effective_on, id",
)
