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

from sortmark.errors import ConflictError, ValidationError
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
