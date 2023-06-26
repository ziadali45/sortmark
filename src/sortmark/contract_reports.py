"""Contract milestone settlement, periodic maintenance and reports.

Completing a milestone, applying an index-linked price review and
the expiry/renewal sweep are the periodic operations that keep a
live contract honest; each runs in one transaction through the
declared status transitions, with exact cents from
:mod:`sortmark.contracts` and :mod:`sortmark.money`. The reports
below aggregate in SQL and only divide in Python, so a reported
fulfilment rate or committed value reproduces from stored totals.
Committed volume counts lines that are pending, active or
fulfilled — a cancelled line is no longer a commitment.
"""

from __future__ import annotations

from sortmark.contracts import service_credit_cents
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import days_between, require_date

COMMITTED_LINE_STATUSES = "status IN ('pending', 'active', 'fulfilled')"


def complete_milestone(
    store: Store,
    registry: SpecRegistry,
    milestone_id: int,
    *,
    achieved_kg: int,
    completed_on: str,
    credit_code: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Settle a pending milestone against what was actually delivered.

    Met only when the target volume arrived by the due date. A
    short or late milestone is ``missed`` and earns a service
    credit (see :func:`sortmark.contracts.service_credit_cents`)
    priced at the line price when tied to a line, else the
    contract price; the credit is created ``accrued`` in the same
    transaction and needs ``credit_code``. Achieved kilograms are
    added to the tied line's delivered total.
    """
    if isinstance(achieved_kg, bool) or not isinstance(achieved_kg, int) or achieved_kg < 0:
        raise ValidationError("achieved_kg must be a non-negative integer")
    require_date("completed_on", completed_on)
    milestone = get_record(store, registry, "contract-milestone", milestone_id)
    if str(milestone["status"]) != "pending":
        raise ConflictError(f"milestone {milestone['code']} is {milestone['status']}, not pending")
    contract = get_record(store, registry, "contract", row_int(milestone, "contract_id"))
    line = None
    price = row_int(contract, "price_cents_per_tonne")
    if milestone["line_id"] is not None:
        line = get_record(store, registry, "contract-line", row_int(milestone, "line_id"))
        price = row_int(line, "price_cents_per_tonne")
    days_late = max(0, days_between("due_on", milestone["due_on"], "completed_on", completed_on))
    credit = service_credit_cents(
        target_kg=row_int(milestone, "target_kg"),
        achieved_kg=achieved_kg,
        price_cents_per_tonne=price,
        credit_rate_bp=row_int(milestone, "credit_rate_bp"),
        days_late=days_late,
        late_rate_bp_per_day=row_int(milestone, "late_rate_bp_per_day"),
    )
    met = achieved_kg >= row_int(milestone, "target_kg") and days_late == 0
    if credit.amount_cents > 0 and not credit_code:
        raise ValidationError("a missed milestone earning credit needs credit_code")
    with store.transaction():
        update_record(
            store,
            registry,
            "contract-milestone",
            milestone_id,
            {"achieved_kg": achieved_kg, "completed_on": completed_on},
            actor=actor,
        )
        settled = transition_record(
            store,
            registry,
            "contract-milestone",
            milestone_id,
            "met" if met else "missed",
            actor=actor,
        )
        if line is not None and achieved_kg > 0:
            update_record(
                store,
                registry,
                "contract-line",
                row_int(line, "id"),
                {"delivered_kg": row_int(line, "delivered_kg") + achieved_kg},
                actor=actor,
            )
        credit_row = None
        if credit.amount_cents > 0:
            credit_row = create_record(
                store,
                registry,
                "service-credit",
                {
                    "code": credit_code,
                    "contract_id": row_int(contract, "id"),
                    "milestone_id": milestone_id,
                    "kind": credit.kind,
                    "basis_cents": credit.milestone_value_cents,
                    "rate_bp": row_int(milestone, "credit_rate_bp"),
                    "amount_cents": credit.amount_cents,
                    "issued_on": completed_on,
                },
                actor=actor,
            )
    return {"milestone": settled, "credit": credit_row, "days_late": days_late}
