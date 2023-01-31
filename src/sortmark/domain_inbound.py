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

INBOUND_SPECS = (
    SUPPLIER_SCORECARD_SPEC,
    CONTAMINATION_AUDIT_SPEC,
)


def register_inbound(registry: SpecRegistry) -> None:
    for spec in INBOUND_SPECS:
        registry.register(spec)
