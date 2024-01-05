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
from sortmark.specs import EntitySpec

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
