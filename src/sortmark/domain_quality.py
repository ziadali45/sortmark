"""Quality and invoicing entity specs."""

from sortmark.specs import (
    RECORDED_TRANSITIONS,
    EntitySpec,
    SpecRegistry,
    bp_field,
    cents_field,
    code_field,
    date_field,
    facility_ref,
    kg_field,
    material_ref,
    optional_ref_field,
    party_ref,
    recorded_status_field,
    status_field,
    total_cents_field,
)

SAMPLE_SPEC = EntitySpec(
    name="sample",
    table="quality_samples",
    fields=(
        code_field(),
        facility_ref(),
        material_ref(),
        kg_field("sample_kg"),
        bp_field("contamination_bp"),
        bp_field("moisture_bp"),
        date_field("sampled_on"),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
)

INVOICE_SPEC = EntitySpec(
    name="invoice",
    table="invoices",
    fields=(
        code_field(),
        party_ref(),
        optional_ref_field("shipment_id", "shipment"),
        cents_field("amount_cents"),
        bp_field("tax_bp"),
        total_cents_field(),
        date_field("issued_on"),
        status_field(("draft", "issued", "paid", "void"), "draft"),
    ),
    transitions={
        "draft": ("issued", "void"),
        "issued": ("paid", "void"),
        "paid": (),
        "void": (),
    },
)


def register_quality(registry: SpecRegistry) -> None:
    registry.register_all((SAMPLE_SPEC, INVOICE_SPEC))
