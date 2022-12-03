"""Payment allocation, receivables ageing and credit notes.

Money received from a party is allocated to their open invoices
oldest first, so the longest-standing debt clears before newer
invoices; a part payment leaves the remainder outstanding on the
invoice it reached. Credit notes reduce what an invoice still owes
in the same way, but only up to the outstanding balance. Ageing
buckets group outstanding cents by how far past terms they are,
which is the number a credit controller actually chases.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sortmark.errors import ConflictError, NotFoundError, ValidationError
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

AGEING_BUCKETS = ("current", "1_30", "31_60", "61_90", "over_90")


@dataclass(frozen=True)
class OpenInvoice:
    invoice_id: int
    issued_on: str
    outstanding_cents: int


@dataclass(frozen=True)
class Allocation:
    invoice_id: int
    allocated_cents: int
    remaining_cents: int


@dataclass(frozen=True)
class AllocationResult:
    allocations: tuple[Allocation, ...]
    unallocated_cents: int

    @property
    def allocated_cents(self) -> int:
        return sum(item.allocated_cents for item in self.allocations)


def outstanding_cents(total_cents: int, paid_cents: int, credited_cents: int = 0) -> int:
    """What an invoice still owes; overpayment is an error, not credit."""
    for name, value in (
        ("total_cents", total_cents),
        ("paid_cents", paid_cents),
        ("credited_cents", credited_cents),
    ):
        if value < 0:
            raise ValidationError(f"{name} must be non-negative")
    outstanding = total_cents - paid_cents - credited_cents
    if outstanding < 0:
        raise ConflictError(
            f"paid {paid_cents} and credited {credited_cents} exceed total {total_cents}"
        )
    return outstanding


def allocate_oldest_first(amount_cents: int, invoices: list[OpenInvoice]) -> AllocationResult:
    """Allocate a payment across invoices, oldest issued first.

    Ties break by invoice id so allocation is deterministic. Zero
    or negative outstanding balances are skipped; whatever cannot
    be placed comes back as unallocated rather than vanishing.
    """
    if amount_cents <= 0:
        raise ValidationError("amount_cents must be positive")
    ordered = sorted(invoices, key=lambda inv: (inv.issued_on, inv.invoice_id))
    remaining = amount_cents
    allocations: list[Allocation] = []
    for invoice in ordered:
        if remaining == 0:
            break
        if invoice.outstanding_cents <= 0:
            continue
        placed = min(remaining, invoice.outstanding_cents)
        allocations.append(
            Allocation(
                invoice_id=invoice.invoice_id,
                allocated_cents=placed,
                remaining_cents=invoice.outstanding_cents - placed,
            )
        )
        remaining -= placed
    return AllocationResult(allocations=tuple(allocations), unallocated_cents=remaining)


def due_date(issued_on: str, terms_days: int = 30) -> str:
    if terms_days < 0:
        raise ValidationError("terms_days must be non-negative")
    issued = date.fromisoformat(require_date("issued_on", issued_on))
    return (issued + timedelta(days=terms_days)).isoformat()


def days_overdue(issued_on: str, as_of: str, terms_days: int = 30) -> int:
    """Days past terms; zero or negative while still within terms."""
    due = date.fromisoformat(due_date(issued_on, terms_days))
    current = date.fromisoformat(require_date("as_of", as_of))
    return (current - due).days


def ageing_bucket(days: int) -> str:
    if days <= 0:
        return "current"
    if days <= 30:
        return "1_30"
    if days <= 60:
        return "31_60"
    if days <= 90:
        return "61_90"
    return "over_90"


def ageing_buckets(
    invoices: list[OpenInvoice], *, as_of: str, terms_days: int = 30
) -> dict[str, int]:
    """Outstanding cents per ageing bucket; every bucket present."""
    buckets = dict.fromkeys(AGEING_BUCKETS, 0)
    for invoice in invoices:
        if invoice.outstanding_cents <= 0:
            continue
        bucket = ageing_bucket(days_overdue(invoice.issued_on, as_of, terms_days))
        buckets[bucket] += invoice.outstanding_cents
    return buckets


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
        OpenInvoice(
            invoice_id=int(str(row["invoice_id"])),
            issued_on=str(row["issued_on"]),
            outstanding_cents=int(str(row["outstanding"])),
        )
        for row in rows
    ]


def invoice_outstanding(store: Store, invoice_id: int) -> int:
    row = store.query_one(_OPEN_SQL + "WHERE i.id = ?", (invoice_id,))
    if row is None:
        raise NotFoundError(f"invoice {invoice_id} not found")
    return int(str(row["outstanding"]))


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

    One payment record is written per invoice reached (code
    ``<prefix>-<invoice id>``), fully cleared invoices move to
    paid, and any remainder is kept as a received, unallocated
    payment so the money is never lost from the ledger.
    """
    if len(code_prefix) > 24:
        raise ValidationError("code_prefix must be at most 24 characters")
    result = allocate_oldest_first(amount_cents, open_invoices(store, party_id))
    records: list[dict[str, object]] = []
    for item in result.allocations:
        records.append(
            create_record(
                store,
                registry,
                "payment",
                {
                    "code": f"{code_prefix}-{item.invoice_id}",
                    "party_id": party_id,
                    "invoice_id": item.invoice_id,
                    "amount_cents": item.allocated_cents,
                    "allocated_cents": item.allocated_cents,
                    "method": method,
                    "received_on": received_on,
                    "reference": reference,
                    "status": "allocated",
                },
                actor=actor,
            )
        )
        if item.remaining_cents == 0:
            transition_record(store, registry, "invoice", item.invoice_id, "paid", actor=actor)
    unallocated: dict[str, object] | None = None
    if result.unallocated_cents > 0:
        unallocated = create_record(
            store,
            registry,
            "payment",
            {
                "code": f"{code_prefix}-UNALLOC",
                "party_id": party_id,
                "amount_cents": result.unallocated_cents,
                "method": method,
                "received_on": received_on,
                "reference": reference,
            },
            actor=actor,
        )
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

    With no amount, applies the smaller of the credit remaining
    and the invoice outstanding. The note moves to partially_applied
    or applied, and a fully covered invoice moves to paid.
    """
    note = get_record(store, registry, "credit-note", credit_note_id)
    invoice = get_record(store, registry, "invoice", invoice_id)
    if note["status"] not in ("issued", "partially_applied"):
        raise ConflictError(f"credit note {credit_note_id} is {note['status']}, not issued")
    if invoice["status"] != "issued":
        raise ConflictError(f"invoice {invoice_id} is {invoice['status']}, not issued")
    if int(str(note["party_id"])) != int(str(invoice["party_id"])):
        raise ConflictError("credit note and invoice belong to different parties")
    credit_left = int(str(note["amount_cents"])) - int(str(note["applied_cents"]))
    owed = invoice_outstanding(store, invoice_id)
    amount = min(credit_left, owed) if amount_cents is None else amount_cents
    if amount <= 0:
        raise ValidationError("amount_cents must be positive")
    if amount > credit_left:
        raise ConflictError(f"amount {amount} exceeds credit remaining {credit_left}")
    if amount > owed:
        raise ConflictError(f"amount {amount} exceeds invoice outstanding {owed}")
    applied = int(str(note["applied_cents"])) + amount
    update_record(
        store,
        registry,
        "credit-note",
        credit_note_id,
        {"applied_cents": applied, "invoice_id": invoice_id},
        actor=actor,
    )
    target = "applied" if applied == int(str(note["amount_cents"])) else "partially_applied"
    if target != note["status"]:
        transition_record(store, registry, "credit-note", credit_note_id, target, actor=actor)
    if amount == owed:
        transition_record(store, registry, "invoice", invoice_id, "paid", actor=actor)
    result = get_record(store, registry, "credit-note", credit_note_id)
    result["applied_now_cents"] = amount
    result["invoice_outstanding_cents"] = owed - amount
    return result
