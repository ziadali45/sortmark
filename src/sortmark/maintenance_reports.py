"""Maintenance reports: SQL aggregates over work, spares, downtime.

Every figure is computed by SQLite GROUP BY / SUM / COUNT; no
report loads a table into Python to add it up. Costs are integer
cents and durations integer minutes, so totals reproduce exactly
from the stored records. Availability is basis points computed in
SQL with the same floored division as :mod:`sortmark.maintenance`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.store import Store
from sortmark.validation import require_date


def _check_month(month: str | None) -> None:
    if month is None:
        return
    try:
        require_date("month", f"{month}-01")
    except ValidationError:
        raise ValidationError(f"month must be YYYY-MM, got {month}") from None
    if len(month) != 7:
        raise ValidationError(f"month must be YYYY-MM, got {month}")


def work_orders_by_status(store: Store) -> list[dict[str, object]]:
    """Work orders per status with labour, parts and total cents."""
    return store.query(
        "SELECT status, COUNT(*) AS work_orders, "
        "COALESCE(SUM(labour_cost_cents), 0) AS labour_cents, "
        "COALESCE(SUM(parts_cost_cents), 0) AS parts_cents, "
        "COALESCE(SUM(total_cost_cents), 0) AS total_cents, "
        "COALESCE(SUM(downtime_minutes), 0) AS downtime_minutes "
        "FROM work_orders GROUP BY status ORDER BY status"
    )


def work_orders_by_priority(store: Store) -> list[dict[str, object]]:
    """Open work per priority, in service-level order."""
    return store.query(
        "SELECT priority, COUNT(*) AS work_orders, "
        "SUM(status = 'in_progress') AS in_progress, "
        "SUM(status = 'on_hold') AS on_hold "
        "FROM work_orders WHERE status IN ('open', 'in_progress', 'on_hold') "
        "GROUP BY priority "
        "ORDER BY CASE priority WHEN 'critical' THEN 0 WHEN 'urgent' THEN 1 "
        "WHEN 'high' THEN 2 WHEN 'normal' THEN 3 ELSE 4 END"
    )


def overdue_work_orders(store: Store, on_date: str) -> list[dict[str, object]]:
    """Open work past its due date, most overdue first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT w.id, w.code, w.title, w.priority, w.status, w.opened_on, "
        "w.due_on, e.code AS equipment_code, "
        "CAST(julianday(?) - julianday(w.due_on) AS INTEGER) AS days_overdue "
        "FROM work_orders w JOIN equipment e ON e.id = w.equipment_id "
        "WHERE w.status IN ('open', 'in_progress', 'on_hold') "
        "AND w.due_on != '' AND w.due_on < date(?) "
        "ORDER BY days_overdue DESC, w.code",
        (on_date, on_date),
    )


def work_order_cost_by_equipment(store: Store) -> list[dict[str, object]]:
    """Completed cost and downtime per equipment, dearest first."""
    return store.query(
        "SELECT e.code AS equipment_code, e.name AS equipment_name, "
        "COUNT(*) AS completed, SUM(w.labour_cost_cents) AS labour_cents, "
        "SUM(w.parts_cost_cents) AS parts_cents, "
        "SUM(w.total_cost_cents) AS total_cents, "
        "SUM(w.labour_minutes) AS labour_minutes, "
        "SUM(w.downtime_minutes) AS downtime_minutes, "
        "CAST(AVG(w.total_cost_cents) AS INTEGER) AS avg_total_cents "
        "FROM work_orders w JOIN equipment e ON e.id = w.equipment_id "
        "WHERE w.status = 'done' "
        "GROUP BY e.code, e.name ORDER BY total_cents DESC, e.code"
    )


def work_order_cost_by_month(store: Store, month: str | None = None) -> list[dict[str, object]]:
    """Completed cost per closing month, split by work kind."""
    _check_month(month)
    clause = "AND substr(w.closed_on, 1, 7) = ?" if month is not None else ""
    params: tuple[object, ...] = (month,) if month is not None else ()
    return store.query(
        "SELECT substr(w.closed_on, 1, 7) AS month, w.kind AS kind, "
        "COUNT(*) AS completed, SUM(w.labour_cost_cents) AS labour_cents, "
        "SUM(w.parts_cost_cents) AS parts_cents, "
        "SUM(w.total_cost_cents) AS total_cents "
        "FROM work_orders w WHERE w.status = 'done' AND w.closed_on != '' "
        f"{clause} GROUP BY month, w.kind ORDER BY month, w.kind",
        params,
    )


def labour_parts_split(store: Store) -> dict[str, object]:
    """Labour vs parts share of completed cost, in basis points."""
    row = store.query_one(
        "SELECT COUNT(*) AS completed, "
        "COALESCE(SUM(labour_cost_cents), 0) AS labour_cents, "
        "COALESCE(SUM(parts_cost_cents), 0) AS parts_cents, "
        "COALESCE(SUM(total_cost_cents), 0) AS total_cents "
        "FROM work_orders WHERE status = 'done'"
    )
    result: dict[str, object] = dict(row) if row is not None else {}
    total = int(str(result.get("total_cents", 0)))
    labour = int(str(result.get("labour_cents", 0)))
    parts = int(str(result.get("parts_cents", 0)))
    result["labour_bp"] = labour * 10_000 // total if total > 0 else 0
    result["parts_bp"] = parts * 10_000 // total if total > 0 else 0
    return result


def mttr_by_equipment(store: Store) -> list[dict[str, object]]:
    """Mean repair minutes per equipment from breakdown work."""
    return store.query(
        "SELECT e.code AS equipment_code, COUNT(*) AS repairs, "
        "SUM(w.downtime_minutes) AS downtime_minutes, "
        "CAST(AVG(w.downtime_minutes) AS INTEGER) AS mttr_minutes "
        "FROM work_orders w JOIN equipment e ON e.id = w.equipment_id "
        "WHERE w.status = 'done' AND w.kind IN ('breakdown', 'corrective') "
        "GROUP BY e.code ORDER BY mttr_minutes DESC, e.code"
    )


def availability_by_equipment(
    store: Store, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Planned vs downtime minutes and availability bp per equipment.

    Only verified or recorded events with a planned-minutes basis
    count. Downtime is clamped to the plan in SQL so one bad event
    cannot push availability below zero in the aggregate.
    """
    clause = "AND e.facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT e.code AS equipment_code, COUNT(*) AS events, "
        "SUM(d.planned_minutes) AS planned_minutes, "
        "SUM(d.duration_minutes) AS downtime_minutes, "
        "SUM(d.lost_kg) AS lost_kg, "
        "CASE WHEN SUM(d.planned_minutes) > 0 THEN "
        "(SUM(d.planned_minutes) - MIN(SUM(d.duration_minutes), SUM(d.planned_minutes))) "
        "* 10000 / SUM(d.planned_minutes) ELSE 0 END AS availability_bp "
        "FROM downtime_events d JOIN equipment e ON e.id = d.equipment_id "
        "WHERE d.status != 'void' AND d.planned_minutes > 0 "
        f"{clause} GROUP BY e.code ORDER BY availability_bp, e.code",
        params,
    )


def downtime_by_kind(store: Store, month: str | None = None) -> list[dict[str, object]]:
    """Downtime events and minutes per kind, optionally one month."""
    _check_month(month)
    clause = "AND substr(occurred_on, 1, 7) = ?" if month is not None else ""
    params: tuple[object, ...] = (month,) if month is not None else ()
    return store.query(
        "SELECT kind, COUNT(*) AS events, SUM(duration_minutes) AS downtime_minutes, "
        "SUM(lost_kg) AS lost_kg, MAX(duration_minutes) AS longest_minutes, "
        "CAST(AVG(duration_minutes) AS INTEGER) AS avg_minutes "
        f"FROM downtime_events WHERE status != 'void' {clause} "
        "GROUP BY kind ORDER BY downtime_minutes DESC, kind",
        params,
    )


def downtime_by_cause(store: Store) -> list[dict[str, object]]:
    """Downtime minutes per cause; the Pareto view for reliability."""
    return store.query(
        "SELECT cause, COUNT(*) AS events, SUM(duration_minutes) AS downtime_minutes, "
        "SUM(lost_kg) AS lost_kg "
        "FROM downtime_events WHERE status != 'void' "
        "GROUP BY cause ORDER BY downtime_minutes DESC, cause"
    )


def low_stock_report(store: Store, *, facility_id: int | None = None) -> list[dict[str, object]]:
    """Active spares at or below reorder point, with order quantity.

    Suggested quantity mirrors the logic rule: the configured
    reorder batch, else enough to reach twice the reorder point.
    """
    clause = "AND facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT id, code, name, category, stock_qty, reorder_point, "
        "reorder_qty, unit_cost_cents, lead_time_days, bin_location, "
        "CASE WHEN reorder_qty > 0 THEN reorder_qty "
        "ELSE 2 * reorder_point - stock_qty END AS suggested_order_qty, "
        "CASE WHEN reorder_qty > 0 THEN reorder_qty "
        "ELSE 2 * reorder_point - stock_qty END * unit_cost_cents "
        "AS suggested_order_cents "
        "FROM spare_parts WHERE status = 'active' AND reorder_point > 0 "
        f"AND stock_qty <= reorder_point {clause} "
        "ORDER BY stock_qty, code",
        params,
    )


def spare_value_by_category(store: Store) -> list[dict[str, object]]:
    """Stock units and inventory value cents per spare category."""
    return store.query(
        "SELECT category, COUNT(*) AS parts, SUM(stock_qty) AS stock_qty, "
        "SUM(stock_qty * unit_cost_cents) AS value_cents "
        "FROM spare_parts WHERE status != 'obsolete' "
        "GROUP BY category ORDER BY value_cents DESC, category"
    )


def spare_consumption_by_part(store: Store) -> list[dict[str, object]]:
    """Net issued quantity and cost per spare part, dearest first."""
    return store.query(
        "SELECT p.code AS part_code, p.name AS part_name, "
        "COUNT(*) AS lines, SUM(l.qty - l.returned_qty) AS net_qty, "
        "SUM(l.line_cost_cents) AS net_cost_cents "
        "FROM work_order_parts l JOIN spare_parts p ON p.id = l.spare_part_id "
        "GROUP BY p.code, p.name ORDER BY net_cost_cents DESC, p.code"
    )


def spare_movements_by_kind(store: Store, month: str | None = None) -> list[dict[str, object]]:
    """Ledger movements per kind: units in/out and value cents."""
    _check_month(month)
    clause = "AND substr(occurred_on, 1, 7) = ?" if month is not None else ""
    params: tuple[object, ...] = (month,) if month is not None else ()
    return store.query(
        "SELECT kind, COUNT(*) AS movements, SUM(qty_delta) AS net_qty, "
        "SUM(value_cents) AS net_value_cents "
        f"FROM spare_movements WHERE status != 'void' {clause} "
        "GROUP BY kind ORDER BY kind",
        params,
    )


def schedule_compliance(store: Store, on_date: str) -> dict[str, object]:
    """Active schedules split by due state on a date, with compliance bp.

    Compliant means not overdue; the rate is floored basis points,
    and an empty schedule book reports full compliance.
    """
    require_date("on_date", on_date)
    row = store.query_one(
        "SELECT COUNT(*) AS active, "
        "SUM(next_due_on < date(?)) AS overdue, "
        "SUM(next_due_on = date(?)) AS due_today, "
        "SUM(next_due_on > date(?) AND next_due_on <= date(?, '+' || lead_days || ' days')) "
        "AS due_soon "
        "FROM maintenance_schedules WHERE status = 'active'",
        (on_date, on_date, on_date, on_date),
    )
    result: dict[str, object] = dict(row) if row is not None else {}
    for key in ("active", "overdue", "due_today", "due_soon"):
        result[key] = int(str(result.get(key) or 0))
    active = int(str(result["active"]))
    overdue = int(str(result["overdue"]))
    result["compliance_bp"] = (active - overdue) * 10_000 // active if active else 10_000
    return result


def maintenance_summary(store: Store, on_date: str) -> dict[str, object]:
    """One-screen maintenance position for a date."""
    require_date("on_date", on_date)
    row = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM work_orders "
        "WHERE status IN ('open', 'in_progress', 'on_hold')) AS open_work_orders, "
        "(SELECT COUNT(*) FROM work_orders WHERE status IN ('open', 'in_progress', 'on_hold') "
        "AND due_on != '' AND due_on < date(?)) AS overdue_work_orders, "
        "(SELECT COUNT(*) FROM maintenance_schedules WHERE status = 'active' "
        "AND next_due_on < date(?)) AS overdue_schedules, "
        "(SELECT COUNT(*) FROM spare_parts WHERE status = 'active' "
        "AND reorder_point > 0 AND stock_qty <= reorder_point) AS low_stock_parts, "
        "(SELECT COALESCE(SUM(total_cost_cents), 0) FROM work_orders "
        "WHERE status = 'done') AS completed_cost_cents, "
        "(SELECT COALESCE(SUM(stock_qty * unit_cost_cents), 0) FROM spare_parts "
        "WHERE status != 'obsolete') AS spare_value_cents",
        (on_date, on_date),
    )
    result: dict[str, object] = {"on_date": on_date}
    if row is not None:
        result.update(row)
    result["schedule_compliance"] = schedule_compliance(store, on_date)
    result["labour_parts"] = labour_parts_split(store)
    return result
