"""Site key register: loans, returns and lost copies.

Every register movement is one transaction: a loan counts a
copy out, a return counts it back, and a lost copy drops
the total, so copies out never exceed copies total.
Uniforms, the overdue sweep and reports live in
:mod:`sortmark.services_reports`, which re-exports these
operations.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def loan_key(
    store: Store,
    registry: SpecRegistry,
    key_id: int,
    *,
    code: str,
    holder_name: str,
    loaned_on: str,
    due_back_on: str,
    party_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Loan one copy of a site key, counting it out atomically.

    The key must be active with a copy on the hook: copies out can
    never exceed copies total. The due-back date cannot precede the
    loan date. Creating the loan and incrementing copies out are one
    transaction, so a refused loan leaves the register unchanged.
    """
    require_date("loaned_on", loaned_on)
    require_date("due_back_on", due_back_on)
    if due_back_on < loaned_on:
        raise ValidationError("due_back_on must not be before loaned_on")
    with store.transaction():
        return _loan_key_locked(
            store,
            registry,
            key_id,
            code=code,
            holder_name=holder_name,
            loaned_on=loaned_on,
            due_back_on=due_back_on,
            party_id=party_id,
            actor=actor,
        )


def _loan_key_locked(
    store: Store,
    registry: SpecRegistry,
    key_id: int,
    *,
    code: str,
    holder_name: str,
    loaned_on: str,
    due_back_on: str,
    party_id: int | None,
    actor: str,
) -> dict[str, object]:
    """Key loan with the copies-out check under the write lock."""
    key = get_record(store, registry, "site-key", key_id)
    if str(key["status"]) != "active":
        raise ConflictError(f"site key {key['code']} is {key['status']}, not active")
    if row_int(key, "copies_out") >= row_int(key, "copies_total"):
        raise ConflictError(f"site key {key['code']} has no copy on the hook")
    values: dict[str, object] = {
        "code": code,
        "key_id": key_id,
        "holder_name": holder_name,
        "loaned_on": loaned_on,
        "due_back_on": due_back_on,
    }
    if party_id is not None:
        values["party_id"] = party_id
    with store.transaction():
        loan = create_record(store, registry, "key-loan", values, actor=actor)
        update_record(
            store,
            registry,
            "site-key",
            key_id,
            {"copies_out": row_int(key, "copies_out") + 1},
            actor=actor,
        )
    return loan


def return_key(
    store: Store,
    registry: SpecRegistry,
    loan_id: int,
    *,
    returned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Return a loaned key copy to the hook, decrementing copies out."""
    require_date("returned_on", returned_on)
    loan = get_record(store, registry, "key-loan", loan_id)
    if str(loan["status"]) != "out":
        raise ConflictError(f"key loan {loan['code']} is {loan['status']}, not out")
    if returned_on < str(loan["loaned_on"]):
        raise ValidationError("returned_on must not be before loaned_on")
    key = get_record(store, registry, "site-key", row_int(loan, "key_id"))
    with store.transaction():
        update_record(
            store, registry, "key-loan", loan_id, {"returned_on": returned_on}, actor=actor
        )
        update_record(
            store,
            registry,
            "site-key",
            row_int(key, "id"),
            {"copies_out": max(0, row_int(key, "copies_out") - 1)},
            actor=actor,
        )
        return transition_record(store, registry, "key-loan", loan_id, "returned", actor=actor)


def report_key_lost(
    store: Store, registry: SpecRegistry, loan_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Write off a loaned copy as lost: total and out both drop by one."""
    loan = get_record(store, registry, "key-loan", loan_id)
    if str(loan["status"]) != "out":
        raise ConflictError(f"key loan {loan['code']} is {loan['status']}, not out")
    key = get_record(store, registry, "site-key", row_int(loan, "key_id"))
    with store.transaction():
        update_record(
            store,
            registry,
            "site-key",
            row_int(key, "id"),
            {
                "copies_total": max(0, row_int(key, "copies_total") - 1),
                "copies_out": max(0, row_int(key, "copies_out") - 1),
            },
            actor=actor,
        )
        return transition_record(store, registry, "key-loan", loan_id, "lost", actor=actor)
