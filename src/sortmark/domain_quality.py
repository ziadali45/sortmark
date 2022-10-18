"""Quality, maintenance and invoicing entity specs."""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    kg_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

SAMPLE_SPEC = EntitySpec(
    name="sample",
    table="quality_samples",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        kg_field("sample_kg"),
        bp_field("contamination_bp"),
        bp_field("moisture_bp"),
        date_field("sampled_on"),
        status_field(("recorded", "verified", "void"), "recorded"),
    ),
    status_field="status",
    transitions={"recorded": ("verified", "void"), "verified": ("void",), "void": ()},
)

WORK_ORDER_SPEC = EntitySpec(
    name="work-order",
    table="work_orders",
    fields=(
        code_field(),
        ref_field("equipment_id", "equipment"),
        text_field("title"),
        choice_field("priority", ("low", "normal", "high", "urgent"), default="normal"),
        date_field("opened_on"),
        optional_text_field("closed_on"),
        status_field(("open", "in_progress", "done", "cancelled"), "open"),
    ),
    status_field="status",
    transitions={
        "open": ("in_progress", "cancelled"),
        "in_progress": ("done", "cancelled"),
        "done": (),
        "cancelled": (),
    },
)

INVOICE_SPEC = EntitySpec(
    name="invoice",
    table="invoices",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        optional_ref_field("shipment_id", "shipment"),
        cents_field("amount_cents"),
        bp_field("tax_bp"),
        cents_field("total_cents"),
        date_field("issued_on"),
        status_field(("draft", "issued", "paid", "void"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("issued", "void"),
        "issued": ("paid", "void"),
        "paid": (),
        "void": (),
    },
)


def register_quality(registry: SpecRegistry) -> None:
    for spec in (SAMPLE_SPEC, WORK_ORDER_SPEC, INVOICE_SPEC):
        registry.register(spec)
