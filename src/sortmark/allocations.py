"""Pure payment allocation and receivables ageing logic.

Money received is allocated to open invoices oldest first; a part
payment leaves the remainder outstanding. Ageing buckets group
outstanding cents by how far past terms they are. Nothing here
touches the store: ``payments`` supplies the open invoices.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError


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
