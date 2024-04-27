"""Compliance entity specs: accreditation, evidence, returns, visits.

Recycling evidence is issued against accredited tonnage and
redeemed by producers against their declared obligation, so
every kilogram is counted once: a note's remaining balance
falls as return lines evidence it, and a return only accepts
when its shortfall is stated. Regulatory submissions and
permit returns run to fixed deadlines. Weights are integer
kilograms and money integer cents.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    kg_field,
    material_ref,
    party_ref,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

ACCREDITATION_SCHEMES = ("packaging", "weee", "batteries", "vehicles")
ACCREDITATION_STATUSES = ("active", "suspended", "expired", "withdrawn")

ACCREDITATION_SPEC = EntitySpec(
    name="accreditation",
    table="accreditations",
    fields=(
        code_field(),
        facility_ref(),
        choice_field("scheme", ACCREDITATION_SCHEMES, default="packaging"),
        text_field("reference"),
        date_field("issued_on"),
        date_field("expires_on"),
        kg_field("annual_limit_kg", default=0),
        kg_field("issued_kg", default=0),
        status_field(ACCREDITATION_STATUSES, "active"),
    ),
    transitions={
        "active": ("suspended", "expired", "withdrawn"),
        "suspended": ("active", "expired", "withdrawn"),
        "expired": (),
        "withdrawn": (),
    },
    order_by="expires_on, id",
)

EVIDENCE_STATUSES = ("issued", "partially_redeemed", "redeemed", "expired", "cancelled")

EVIDENCE_NOTE_SPEC = EntitySpec(
    name="evidence-note",
    table="evidence_notes",
    fields=(
        code_field(),
        ref_field("accreditation_id", "accreditation"),
        material_ref(),
        party_ref(),
        date_field("issued_on"),
        kg_field("quantity_kg"),
        kg_field("remaining_kg", default=0),
        cents_field("price_cents_per_tonne"),
        status_field(EVIDENCE_STATUSES, "issued"),
    ),
    transitions={
        "issued": ("partially_redeemed", "redeemed", "expired", "cancelled"),
        "partially_redeemed": ("redeemed", "expired", "cancelled"),
        "redeemed": (),
        "expired": (),
        "cancelled": (),
    },
    order_by="issued_on, id",
)

RETURN_STATUSES = ("draft", "submitted", "accepted", "rejected")

PRODUCER_RETURN_SPEC = EntitySpec(
    name="producer-return",
    table="producer_returns",
    fields=(
        code_field(),
        party_ref(),
        date_field("period_start"),
        date_field("period_end"),
        kg_field("declared_kg", default=0),
        kg_field("evidenced_kg", default=0),
        kg_field("shortfall_kg", default=0),
        status_field(RETURN_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("submitted",),
        "submitted": ("accepted", "rejected"),
        "accepted": (),
        "rejected": ("draft",),
    },
    order_by="period_start, id",
)

RETURN_LINE_SPEC = EntitySpec(
    name="return-line",
    table="return_lines",
    fields=(
        code_field(),
        ref_field("return_id", "producer-return"),
        material_ref(),
        kg_field("declared_kg", default=0),
        kg_field("evidenced_kg", default=0),
        kg_field("shortfall_kg", default=0),
    ),
    status_field=None,
    order_by="return_id, id",
)
