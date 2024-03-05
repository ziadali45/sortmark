"""Procurement entity specs: requisitions, orders, receipts, matching.

Buying runs requisition -> purchase order -> goods receipt ->
supplier invoice, with a three-way match record tying the invoice
back to what was ordered and what actually arrived. A requisition
states the need and its estimated value; converting it copies its
lines onto a draft order priced from those lines, never retyped.
Receipt lines move ordered quantities towards received, and the
order status follows the fill. Supplier invoices are matched
against received value within a declared tolerance before anyone
approves them for payment. Money is integer cents throughout.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    optional_material_ref,
    optional_party_ref,
    optional_ref_field,
    optional_text_field,
    party_ref,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

REQUISITION_PRIORITIES = ("low", "normal", "high", "urgent")
REQUISITION_STATUSES = ("draft", "submitted", "approved", "rejected", "converted", "cancelled")

PURCHASE_REQUISITION_SPEC = EntitySpec(
    name="purchase-requisition",
    table="purchase_requisitions",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("requester"),
        text_field("title"),
        choice_field("priority", REQUISITION_PRIORITIES, default="normal"),
        date_field("needed_on"),
        cents_field("estimated_cents"),
        optional_text_field("justification"),
        status_field(REQUISITION_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("submitted", "cancelled"),
        "submitted": ("approved", "rejected", "cancelled"),
        "approved": ("converted", "cancelled"),
        "rejected": ("draft",),
        "converted": (),
        "cancelled": (),
    },
    order_by="needed_on, id",
)

REQUISITION_LINE_SPEC = EntitySpec(
    name="requisition-line",
    table="requisition_lines",
    fields=(
        code_field(),
        ref_field("requisition_id", "purchase-requisition"),
        optional_material_ref(),
        text_field("description"),
        int_field("quantity", minimum=1, default=1),
        cents_field("unit_cost_cents"),
        optional_text_field("unit_label"),
    ),
    status_field=None,
    order_by="requisition_id, id",
)

ORDER_STATUSES = (
    "draft",
    "sent",
    "acknowledged",
    "partially_received",
    "received",
    "closed",
    "cancelled",
)

PURCHASE_ORDER_SPEC = EntitySpec(
    name="purchase-order",
    table="purchase_orders",
    fields=(
        code_field(),
        facility_ref(),
        party_ref(),
        optional_ref_field("requisition_id", "purchase-requisition"),
        date_field("ordered_on"),
        date_field("promised_on"),
        cents_field("subtotal_cents"),
        bp_field("tax_bp"),
        cents_field("tax_cents"),
        cents_field("total_cents"),
        optional_text_field("delivery_note"),
        status_field(ORDER_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("sent", "cancelled"),
        "sent": ("acknowledged", "partially_received", "received", "cancelled"),
        "acknowledged": ("partially_received", "received", "cancelled"),
        "partially_received": ("received", "closed"),
        "received": ("closed",),
        "closed": (),
        "cancelled": (),
    },
    order_by="promised_on, id",
)

PURCHASE_ORDER_LINE_SPEC = EntitySpec(
    name="purchase-order-line",
    table="purchase_order_lines",
    fields=(
        code_field(),
        ref_field("order_id", "purchase-order"),
        optional_material_ref(),
        text_field("description"),
        int_field("quantity_ordered", minimum=1, default=1),
        int_field("quantity_received", minimum=0, default=0),
        cents_field("unit_cost_cents"),
    ),
    status_field=None,
    order_by="order_id, id",
)


RECEIPT_STATUSES = ("draft", "posted", "rejected")

GOODS_RECEIPT_SPEC = EntitySpec(
    name="goods-receipt",
    table="goods_receipts",
    fields=(
        code_field(),
        ref_field("order_id", "purchase-order"),
        date_field("received_on"),
        text_field("receiver"),
        optional_text_field("delivery_ref"),
        int_field("quantity_received", minimum=0, default=0),
        int_field("quantity_rejected", minimum=0, default=0),
        cents_field("received_value_cents"),
        status_field(RECEIPT_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("posted", "rejected"),
        "posted": (),
        "rejected": (),
    },
    order_by="received_on, id",
)

RECEIPT_LINE_SPEC = EntitySpec(
    name="receipt-line",
    table="receipt_lines",
    fields=(
        code_field(),
        ref_field("receipt_id", "goods-receipt"),
        ref_field("order_line_id", "purchase-order-line"),
        int_field("quantity_received", minimum=0, default=0),
        int_field("quantity_rejected", minimum=0, default=0),
        cents_field("unit_cost_cents"),
        optional_text_field("rejection_reason"),
    ),
    status_field=None,
    order_by="receipt_id, id",
)

SUPPLIER_INVOICE_STATUSES = ("received", "matched", "disputed", "approved", "paid", "void")

SUPPLIER_INVOICE_SPEC = EntitySpec(
    name="supplier-invoice",
    table="supplier_invoices",
    fields=(
        code_field(),
        party_ref(),
        optional_ref_field("order_id", "purchase-order"),
        text_field("invoice_ref"),
        date_field("issued_on"),
        date_field("due_on"),
        cents_field("amount_cents"),
        cents_field("tax_cents"),
        cents_field("matched_cents"),
        status_field(SUPPLIER_INVOICE_STATUSES, "received"),
    ),
    transitions={
        "received": ("matched", "disputed", "void"),
        "matched": ("approved", "disputed", "void"),
        "disputed": ("matched", "void"),
        "approved": ("paid", "void"),
        "paid": (),
        "void": (),
    },
    order_by="due_on, id",
)

MATCH_STATUSES = ("proposed", "matched", "exception", "approved", "rejected")

INVOICE_MATCH_SPEC = EntitySpec(
    name="invoice-match",
    table="invoice_matches",
    fields=(
        code_field(),
        ref_field("invoice_id", "supplier-invoice"),
        ref_field("order_id", "purchase-order"),
        optional_ref_field("receipt_id", "goods-receipt"),
        cents_field("invoiced_cents"),
        cents_field("received_value_cents"),
        int_field("variance_cents", default=0),
        bp_field("tolerance_bp"),
        date_field("matched_on"),
        status_field(MATCH_STATUSES, "proposed"),
    ),
    transitions={
        "proposed": ("matched", "exception"),
        "matched": ("approved", "rejected"),
        "exception": ("approved", "rejected"),
        "approved": (),
        "rejected": (),
    },
    order_by="matched_on, id",
)

PROCUREMENT_SPECS = (
    PURCHASE_REQUISITION_SPEC,
    REQUISITION_LINE_SPEC,
    PURCHASE_ORDER_SPEC,
    PURCHASE_ORDER_LINE_SPEC,
    GOODS_RECEIPT_SPEC,
    RECEIPT_LINE_SPEC,
    SUPPLIER_INVOICE_SPEC,
    INVOICE_MATCH_SPEC,
)


def register_procurement(registry: SpecRegistry) -> None:
    for spec in PROCUREMENT_SPECS:
        registry.register(spec)
