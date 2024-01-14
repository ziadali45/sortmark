"""Procurement read models: open orders, spend, exceptions, ageing.

Reports filter by status in SQL and aggregate exact integer cents
and quantities in one pass. Fill and completion rates floor in
basis points so a report never overstates what has arrived.
"""

from __future__ import annotations

from sortmark.money import ratio_bp
from sortmark.procurement import fill_bp, order_lines
from sortmark.records import list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date

OPEN_ORDER_STATUSES = ("sent", "acknowledged", "partially_received")


def _by_status(
    store: Store, registry: SpecRegistry, entity: str, statuses: tuple[str, ...]
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for status in statuses:
        rows.extend(list_all_records(store, registry, entity, filters={"status": status}))
    return rows


def open_orders(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Sent orders not yet fully received, soonest promised first."""
    rows: list[dict[str, object]] = []
    for order in _by_status(store, registry, "purchase-order", OPEN_ORDER_STATUSES):
        lines = order_lines(store, registry, row_int(order, "id"))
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
    for order in _by_status(store, registry, "purchase-order", committed):
        row = entry(row_int(order, "party_id"))
        row["orders"] = row_int(row, "orders") + 1
        row["ordered_cents"] = row_int(row, "ordered_cents") + row_int(order, "total_cents")
    live = ("received", "matched", "disputed", "approved", "paid")
    for invoice in _by_status(store, registry, "supplier-invoice", live):
        row = entry(row_int(invoice, "party_id"))
        row["invoices"] = row_int(row, "invoices") + 1
        row["invoiced_cents"] = row_int(row, "invoiced_cents") + row_int(invoice, "amount_cents")
    rows = list(grouped.values())
    for row in rows:
        row["invoiced_bp"] = ratio_bp(row_int(row, "invoiced_cents"), row_int(row, "ordered_cents"))
    rows.sort(key=lambda row: (-row_int(row, "ordered_cents"), row_int(row, "party_id")))
    return rows
