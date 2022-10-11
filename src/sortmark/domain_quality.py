"""Quality, maintenance and invoicing entity specs."""

from __future__ import annotations

from functools import partial

from sortmark.spec_helpers import ref_field as _ref
from sortmark.spec_helpers import status_field as _status
from sortmark.specs import EntitySpec, FieldSpec, SpecRegistry
from sortmark.validation import (
    optional_text,
    require_cents,
    require_choice,
    require_code,
    require_date,
    require_int,
    require_kg,
    require_percent_bp,
    require_text,
)

SAMPLE_SPEC = EntitySpec(
    name="sample",
    table="quality_samples",
    fields=(
        FieldSpec("code", require_code),
        _ref("facility_id", "facility"),
        _ref("material_id", "material"),
        FieldSpec("sample_kg", require_kg, cli_type=int),
        FieldSpec("contamination_bp", require_percent_bp, required=False, default=0, cli_type=int),
        FieldSpec("moisture_bp", require_percent_bp, required=False, default=0, cli_type=int),
        FieldSpec("sampled_on", require_date),
        _status(("recorded", "verified", "void"), "recorded"),
    ),
    status_field="status",
    transitions={"recorded": ("verified", "void"), "verified": ("void",), "void": ()},
)

WORK_ORDER_SPEC = EntitySpec(
    name="work-order",
    table="work_orders",
    fields=(
        FieldSpec("code", require_code),
        _ref("equipment_id", "equipment"),
        FieldSpec("title", require_text),
        FieldSpec(
            "priority",
            partial(require_choice, choices=("low", "normal", "high", "urgent")),
            required=False,
            default="normal",
        ),
        FieldSpec("opened_on", require_date),
        FieldSpec("closed_on", optional_text, required=False, default=""),
        _status(("open", "in_progress", "done", "cancelled"), "open"),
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
        FieldSpec("code", require_code),
        _ref("party_id", "party"),
        FieldSpec(
            "shipment_id",
            partial(require_int, minimum=1),
            required=False,
            default=None,
            reference="shipment",
            cli_type=int,
        ),
        FieldSpec("amount_cents", require_cents, required=False, default=0, cli_type=int),
        FieldSpec("tax_bp", require_percent_bp, required=False, default=0, cli_type=int),
        FieldSpec("total_cents", require_cents, required=False, default=0, cli_type=int),
        FieldSpec("issued_on", require_date),
        _status(("draft", "issued", "paid", "void"), "draft"),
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
