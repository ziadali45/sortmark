"""Maintenance escalation: overdue work orders and schedules."""

from __future__ import annotations

from sortmark.maintenance_rules import (
    escalated_priority,
    priority_rank,
    schedule_due,
    work_order_days_overdue,
)
from sortmark.records import row_int as _row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record
from sortmark.validation import require_date


def escalate_overdue_work_orders(
    store: Store,
    registry: SpecRegistry,
    *,
    on_date: str,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Raise priority on open work past its due date, in one batch.

    Returns one row per order actually raised; orders already at
    their escalated priority are left alone, so a second run on
    the same date returns an empty list.
    """
    require_date("on_date", on_date)
    orders = store.query(
        "SELECT * FROM work_orders WHERE status IN ('open', 'in_progress', 'on_hold') "
        "AND due_on != '' AND due_on < date(?) ORDER BY due_on, code",
        (on_date,),
    )
    raised: list[dict[str, object]] = []
    with store.transaction():
        for order in orders:
            target = escalated_priority(str(order["priority"]), str(order["due_on"]), on_date)
            if priority_rank(target) <= priority_rank(str(order["priority"])):
                continue
            update_record(
                store,
                registry,
                "work-order",
                _row_int(order, "id"),
                {"priority": target},
                actor=actor,
            )
            raised.append(
                {
                    "id": order["id"],
                    "code": order["code"],
                    "from_priority": order["priority"],
                    "to_priority": target,
                    "days_overdue": work_order_days_overdue(str(order["due_on"]), on_date),
                }
            )
    return raised


def overdue_schedules(store: Store, on_date: str) -> list[dict[str, object]]:
    """Active schedules past due, most overdue first, with escalation."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT s.*, e.code AS equipment_code FROM maintenance_schedules s "
        "JOIN equipment e ON e.id = s.equipment_id "
        "WHERE s.status = 'active' AND s.next_due_on < date(?) "
        "ORDER BY s.next_due_on, s.code",
        (on_date,),
    )
    result: list[dict[str, object]] = []
    for row in rows:
        due = schedule_due(
            str(row["next_due_on"]),
            _row_int(row, "lead_days"),
            on_date,
            _row_int(row, "interval_days"),
        )
        enriched = dict(row)
        enriched["days_overdue"] = -due.days_until_due
        enriched["escalation"] = due.escalation
        result.append(enriched)
    return result
