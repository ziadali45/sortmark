"""Stored payments and credit notes against open invoices.

Money received is allocated oldest first by ``allocations`` and
recorded here, one payment record per invoice reached. Credit
notes reduce an invoice balance up to what it owes.
"""

from __future__ import annotations

from sortmark.allocations import OpenInvoice, allocate_oldest_first
from sortmark.errors import ConflictError, NotFoundError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record

_OPEN_SQL = (
    "SELECT i.id AS invoice_id, i.issued_on AS issued_on, "
    "i.total_cents - COALESCE(p.paid, 0) - COALESCE(c.credited, 0) AS outstanding "
    "FROM invoices i "
    "LEFT JOIN (SELECT invoice_id, SUM(allocated_cents) AS paid FROM payments "
    "WHERE status != 'reversed' GROUP BY invoice_id) p ON p.invoice_id = i.id "
    "LEFT JOIN (SELECT invoice_id, SUM(applied_cents) AS credited FROM credit_notes "
    "WHERE status IN ('partially_applied', 'applied') GROUP BY invoice_id) c "
    "ON c.invoice_id = i.id "
)


def open_invoices(store: Store, party_id: int) -> list[OpenInvoice]:
    """Issued invoices still owing money, oldest first, from SQL."""
    rows = store.query(
        _OPEN_SQL + "WHERE i.party_id = ? AND i.status = 'issued' "
        "AND i.total_cents - COALESCE(p.paid, 0) - COALESCE(c.credited, 0) > 0 "
        "ORDER BY i.issued_on, i.id",
        (party_id,),
    )
    return [
        OpenInvoice(row_int(r, "invoice_id"), str(r["issued_on"]), row_int(r, "outstanding"))
        for r in rows
    ]


def invoice_outstanding(store: Store, invoice_id: int) -> int:
    row = store.query_one(_OPEN_SQL + "WHERE i.id = ?", (invoice_id,))
    if row is None:
        raise NotFoundError(f"invoice {invoice_id} not found")
    return row_int(row, "outstanding")


def allocate_payment(
    store: Store,
    registry: SpecRegistry,
    *,
    code_prefix: str,
    party_id: int,
    amount_cents: int,
    method: str = "bank_transfer",
    received_on: str,
    reference: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Record a payment allocated oldest-first across open invoices.

    One payment record per invoice reached (``<prefix>-<invoice id>``);
    cleared invoices move to paid; any remainder is kept as a
    received, unallocated payment so money is never lost.
    """
    if len(code_prefix) > 24:
        raise ValidationError("code_prefix must be at most 24 characters")
    records: list[dict[str, object]] = []
    unallocated: dict[str, object] | None = None
    with store.transaction():
        # Open balances are read under the write lock so two
        # allocations cannot both spend the same outstanding cents.
        result = allocate_oldest_first(amount_cents, open_invoices(store, party_id))
        for item in result.allocations:
            values: dict[str, object] = {
                "code": f"{code_prefix}-{item.invoice_id}",
                "party_id": party_id,
                "invoice_id": item.invoice_id,
                "amount_cents": item.allocated_cents,
                "allocated_cents": item.allocated_cents,
                "method": method,
                "received_on": received_on,
                "reference": reference,
            }
            payment = create_record(store, registry, "payment", values, actor=actor)
            records.append(
                transition_record(
                    store, registry, "payment", row_int(payment, "id"), "allocated", actor=actor
                )
            )
            if item.remaining_cents == 0:
                transition_record(store, registry, "invoice", item.invoice_id, "paid", actor=actor)
        if result.unallocated_cents > 0:
            values = {
                "code": f"{code_prefix}-UNALLOC",
                "party_id": party_id,
                "amount_cents": result.unallocated_cents,
                "method": method,
                "received_on": received_on,
                "reference": reference,
            }
            unallocated = create_record(store, registry, "payment", values, actor=actor)
    return {
        "allocations": records,
        "allocated_cents": result.allocated_cents,
        "unallocated_cents": result.unallocated_cents,
        "unallocated_payment": unallocated,
    }


def apply_credit_note(
    store: Store,
    registry: SpecRegistry,
    credit_note_id: int,
    invoice_id: int,
    amount_cents: int | None = None,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Apply a credit note to an invoice, up to both balances.

    No amount means the smaller of credit remaining and invoice
    outstanding; a fully covered invoice moves to paid.
    """
    with store.transaction():
        return _apply_credit_note_locked(
            store, registry, credit_note_id, invoice_id, amount_cents, actor=actor
        )


def _apply_credit_note_locked(
    store: Store,
    registry: SpecRegistry,
    credit_note_id: int,
    invoice_id: int,
    amount_cents: int | None,
    *,
    actor: str,
) -> dict[str, object]:
    """Credit-note application with balances read under the write lock."""
    note = get_record(store, registry, "credit-note", credit_note_id)
    invoice = get_record(store, registry, "invoice", invoice_id)
    if note["status"] not in ("issued", "partially_applied"):
        raise ConflictError(f"credit note {credit_note_id} is {note['status']}, not issued")
    if invoice["status"] != "issued":
        raise ConflictError(f"invoice {invoice_id} is {invoice['status']}, not issued")
    if row_int(note, "party_id") != row_int(invoice, "party_id"):
        raise ConflictError("credit note and invoice belong to different parties")
    credit_left = row_int(note, "amount_cents") - row_int(note, "applied_cents")
    owed = invoice_outstanding(store, invoice_id)
    amount = min(credit_left, owed) if amount_cents is None else amount_cents
    if amount <= 0:
        raise ValidationError("amount_cents must be positive")
    if amount > credit_left:
        raise ConflictError(f"amount {amount} exceeds credit remaining {credit_left}")
    if amount > owed:
        raise ConflictError(f"amount {amount} exceeds invoice outstanding {owed}")
    applied = row_int(note, "applied_cents") + amount
    target = "applied" if applied == row_int(note, "amount_cents") else "partially_applied"
    with store.transaction():
        update_record(
            store,
            registry,
            "credit-note",
            credit_note_id,
            {"applied_cents": applied, "invoice_id": invoice_id},
            actor=actor,
        )
        if target != note["status"]:
            transition_record(store, registry, "credit-note", credit_note_id, target, actor=actor)
        if amount == owed:
            transition_record(store, registry, "invoice", invoice_id, "paid", actor=actor)
    result = get_record(store, registry, "credit-note", credit_note_id)
    result["applied_now_cents"] = amount
    result["invoice_outstanding_cents"] = owed - amount
    return result
