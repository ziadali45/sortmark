"""Inbound quality entity specs.

Six entities cover how incoming material is judged: a supplier
scorecard summarises a party's loads over a period, a contamination
audit inspects a facility (optionally one supplier or material) and
raises findings, a rejection appeal contests a rejected load and any
fee charged for it, and a sampling plan schedules sampling events
against loads and quality samples. Existing load, sample, material,
party and facility records are referenced, never duplicated. Rates
are integer basis points, weights integer kilograms and fees integer
cents throughout.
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
from sortmark.specs import EntitySpec, SpecRegistry

SCORECARD_GRADES = ("ungraded", "a", "b", "c", "d")

SUPPLIER_SCORECARD_SPEC = EntitySpec(
    name="supplier-scorecard",
    table="supplier_scorecards",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        ref_field("facility_id", "facility"),
        optional_ref_field("material_id", "material"),
        date_field("period_start"),
        date_field("period_end"),
        int_field("load_count", minimum=0, default=0),
        int_field("accepted_count", minimum=0, default=0),
        int_field("rejected_count", minimum=0, default=0),
        kg_field("net_kg", default=0),
        kg_field("accepted_kg", default=0),
        kg_field("rejected_kg", default=0),
        bp_field("contamination_bp"),
        bp_field("acceptance_bp"),
        choice_field("grade", SCORECARD_GRADES, default="ungraded"),
        status_field(("draft", "published", "superseded", "void"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("published", "void"),
        "published": ("superseded", "void"),
        "superseded": (),
        "void": (),
    },
)

CONTAMINATION_AUDIT_SPEC = EntitySpec(
    name="contamination-audit",
    table="contamination_audits",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        optional_ref_field("party_id", "party"),
        optional_ref_field("material_id", "material"),
        text_field("auditor"),
        date_field("scheduled_on"),
        optional_text_field("started_on"),
        optional_text_field("completed_on"),
        int_field("sample_count", minimum=0, default=0),
        int_field("finding_count", minimum=0, default=0),
        status_field(("scheduled", "in_progress", "completed", "cancelled"), "scheduled"),
    ),
    status_field="status",
    transitions={
        "scheduled": ("in_progress", "cancelled"),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
)

FINDING_CATEGORIES = (
    "contamination",
    "moisture",
    "prohibited_item",
    "documentation",
    "weighbridge",
    "housekeeping",
    "other",
)

FINDING_SEVERITIES = ("minor", "major", "critical")

AUDIT_FINDING_SPEC = EntitySpec(
    name="audit-finding",
    table="audit_findings",
    fields=(
        code_field(),
        ref_field("audit_id", "contamination-audit"),
        optional_ref_field("load_id", "load"),
        optional_ref_field("sample_id", "sample"),
        choice_field("category", FINDING_CATEGORIES),
        choice_field("severity", FINDING_SEVERITIES, default="minor"),
        text_field("title"),
        date_field("due_on"),
        optional_text_field("corrective_action"),
        optional_text_field("closed_on"),
        status_field(
            ("open", "acknowledged", "corrected", "verified", "closed", "escalated"),
            "open",
        ),
    ),
    status_field="status",
    transitions={
        "open": ("acknowledged", "escalated"),
        "acknowledged": ("corrected", "escalated"),
        "corrected": ("verified", "acknowledged"),
        "verified": ("closed",),
        "escalated": ("acknowledged", "corrected"),
        "closed": (),
    },
)

APPEAL_OUTCOMES = ("pending", "upheld", "overturned", "partial")

REJECTION_APPEAL_SPEC = EntitySpec(
    name="rejection-appeal",
    table="rejection_appeals",
    fields=(
        code_field(),
        ref_field("load_id", "load"),
        ref_field("party_id", "party"),
        text_field("grounds"),
        cents_field("fee_cents"),
        cents_field("reversal_cents"),
        bp_field("reversal_bp"),
        choice_field("outcome", APPEAL_OUTCOMES, default="pending"),
        date_field("lodged_on"),
        optional_text_field("decided_on"),
        optional_text_field("decision_note"),
        status_field(("submitted", "under_review", "decided", "withdrawn"), "submitted"),
    ),
    status_field="status",
    transitions={
        "submitted": ("under_review", "withdrawn"),
        "under_review": ("decided", "withdrawn"),
        "decided": (),
        "withdrawn": (),
    },
)

SAMPLING_PLAN_SPEC = EntitySpec(
    name="sampling-plan",
    table="sampling_plans",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        optional_ref_field("party_id", "party"),
        kg_field("expected_period_kg", default=0),
        int_field("period_days", minimum=1, default=30),
        kg_field("sample_kg", default=0),
        int_field("samples_per_period", minimum=0, default=0),
        int_field("interval_days", minimum=0, default=0),
        kg_field("min_load_kg", default=0),
        status_field(("draft", "active", "retired"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "retired"),
        "active": ("retired",),
        "retired": (),
    },
)

SAMPLING_EVENT_SPEC = EntitySpec(
    name="sampling-event",
    table="sampling_events",
    fields=(
        code_field(),
        ref_field("plan_id", "sampling-plan"),
        optional_ref_field("load_id", "load"),
        optional_ref_field("sample_id", "sample"),
        date_field("due_on"),
        optional_text_field("collected_on"),
        status_field(("due", "collected", "verified", "missed", "waived"), "due"),
    ),
    status_field="status",
    transitions={
        "due": ("collected", "missed", "waived"),
        "collected": ("verified", "waived"),
        "missed": ("waived",),
        "verified": (),
        "waived": (),
    },
)

INBOUND_SPECS = (
    SUPPLIER_SCORECARD_SPEC,
    CONTAMINATION_AUDIT_SPEC,
    AUDIT_FINDING_SPEC,
    REJECTION_APPEAL_SPEC,
    SAMPLING_PLAN_SPEC,
    SAMPLING_EVENT_SPEC,
)


def register_inbound(registry: SpecRegistry) -> None:
    for spec in INBOUND_SPECS:
        registry.register(spec)
