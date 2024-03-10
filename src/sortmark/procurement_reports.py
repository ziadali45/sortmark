"""Procurement read models: open orders, spend, exceptions, ageing.

Reports filter by status in SQL and aggregate exact integer cents
and quantities in one pass. Fill and completion rates floor in
basis points so a report never overstates what has arrived.
"""

from __future__ import annotations

from sortmark.money import ratio_bp
from sortmark.procurement import fill_bp
from sortmark.records import list_all_records, row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import parse_date, require_date

OPEN_ORDER_STATUSES = ("sent", "acknowledged", "partially_received")


def open_orders(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Sent orders not yet fully received, soonest promised first.

    Order lines are read once and grouped by order, so the report
    issues two reads however many orders are open.
    """
    lines_by_order: dict[int, list[dict[str, object]]] = {}
    for line in list_all_records(store, registry, "purchase-order-line"):
        lines_by_order.setdefault(row_int(line, "order_id"), []).append(line)
    rows: list[dict[str, object]] = []
    for order in rows_by_status(store, registry, "purchase-order", OPEN_ORDER_STATUSES):
        lines = lines_by_order.get(row_int(order, "id"), [])
        ordered = sum(row_int(line, "quantity_ordered") for line in lines)
        received = sum(row_int(line, "quantity_received") for line in lines)
        rows.append(
            {
                "order_id": row_int(order, "id"),
                "code": str(order["code"]),
                "party_id": row_int(order, "party_id"),
                "promised_on": str(order["promised_on"]),
                "status": str(order["status"]),
                "quantity_ordered": ordered,
                "quantity_received": received,
                "fill_bp": fill_bp(received, ordered) if ordered else 0,
                "total_cents": row_int(order, "total_cents"),
            }
        )
    rows.sort(key=lambda row: (str(row["promised_on"]), row_int(row, "order_id")))
    return rows


def overdue_deliveries(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Open orders promised before a date, most overdue first."""
    require_date("on_date", on_date)
    rows = []
    for order in open_orders(store, registry):
        if str(order["promised_on"]) < on_date:
            rows.append(order)
    rows.sort(key=lambda row: (str(row["promised_on"]), row_int(row, "order_id")))
    return rows


def requisition_pipeline(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Requisition counts and priced value grouped by status."""
    grouped: dict[str, dict[str, object]] = {}
    for requisition in list_all_records(store, registry, "purchase-requisition"):
        status = str(requisition["status"])
        entry = grouped.setdefault(
            status, {"status": status, "requisitions": 0, "estimated_cents": 0}
        )
        entry["requisitions"] = row_int(entry, "requisitions") + 1
        entry["estimated_cents"] = row_int(entry, "estimated_cents") + row_int(
            requisition, "estimated_cents"
        )
    return [grouped[status] for status in sorted(grouped)]


def supplier_spend(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Ordered and invoiced cents grouped by supplier, largest first.

    Cancelled and draft orders commit nothing and stay out; void
    supplier invoices likewise. The invoiced share of ordered
    value floors in basis points.
    """
    grouped: dict[int, dict[str, object]] = {}

    def entry(party_id: int) -> dict[str, object]:
        return grouped.setdefault(
            party_id,
            {
                "party_id": party_id,
                "orders": 0,
                "ordered_cents": 0,
                "invoices": 0,
                "invoiced_cents": 0,
            },
        )

    committed = ("sent", "acknowledged", "partially_received", "received", "closed")
    for order in rows_by_status(store, registry, "purchase-order", committed):
        row = entry(row_int(order, "party_id"))
        row["orders"] = row_int(row, "orders") + 1
        row["ordered_cents"] = row_int(row, "ordered_cents") + row_int(order, "total_cents")
    live = ("received", "matched", "disputed", "approved", "paid")
    for invoice in rows_by_status(store, registry, "supplier-invoice", live):
        row = entry(row_int(invoice, "party_id"))
        row["invoices"] = row_int(row, "invoices") + 1
        row["invoiced_cents"] = row_int(row, "invoiced_cents") + row_int(invoice, "amount_cents")
    rows = list(grouped.values())
    for row in rows:
        row["invoiced_bp"] = ratio_bp(row_int(row, "invoiced_cents"), row_int(row, "ordered_cents"))
    rows.sort(key=lambda row: (-row_int(row, "ordered_cents"), row_int(row, "party_id")))
    return rows


def invoice_exceptions(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Matches in exception, largest absolute variance first."""
    rows: list[dict[str, object]] = []
    matches = list_all_records(store, registry, "invoice-match", filters={"status": "exception"})
    for match in matches:
        rows.append(
            {
                "match_id": row_int(match, "id"),
                "code": str(match["code"]),
                "invoice_id": row_int(match, "invoice_id"),
                "order_id": row_int(match, "order_id"),
                "invoiced_cents": row_int(match, "invoiced_cents"),
                "received_value_cents": row_int(match, "received_value_cents"),
                "variance_cents": row_int(match, "variance_cents"),
                "matched_on": str(match["matched_on"]),
            }
        )
    rows.sort(key=lambda row: (-abs(row_int(row, "variance_cents")), row_int(row, "match_id")))
    return rows


def invoice_ageing(store: Store, registry: SpecRegistry, *, as_of: str) -> list[dict[str, object]]:
    """Unpaid supplier invoices bucketed by days past due.

    Buckets are current (not yet due), 1-30, 31-60, 61-90 and
    over 90 days past the due date; paid and void invoices are
    settled and stay out. Amounts are exact gross cents.
    """
    require_date("as_of", as_of)
    as_of_date = parse_date("as_of", as_of)
    buckets = ("current", "1_30", "31_60", "61_90", "over_90")
    grouped = {name: {"bucket": name, "invoices": 0, "amount_cents": 0} for name in buckets}
    unpaid = ("received", "matched", "disputed", "approved")
    for invoice in rows_by_status(store, registry, "supplier-invoice", unpaid):
        days = (as_of_date - parse_date("due_on", str(invoice["due_on"]))).days
        if days <= 0:
            name = "current"
        elif days <= 30:
            name = "1_30"
        elif days <= 60:
            name = "31_60"
        elif days <= 90:
            name = "61_90"
        else:
            name = "over_90"
        entry = grouped[name]
        entry["invoices"] = row_int(entry, "invoices") + 1
        entry["amount_cents"] = row_int(entry, "amount_cents") + row_int(invoice, "amount_cents")
    return [grouped[name] for name in buckets]


def receipt_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Posted receipts grouped by order: quantities, rejects, value."""
    grouped: dict[int, dict[str, object]] = {}
    receipts = list_all_records(store, registry, "goods-receipt", filters={"status": "posted"})
    for receipt in receipts:
        order_id = row_int(receipt, "order_id")
        entry = grouped.setdefault(
            order_id,
            {
                "order_id": order_id,
                "receipts": 0,
                "quantity_received": 0,
                "quantity_rejected": 0,
                "received_value_cents": 0,
            },
        )
        entry["receipts"] = row_int(entry, "receipts") + 1
        entry["quantity_received"] = row_int(entry, "quantity_received") + row_int(
            receipt, "quantity_received"
        )
        entry["quantity_rejected"] = row_int(entry, "quantity_rejected") + row_int(
            receipt, "quantity_rejected"
        )
        entry["received_value_cents"] = row_int(entry, "received_value_cents") + row_int(
            receipt, "received_value_cents"
        )
    rows = list(grouped.values())
    for row in rows:
        delivered = row_int(row, "quantity_received") + row_int(row, "quantity_rejected")
        row["rejection_bp"] = ratio_bp(row_int(row, "quantity_rejected"), delivered)
    rows.sort(key=lambda row: row_int(row, "order_id"))
    return rows
