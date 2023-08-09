"""Energy periodic operations and reports.

Allocating a bill, recording a demand event, retiring renewable
certificates, posting a carbon entry and sweeping expired
certificates are the periodic operations; each runs in one
transaction through the declared transitions with exact figures
from :mod:`sortmark.energy`. Reports aggregate in SQL and only
divide in Python, so a reported share or intensity reproduces
from stored totals. Void and waived records never count.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.energy import allocate_largest_remainder, share_bp_of_weights
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_text


def approve_bill(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Approve a reconciled bill for payment."""
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) != "reconciled":
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not reconciled")
    with store.transaction():
        return transition_record(store, registry, "utility-bill", bill_id, "approved",
                                 actor=actor)


def pay_bill(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Mark an approved bill paid; disputed bills never pay."""
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) != "approved":
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not approved")
    with store.transaction():
        return transition_record(store, registry, "utility-bill", bill_id, "paid",
                                 actor=actor)


@dataclass(frozen=True)
class AllocationShare:
    """One cost centre's weight in a bill allocation."""

    code: str
    cost_centre: str
    weight: int
    line_id: int | None = None


def allocate_bill(
    store: Store,
    registry: SpecRegistry,
    bill_id: int,
    shares: tuple[AllocationShare, ...],
    *,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Split a reconciled/approved bill across cost centres.

    Billed cents and metered kWh split by weight with the
    largest-remainder method, so both sum exactly to the bill;
    share bp likewise sums to 10000. Allocations are created and
    posted in one transaction: a duplicate code or bad line
    rolls every allocation back. A bill with live allocations
    cannot be allocated again.
    """
    if not shares:
        raise ValidationError("shares must not be empty")
    centres = [require_text("cost_centre", share.cost_centre) for share in shares]
    if len(set(centres)) != len(centres):
        raise ValidationError("cost_centre values must be distinct")
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) not in ("reconciled", "approved"):
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not allocatable")
    existing = list_records(store, registry, "energy-allocation", limit=1000,
                            filters={"bill_id": bill_id})
    if any(str(row["status"]) != "void" for row in existing):
        raise ConflictError(f"bill {bill['code']} already has allocations")
    weights = tuple(share.weight for share in shares)
    cents = allocate_largest_remainder(row_int(bill, "billed_cents"), weights)
    kwh = allocate_largest_remainder(row_int(bill, "metered_kwh"), weights)
    share_bp = share_bp_of_weights(weights)
    posted: list[dict[str, object]] = []
    with store.transaction():
        for share, centre, cent, kilo, bp in zip(
            shares, centres, cents, kwh, share_bp, strict=True
        ):
            values: dict[str, object] = {
                "code": share.code, "bill_id": bill_id, "cost_centre": centre,
                "weight": share.weight, "share_bp": bp,
                "allocated_kwh": kilo, "allocated_cents": cent,
            }
            if share.line_id is not None:
                values["line_id"] = share.line_id
            created = create_record(store, registry, "energy-allocation", values,
                                    actor=actor)
            posted.append(transition_record(store, registry, "energy-allocation",
                                            row_int(created, "id"), "posted",
                                            actor=actor))
    return posted
