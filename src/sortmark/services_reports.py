"""Site services uniform stock, sweep and reports.

Uniform stock operations live here with the overdue sweep and
the read models, keeping :mod:`sortmark.services` to schedule
generation and visit/patrol/inspection scoring. The key
register lives in :mod:`sortmark.services_keys` and is
re-exported here. Every uniform movement is one transaction:
issues and returns move the stock balance by exactly the
garments moved. Reports are exact integer aggregates — counts,
floored or half-up basis points, and credit cents — never
estimates.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_positive as _require_positive
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.services import days_overdue, mark_visit_missed
from sortmark.services_keys import loan_key as loan_key
from sortmark.services_keys import report_key_lost as report_key_lost
from sortmark.services_keys import return_key as return_key
from sortmark.services_summaries import inspection_summary as inspection_summary
from sortmark.services_summaries import patrol_coverage_summary as patrol_coverage_summary
from sortmark.services_summaries import service_credit_totals as service_credit_totals
from sortmark.services_summaries import uniform_balance as uniform_balance
from sortmark.services_summaries import uniform_balances as uniform_balances
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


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
    return store.query(
        "SELECT *, CAST(julianday(?) - julianday(due_on) AS INTEGER) "
        "AS days_overdue FROM service_visits "
        "WHERE status = 'scheduled' AND due_on < ? "
        "ORDER BY days_overdue DESC, id",
        (on_date, on_date),
    )


def overdue_key_loans(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Key copies still out past their due-back date, most overdue first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT *, CAST(julianday(?) - julianday(due_back_on) AS INTEGER) "
        "AS days_overdue FROM key_loans "
        "WHERE status = 'out' AND due_back_on < ? "
        "ORDER BY days_overdue DESC, id",
        (on_date, on_date),
    )


def schedule_performance(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Per-schedule visit outcomes: counts, mean score, credit total.

    Completion rate is completed over settled (completed plus
    missed) visits, floored in basis points; mean score over
    completed visits rounds half-up once. Waived and cancelled
    visits settle nothing and count in neither rate.
    """
    rows = store.query(
        "SELECT s.id AS schedule_id, s.code, s.kind, s.party_id, "
        "COALESCE(SUM(CASE WHEN v.status = 'scheduled' THEN 1 ELSE 0 END), 0) "
        "AS scheduled, "
        "COALESCE(SUM(CASE WHEN v.status = 'completed' THEN 1 ELSE 0 END), 0) "
        "AS completed, "
        "COALESCE(SUM(CASE WHEN v.status = 'missed' THEN 1 ELSE 0 END), 0) "
        "AS missed, "
        "COALESCE(SUM(CASE WHEN v.status = 'completed' THEN v.score_bp ELSE 0 END), 0) "
        "AS score_total, "
        "COALESCE(SUM(CASE WHEN v.status = 'missed' THEN v.credit_cents ELSE 0 END), 0) "
        "AS credit_cents, "
        "COALESCE(SUM(CASE WHEN v.status = 'completed' THEN v.collected_kg ELSE 0 END), 0) "
        "AS collected_kg "
        "FROM service_schedules s "
        "LEFT JOIN service_visits v ON v.schedule_id = s.id "
        "GROUP BY s.id ORDER BY s.id"
    )
    result: list[dict[str, object]] = []
    for row in rows:
        completed = row_int(row, "completed")
        settled = completed + row_int(row, "missed")
        result.append(
            {
                "schedule_id": row_int(row, "schedule_id"),
                "code": str(row["code"]),
                "kind": str(row["kind"]),
                "party_id": row["party_id"],
                "scheduled": row_int(row, "scheduled"),
                "completed": completed,
                "missed": row_int(row, "missed"),
                "completion_bp": ratio_bp(completed, settled),
                "mean_score_bp": (
                    div_half_up(row_int(row, "score_total"), completed) if completed else 0
                ),
                "credit_cents": row_int(row, "credit_cents"),
                "collected_kg": row_int(row, "collected_kg"),
            }
        )
    return result
