"""Procurement operations: pricing, conversion, receipts, matching.

Every figure is exact integer arithmetic: line values are quantity
times unit cents, tax is a basis-point share rounded half-up once
on the subtotal, and a three-way match compares invoiced cents
against received value with a basis-point tolerance on the received
figure. Multi-step operations run in one transaction with their
checks under the write lock, so a refused conversion, receipt or
match leaves no half-copied lines or half-moved statuses behind.
Reports live in :mod:`sortmark.procurement_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.procurement_convert import convert_requisition as convert_requisition
from sortmark.procurement_convert import priced as _priced
from sortmark.procurement_convert import requisition_lines as requisition_lines
from sortmark.procurement_convert import requisition_value_cents as requisition_value_cents
from sortmark.procurement_invoices import approve_supplier_invoice as approve_supplier_invoice
from sortmark.procurement_invoices import match_supplier_invoice as match_supplier_invoice
from sortmark.procurement_invoices import order_lines as order_lines
from sortmark.procurement_invoices import received_value_cents as received_value_cents
from sortmark.procurement_pricing import (
    APPROVAL_TIERS,
    MatchDecision,
    OrderTotals,
    approval_tier,
    fill_bp,
    line_value_cents,
    match_decision,
    order_totals,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

__all__ = [
    "APPROVAL_TIERS",
    "MatchDecision",
    "OrderTotals",
    "approval_tier",
    "fill_bp",
    "line_value_cents",
    "match_decision",
    "order_totals",
]


def submit_requisition(
    store: Store, registry: SpecRegistry, requisition_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Submit a draft requisition that has at least one priced line.

    The stored estimate is replaced by the exact line value, so
    approval is judged on priced lines, not a guessed estimate.
    """
    with store.transaction():
        requisition = get_record(store, registry, "purchase-requisition", requisition_id)
        if str(requisition["status"]) != "draft":
            raise ConflictError(
                f"requisition {requisition['code']} is {requisition['status']}, not draft"
            )
        value = requisition_value_cents(store, registry, requisition_id)
        if value <= 0:
            raise ConflictError(f"requisition {requisition['code']} has no priced lines")
        update_record(
            store,
            registry,
            "purchase-requisition",
            requisition_id,
            {"estimated_cents": value},
            actor=actor,
        )
        return transition_record(
            store, registry, "purchase-requisition", requisition_id, "submitted", actor=actor
        )


def approve_requisition(
    store: Store, registry: SpecRegistry, requisition_id: int, *, tier: str, actor: str = "cli"
) -> dict[str, object]:
    """Approve a submitted requisition at a sufficient tier.

    The approving tier must reach the tier the priced value
    requires; a supervisor cannot approve a director-value buy.
    """
    tiers = [name for _, name in APPROVAL_TIERS] + ["board"]
    if tier not in tiers:
        raise ValidationError(f"tier must be one of {', '.join(tiers)}")
    with store.transaction():
        requisition = get_record(store, registry, "purchase-requisition", requisition_id)
        if str(requisition["status"]) != "submitted":
            raise ConflictError(
                f"requisition {requisition['code']} is {requisition['status']}, not submitted"
            )
        required = approval_tier(row_int(requisition, "estimated_cents"))
        if tiers.index(tier) < tiers.index(required):
            raise ConflictError(
                f"requisition {requisition['code']} needs {required} approval, not {tier}"
            )
        return transition_record(
            store, registry, "purchase-requisition", requisition_id, "approved", actor=actor
        )


def price_order(
    store: Store, registry: SpecRegistry, order_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Reprice a draft order from its lines at its stored tax rate."""
    with store.transaction():
        order = get_record(store, registry, "purchase-order", order_id)
        if str(order["status"]) != "draft":
            raise ConflictError(f"order {order['code']} is {order['status']}, not draft")
        lines = order_lines(store, registry, order_id)
        totals = order_totals(_priced(lines, "quantity_ordered"), row_int(order, "tax_bp"))
        return update_record(
            store,
            registry,
            "purchase-order",
            order_id,
            {
                "subtotal_cents": totals.subtotal_cents,
                "tax_cents": totals.tax_cents,
                "total_cents": totals.total_cents,
            },
            actor=actor,
        )


def send_order(
    store: Store, registry: SpecRegistry, order_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Send a priced draft order; an unpriced order cannot go out."""
    with store.transaction():
        order = get_record(store, registry, "purchase-order", order_id)
        if str(order["status"]) != "draft":
            raise ConflictError(f"order {order['code']} is {order['status']}, not draft")
        if row_int(order, "total_cents") <= 0 or not order_lines(store, registry, order_id):
            raise ConflictError(f"order {order['code']} has no priced lines to send")
        return transition_record(store, registry, "purchase-order", order_id, "sent", actor=actor)


def receive_goods(
    store: Store,
    registry: SpecRegistry,
    order_id: int,
    *,
    code: str,
    received_on: str,
    receiver: str,
    deliveries: list[tuple[int, int, int]],
    delivery_ref: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Post a goods receipt against a sent order, atomically.

    ``deliveries`` holds (order line id, quantity received,
    quantity rejected) per line. Cumulative received can never
    exceed ordered; rejected units are recorded but do not fill
    the order. The order moves to partially_received or received
    by its exact fill, and any refusal rolls the receipt back.
    """
    require_date("received_on", received_on)
    if not deliveries:
        raise ValidationError("deliveries must name at least one order line")
    seen: set[int] = set()
    for line_id, received, rejected in deliveries:
        if line_id in seen:
            raise ValidationError(f"order line {line_id} appears twice in one receipt")
        seen.add(line_id)
        _require_non_negative("quantity_received", received)
        _require_non_negative("quantity_rejected", rejected)
        if received == 0 and rejected == 0:
            raise ValidationError(f"order line {line_id} delivers nothing")
    with store.transaction():
        order = get_record(store, registry, "purchase-order", order_id)
        if str(order["status"]) not in ("sent", "acknowledged", "partially_received"):
            raise ConflictError(f"order {order['code']} is {order['status']}, not receivable")
        lines = {row_int(line, "id"): line for line in order_lines(store, registry, order_id)}
        for line_id, received, _rejected in deliveries:
            if line_id not in lines:
                raise ValidationError(f"order line {line_id} is not on order {order['code']}")
            line = lines[line_id]
            if row_int(line, "quantity_received") + received > row_int(line, "quantity_ordered"):
                raise ConflictError(
                    f"receipt over-delivers line {line['code']}: "
                    f"{row_int(line, 'quantity_received')} already received of "
                    f"{row_int(line, 'quantity_ordered')} ordered"
                )
        receipt = create_record(
            store,
            registry,
            "goods-receipt",
            {
                "code": code,
                "order_id": order_id,
                "received_on": received_on,
                "receiver": receiver,
                "delivery_ref": delivery_ref,
            },
            actor=actor,
        )
        total_received = 0
        total_rejected = 0
        received_value = 0
        for index, (line_id, received, rejected) in enumerate(deliveries, start=1):
            line = lines[line_id]
            create_record(
                store,
                registry,
                "receipt-line",
                {
                    "code": f"{code}-{index}",
                    "receipt_id": row_int(receipt, "id"),
                    "order_line_id": line_id,
                    "quantity_received": received,
                    "quantity_rejected": rejected,
                    "unit_cost_cents": row_int(line, "unit_cost_cents"),
                },
                actor=actor,
            )
            update_record(
                store,
                registry,
                "purchase-order-line",
                line_id,
                {"quantity_received": row_int(line, "quantity_received") + received},
                actor=actor,
            )
            total_received += received
            total_rejected += rejected
            received_value += received * row_int(line, "unit_cost_cents")
        update_record(
            store,
            registry,
            "goods-receipt",
            row_int(receipt, "id"),
            {
                "quantity_received": total_received,
                "quantity_rejected": total_rejected,
                "received_value_cents": received_value,
            },
            actor=actor,
        )
        posted = transition_record(
            store, registry, "goods-receipt", row_int(receipt, "id"), "posted", actor=actor
        )
        refreshed = order_lines(store, registry, order_id)
        ordered_total = sum(row_int(line, "quantity_ordered") for line in refreshed)
        received_total = sum(row_int(line, "quantity_received") for line in refreshed)
        target = "received" if received_total == ordered_total else "partially_received"
        if target != str(order["status"]):
            order = transition_record(
                store, registry, "purchase-order", order_id, target, actor=actor
            )
    return {"receipt": posted, "order": order, "fill_bp": fill_bp(received_total, ordered_total)}
