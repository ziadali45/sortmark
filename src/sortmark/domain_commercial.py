"""Commercial entity specs: price index, settlement, payment.

A price index is a published market price for one material over a
period; a settlement is what a buyer owes for delivered material in
a period after deductions and rebates; a payment is money received
from a party, allocated to an invoice or settlement when known.
Credit notes, rebates and deductions are declared below the first
three specs. All specs use the shared field builders so validation
and CLI types stay consistent with the core domains.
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

PAYMENT_METHODS = ("bank_transfer", "card", "cash", "cheque", "direct_debit")

PRICE_INDEX_SPEC = EntitySpec(
    name="price-index",
    table="price_indexes",
    fields=(
        code_field(),
        ref_field("material_id", "material"),
        text_field("index_name"),
        date_field("period_start"),
        date_field("period_end"),
        cents_field("index_cents_per_tonne"),
        int_field("movement_bp", default=0),
        optional_text_field("source"),
        status_field(("draft", "published", "superseded"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("published",),
        "published": ("superseded",),
        "superseded": (),
    },
    order_by="period_start, id",
)

SETTLEMENT_SPEC = EntitySpec(
    name="settlement",
    table="settlements",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        ref_field("material_id", "material"),
        optional_ref_field("shipment_id", "shipment"),
        date_field("period_start"),
        date_field("period_end"),
        kg_field("total_kg", default=0),
        cents_field("price_cents_per_tonne"),
        bp_field("rebate_rate_bp"),
        int_field("shipment_count", minimum=0, default=0),
        cents_field("gross_cents"),
        cents_field("deductions_cents"),
        cents_field("rebate_cents"),
        cents_field("net_cents"),
        status_field(
            ("draft", "calculated", "approved", "paid", "disputed", "cancelled"),
            "draft",
        ),
    ),
    status_field="status",
    transitions={
        "draft": ("calculated", "cancelled"),
        "calculated": ("approved", "disputed", "cancelled"),
        "approved": ("paid", "disputed"),
        "disputed": ("calculated", "cancelled"),
        "paid": (),
        "cancelled": (),
    },
    order_by="period_start, id",
)

PAYMENT_SPEC = EntitySpec(
    name="payment",
    table="payments",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        optional_ref_field("invoice_id", "invoice"),
        optional_ref_field("settlement_id", "settlement"),
        cents_field("amount_cents"),
        cents_field("allocated_cents"),
        choice_field("method", PAYMENT_METHODS, default="bank_transfer"),
        date_field("received_on"),
        optional_text_field("reference"),
        status_field(
            ("received", "partially_allocated", "allocated", "reversed"),
            "received",
        ),
    ),
    status_field="status",
    transitions={
        "received": ("partially_allocated", "allocated", "reversed"),
        "partially_allocated": ("allocated", "reversed"),
        "allocated": ("reversed",),
        "reversed": (),
    },
    order_by="received_on, id",
)


CREDIT_REASONS = ("quality", "short_weight", "pricing_error", "returned", "other")

CREDIT_NOTE_SPEC = EntitySpec(
    name="credit-note",
    table="credit_notes",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        optional_ref_field("invoice_id", "invoice"),
        cents_field("amount_cents"),
        cents_field("applied_cents"),
        choice_field("reason", CREDIT_REASONS, default="other"),
        date_field("issued_on"),
        optional_text_field("note"),
        status_field(
            ("draft", "issued", "partially_applied", "applied", "void"),
            "draft",
        ),
    ),
    status_field="status",
    transitions={
        "draft": ("issued", "void"),
        "issued": ("partially_applied", "applied", "void"),
        "partially_applied": ("applied",),
        "applied": (),
        "void": (),
    },
    order_by="issued_on, id",
)

REBATE_SPEC = EntitySpec(
    name="rebate",
    table="rebates",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        ref_field("material_id", "material"),
        optional_ref_field("settlement_id", "settlement"),
        date_field("period_start"),
        date_field("period_end"),
        kg_field("threshold_kg", default=0),
        kg_field("qualifying_kg", default=0),
        bp_field("rate_bp"),
        cents_field("accrued_cents"),
        status_field(
            ("accruing", "earned", "paid", "forfeited", "expired"),
            "accruing",
        ),
    ),
    status_field="status",
    transitions={
        "accruing": ("earned", "forfeited", "expired"),
        "earned": ("paid", "expired"),
        "paid": (),
        "forfeited": (),
        "expired": (),
    },
    order_by="period_start, id",
)

DEDUCTION_KINDS = ("contamination", "moisture", "transport", "quality", "admin", "other")

DEDUCTION_SPEC = EntitySpec(
    name="deduction",
    table="deductions",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        optional_ref_field("settlement_id", "settlement"),
        optional_ref_field("shipment_id", "shipment"),
        choice_field("kind", DEDUCTION_KINDS, default="other"),
        cents_field("amount_cents"),
        bp_field("rate_bp"),
        kg_field("basis_kg", default=0),
        optional_text_field("reason"),
        status_field(("proposed", "applied", "waived", "disputed"), "proposed"),
    ),
    status_field="status",
    transitions={
        "proposed": ("applied", "waived", "disputed"),
        "applied": ("disputed", "waived"),
        "disputed": ("applied", "waived"),
        "waived": (),
    },
)

COMMERCIAL_SPECS = (
    PRICE_INDEX_SPEC,
    SETTLEMENT_SPEC,
    PAYMENT_SPEC,
    CREDIT_NOTE_SPEC,
    REBATE_SPEC,
    DEDUCTION_SPEC,
)


def register_commercial(registry: SpecRegistry) -> None:
    for spec in COMMERCIAL_SPECS:
        registry.register(spec)
