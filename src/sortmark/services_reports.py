"""Site services registers, sweep and reports.

The key register and uniform stock operations live here with the
overdue sweep and the read models, keeping :mod:`sortmark.services`
to schedule generation and visit/patrol/inspection scoring. Every
register movement is one transaction: a loan counts a copy out, a
return counts it back, a lost copy drops the total, and uniform
issues and returns move the stock balance by exactly the garments
moved. Reports are exact integer aggregates — counts, floored or
half-up basis points, and credit cents — never estimates.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.services import days_overdue, inspection_grade, mark_visit_missed
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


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


def uniform_balance(stock_on_hand: int, outstanding: int) -> int:
    """Garments accounted for: on the shelf plus out on issue."""
    _require_non_negative("stock_on_hand", stock_on_hand)
    _require_non_negative("outstanding", outstanding)
    return stock_on_hand + outstanding


def issue_uniform(
    store: Store,
    registry: SpecRegistry,
    item_id: int,
    *,
    code: str,
    holder_name: str,
    quantity: int,
    issued_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue garments from stock, decrementing the balance atomically.

    The item must be active and hold at least ``quantity`` on hand;
    the issue record and the stock decrement are one transaction, so
    an over-issue leaves both untouched.
    """
    require_date("issued_on", issued_on)
    _require_positive("quantity", quantity)
    with store.transaction():
        return _issue_uniform_locked(
            store,
            registry,
            item_id,
            code=code,
            holder_name=holder_name,
            quantity=quantity,
            issued_on=issued_on,
            actor=actor,
        )


def _issue_uniform_locked(
    store: Store,
    registry: SpecRegistry,
    item_id: int,
    *,
    code: str,
    holder_name: str,
    quantity: int,
    issued_on: str,
    actor: str,
) -> dict[str, object]:
    """Uniform issue with the stock check under the write lock."""
    item = get_record(store, registry, "uniform-item", item_id)
    if str(item["status"]) != "active":
        raise ConflictError(f"uniform item {item['code']} is {item['status']}, not active")
    if quantity > row_int(item, "stock_on_hand"):
        raise ConflictError(
            f"uniform item {item['code']} holds {item['stock_on_hand']}, cannot issue {quantity}"
        )
    with store.transaction():
        issue = create_record(
            store,
            registry,
            "uniform-issue",
            {
                "code": code,
                "item_id": item_id,
                "holder_name": holder_name,
                "quantity": quantity,
                "issued_on": issued_on,
            },
            actor=actor,
        )
        update_record(
            store,
            registry,
            "uniform-item",
            item_id,
            {"stock_on_hand": row_int(item, "stock_on_hand") - quantity},
            actor=actor,
        )
    return issue


def return_uniform(
    store: Store,
    registry: SpecRegistry,
    issue_id: int,
    *,
    quantity: int,
    returned_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Return garments to stock; partial returns keep the issue open.

    Returned quantity accumulates against the issued quantity and
    can never exceed it. Stock rises by exactly the returned count,
    and the issue moves to ``partially_returned`` or ``returned``
    in the same transaction.
    """
    require_date("returned_on", returned_on)
    _require_positive("quantity", quantity)
    issue = get_record(store, registry, "uniform-issue", issue_id)
    if str(issue["status"]) not in ("issued", "partially_returned"):
        raise ConflictError(f"uniform issue {issue['code']} is {issue['status']}, not open")
    if returned_on < str(issue["issued_on"]):
        raise ValidationError("returned_on must not be before issued_on")
    returned = row_int(issue, "returned_quantity") + quantity
    if returned > row_int(issue, "quantity"):
        raise ValidationError(
            f"return of {quantity} exceeds outstanding "
            f"{row_int(issue, 'quantity') - row_int(issue, 'returned_quantity')} "
            f"on issue {issue['code']}"
        )
    item = get_record(store, registry, "uniform-item", row_int(issue, "item_id"))
    target = "returned" if returned == row_int(issue, "quantity") else "partially_returned"
    with store.transaction():
        update_record(
            store,
            registry,
            "uniform-issue",
            issue_id,
            {"returned_quantity": returned, "returned_on": returned_on},
            actor=actor,
        )
        update_record(
            store,
            registry,
            "uniform-item",
            row_int(item, "id"),
            {"stock_on_hand": row_int(item, "stock_on_hand") + quantity},
            actor=actor,
        )
        if str(issue["status"]) == target:
            return get_record(store, registry, "uniform-issue", issue_id)
        return transition_record(store, registry, "uniform-issue", issue_id, target, actor=actor)


def _all(
    store: Store, registry: SpecRegistry, entity: str, status: str | None = None
) -> list[dict[str, object]]:
    # Status filtering happens in SQL, not by scanning the whole
    # table in Python and discarding most of it.
    filters: dict[str, object] | None = {"status": status} if status is not None else None
    return list_all_records(store, registry, entity, filters=filters)


def sweep_services(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Mark every visit past due plus grace as missed, with credits.

    One transaction over all scheduled visits: each chargeable visit
    moves to ``missed`` carrying its exact credit, and the sweep
    reports how many were marked and the total credit cents earned.
    Visits inside grace are left scheduled.
    """
    require_date("on_date", on_date)
    schedules = {row_int(row, "id"): row for row in _all(store, registry, "service-schedule")}
    marked: list[dict[str, object]] = []
    with store.transaction():
        for visit in _all(store, registry, "service-visit", "scheduled"):
            schedule = schedules[row_int(visit, "schedule_id")]
            overdue = days_overdue(str(visit["due_on"]), on_date)
            if overdue <= row_int(schedule, "grace_days"):
                continue
            marked.append(
                mark_visit_missed(
                    store, registry, row_int(visit, "id"), on_date=on_date, actor=actor
                )
            )
    return {
        "on_date": on_date,
        "missed": len(marked),
        "credit_cents": sum(row_int(visit, "credit_cents") for visit in marked),
        "visits": marked,
    }


def overdue_visits(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Scheduled visits past due on a date, with exact days overdue."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    for visit in _all(store, registry, "service-visit", "scheduled"):
        overdue = days_overdue(str(visit["due_on"]), on_date)
        if overdue > 0:
            rows.append({**visit, "days_overdue": overdue})
    rows.sort(key=lambda row: (-row_int(row, "days_overdue"), row_int(row, "id")))
    return rows


def overdue_key_loans(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Key copies still out past their due-back date, most overdue first."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    for loan in _all(store, registry, "key-loan", "out"):
        overdue = days_overdue(str(loan["due_back_on"]), on_date)
        if overdue > 0:
            rows.append({**loan, "days_overdue": overdue})
    rows.sort(key=lambda row: (-row_int(row, "days_overdue"), row_int(row, "id")))
    return rows


def schedule_performance(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Per-schedule visit outcomes: counts, mean score, credit total.

    Completion rate is completed over settled (completed plus
    missed) visits, floored in basis points; mean score over
    completed visits rounds half-up once. Waived and cancelled
    visits settle nothing and count in neither rate.
    """
    by_schedule: dict[int, list[dict[str, object]]] = {}
    for visit in _all(store, registry, "service-visit"):
        by_schedule.setdefault(row_int(visit, "schedule_id"), []).append(visit)
    rows: list[dict[str, object]] = []
    for schedule in _all(store, registry, "service-schedule"):
        own = by_schedule.get(row_int(schedule, "id"), [])
        completed = [v for v in own if str(v["status"]) == "completed"]
        missed = [v for v in own if str(v["status"]) == "missed"]
        settled = len(completed) + len(missed)
        rows.append(
            {
                "schedule_id": row_int(schedule, "id"),
                "code": str(schedule["code"]),
                "kind": str(schedule["kind"]),
                "party_id": schedule["party_id"],
                "scheduled": sum(1 for v in own if str(v["status"]) == "scheduled"),
                "completed": len(completed),
                "missed": len(missed),
                "completion_bp": ratio_bp(len(completed), settled),
                "mean_score_bp": (
                    div_half_up(sum(row_int(v, "score_bp") for v in completed), len(completed))
                    if completed
                    else 0
                ),
                "credit_cents": sum(row_int(v, "credit_cents") for v in missed),
                "collected_kg": sum(row_int(v, "collected_kg") for v in completed),
            }
        )
    return rows


def service_credit_totals(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Missed-visit credits grouped by contractor party, largest first.

    Schedules run by site staff group under a NULL party, so internal
    misses stay visible instead of vanishing from the credit report.
    """
    schedules = {row_int(row, "id"): row for row in _all(store, registry, "service-schedule")}
    grouped: dict[object, dict[str, object]] = {}
    for visit in _all(store, registry, "service-visit", "missed"):
        party_id = schedules[row_int(visit, "schedule_id")]["party_id"]
        entry = grouped.setdefault(
            party_id, {"party_id": party_id, "missed_visits": 0, "credit_cents": 0}
        )
        entry["missed_visits"] = row_int(entry, "missed_visits") + 1
        entry["credit_cents"] = row_int(entry, "credit_cents") + row_int(visit, "credit_cents")
    rows = list(grouped.values())
    rows.sort(key=lambda row: (-row_int(row, "credit_cents"), str(row["party_id"])))
    return rows


def patrol_coverage_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Completed patrol coverage per facility, checkpoint-weighted.

    Coverage is total checkpoints hit over total checkpoints on
    completed patrols, floored in basis points — a long route counts
    for more than a short one, unlike a mean of patrol scores.
    """
    grouped: dict[int, dict[str, object]] = {}
    for patrol in _all(store, registry, "security-patrol", "completed"):
        facility_id = row_int(patrol, "facility_id")
        entry = grouped.setdefault(
            facility_id,
            {"facility_id": facility_id, "patrols": 0, "hit": 0, "total": 0},
        )
        entry["patrols"] = row_int(entry, "patrols") + 1
        entry["hit"] = row_int(entry, "hit") + row_int(patrol, "checkpoints_hit")
        entry["total"] = row_int(entry, "total") + row_int(patrol, "checkpoints_total")
    rows: list[dict[str, object]] = []
    for facility_id in sorted(grouped):
        entry = grouped[facility_id]
        rows.append(
            {
                "facility_id": facility_id,
                "patrols": row_int(entry, "patrols"),
                "checkpoints_hit": row_int(entry, "hit"),
                "checkpoints_total": row_int(entry, "total"),
                "coverage_bp": ratio_bp(row_int(entry, "hit"), row_int(entry, "total")),
            }
        )
    return rows


def uniform_balances(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Stock balance per uniform item: on hand, outstanding, accounted.

    Outstanding is issued minus returned over open issues; written
    off garments leave the accounted total. ``low_stock`` flags
    active items at or below their reorder level, and the shelf
    value is stock on hand at unit cost in exact cents.
    """
    outstanding_by_item: dict[int, int] = {}
    for status in ("issued", "partially_returned"):
        for issue in _all(store, registry, "uniform-issue", status):
            item_id = row_int(issue, "item_id")
            outstanding_by_item[item_id] = outstanding_by_item.get(item_id, 0) + (
                row_int(issue, "quantity") - row_int(issue, "returned_quantity")
            )
    rows: list[dict[str, object]] = []
    for item in _all(store, registry, "uniform-item"):
        outstanding = outstanding_by_item.get(row_int(item, "id"), 0)
        stock = row_int(item, "stock_on_hand")
        rows.append(
            {
                "item_id": row_int(item, "id"),
                "code": str(item["code"]),
                "garment": str(item["garment"]),
                "size": str(item["size"]),
                "stock_on_hand": stock,
                "outstanding": outstanding,
                "accounted": uniform_balance(stock, outstanding),
                "low_stock": str(item["status"]) == "active"
                and stock <= row_int(item, "reorder_level"),
                "shelf_value_cents": stock * row_int(item, "unit_cost_cents"),
            }
        )
    return rows


def inspection_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Completed inspections with their letter grades, worst first."""
    rows: list[dict[str, object]] = []
    for inspection in _all(store, registry, "facility-inspection", "completed"):
        rows.append(
            {
                "inspection_id": row_int(inspection, "id"),
                "code": str(inspection["code"]),
                "facility_id": row_int(inspection, "facility_id"),
                "area": str(inspection["area"]),
                "score_bp": row_int(inspection, "score_bp"),
                "grade": inspection_grade(row_int(inspection, "score_bp")),
            }
        )
    rows.sort(key=lambda row: (row_int(row, "score_bp"), row_int(row, "inspection_id")))
    return rows
