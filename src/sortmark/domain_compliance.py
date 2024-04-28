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
    int_field,
    kg_field,
    material_ref,
    optional_material_ref,
    optional_text_field,
    party_ref,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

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

SUBMISSION_KINDS = ("quarterly_return", "annual_return", "permit_return", "audit_response")
SUBMISSION_STATUSES = ("draft", "submitted", "accepted", "rejected")

REGULATORY_SUBMISSION_SPEC = EntitySpec(
    name="regulatory-submission",
    table="regulatory_submissions",
    fields=(
        code_field(),
        facility_ref(),
        choice_field("kind", SUBMISSION_KINDS, default="quarterly_return"),
        text_field("period"),
        date_field("due_on"),
        optional_text_field("submitted_on"),
        status_field(SUBMISSION_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("submitted",),
        "submitted": ("accepted", "rejected"),
        "accepted": (),
        "rejected": ("draft",),
    },
    order_by="due_on, id",
)

PERMIT_RETURN_STATUSES = ("draft", "submitted", "accepted", "rejected")

PERMIT_RETURN_SPEC = EntitySpec(
    name="permit-return",
    table="permit_returns",
    fields=(
        code_field(),
        facility_ref(),
        text_field("permit_ref"),
        date_field("period_start"),
        date_field("period_end"),
        kg_field("tonnes_kg", default=0),
        int_field("breaches", minimum=0, default=0),
        status_field(PERMIT_RETURN_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("submitted",),
        "submitted": ("accepted", "rejected"),
        "accepted": (),
        "rejected": ("draft",),
    },
    order_by="period_start, id",
)

OBLIGATION_STATUSES = ("open", "fulfilled", "overdue", "waived")

OBLIGATION_SPEC = EntitySpec(
    name="obligation",
    table="obligations",
    fields=(
        code_field(),
        party_ref(),
        optional_material_ref(),
        kg_field("obligation_kg"),
        kg_field("fulfilled_kg", default=0),
        date_field("deadline_on"),
        status_field(OBLIGATION_STATUSES, "open"),
    ),
    transitions={
        "open": ("fulfilled", "overdue", "waived"),
        "overdue": ("fulfilled", "waived"),
        "fulfilled": (),
        "waived": (),
    },
    order_by="deadline_on, id",
)

VISIT_STATUSES = ("scheduled", "completed", "actions_open", "closed")

REGULATOR_VISIT_SPEC = EntitySpec(
    name="regulator-visit",
    table="regulator_visits",
    fields=(
        code_field(),
        facility_ref(),
        date_field("visited_on"),
        text_field("inspector"),
        int_field("findings", minimum=0, default=0),
        int_field("major_findings", minimum=0, default=0),
        status_field(VISIT_STATUSES, "scheduled"),
    ),
    transitions={
        "scheduled": ("completed", "actions_open"),
        "completed": ("closed",),
        "actions_open": ("closed",),
        "closed": (),
    },
    order_by="visited_on, id",
)

COMPLIANCE_SPECS = (
    ACCREDITATION_SPEC,
    EVIDENCE_NOTE_SPEC,
    PRODUCER_RETURN_SPEC,
    RETURN_LINE_SPEC,
    REGULATORY_SUBMISSION_SPEC,
    PERMIT_RETURN_SPEC,
    OBLIGATION_SPEC,
    REGULATOR_VISIT_SPEC,
)


def register_compliance(registry: SpecRegistry) -> None:
    for spec in COMPLIANCE_SPECS:
        registry.register(spec)
