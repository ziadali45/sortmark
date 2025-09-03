"""Finance accruals: reversal entries and net position."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def reverse_accrual(
    store: Store,
    registry: SpecRegistry,
    accrual_id: int,
    *,
    reversal_code: str,
    reversed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Reverse a posted accrual with an equal opposite entry.

    One transaction: the reversal entry is created posted for the
    same amount, kind, centre and line, pointing back through
    ``reversal_of_id``; the original records ``reversed_on`` and
    moves to ``reversed``. A reversal entry cannot itself be
    reversed, and a duplicate reversal code rolls everything
    back, leaving the original posted.
    """
    require_date("reversed_on", reversed_on)
    accrual = get_record(store, registry, "accrual", accrual_id)
    if str(accrual["status"]) != "posted":
        raise ConflictError(f"accrual {accrual['code']} is {accrual['status']}, not posted")
    if accrual["reversal_of_id"] is not None:
        raise ConflictError(f"accrual {accrual['code']} is itself a reversal entry")
    if reversed_on < str(accrual["accrued_on"]):
        raise ValidationError("reversed_on must not be before accrued_on")
    values: dict[str, object] = {
        "code": reversal_code,
        "cost_centre_id": row_int(accrual, "cost_centre_id"),
        "kind": str(accrual["kind"]),
        "description": f"Reversal of {accrual['code']}",
        "amount_cents": row_int(accrual, "amount_cents"),
        "accrued_on": reversed_on,
        "reversal_of_id": accrual_id,
    }
    if accrual["budget_line_id"] is not None:
        values["budget_line_id"] = row_int(accrual, "budget_line_id")
    with store.transaction():
        reversal = create_record(store, registry, "accrual", values, actor=actor)
        update_record(
            store, registry, "accrual", accrual_id, {"reversed_on": reversed_on}, actor=actor
        )
        original = transition_record(
            store, registry, "accrual", accrual_id, "reversed", actor=actor
        )
    return {"accrual": original, "reversal": reversal}


def net_accrual_cents(rows: list[dict[str, object]]) -> int:
    """Net accrual: originals add (reversed ones included, cancelled
    by their reversal entry), reversal entries subtract, void excluded."""
    total = 0
    for row in rows:
        if str(row["status"]) == "void":
            continue
        if row["reversal_of_id"] is None:
            total += row_int(row, "amount_cents")
        else:
            total -= row_int(row, "amount_cents")
    return total
