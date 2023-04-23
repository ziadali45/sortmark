"""Spare-part reports: SQL aggregates over stock and movements.

Every figure is computed by SQLite GROUP BY / SUM / COUNT; no
report loads a table into Python to add it up. Values are integer
cents, so totals reproduce exactly from the stored records.
"""

from __future__ import annotations

from sortmark.store import Store
from sortmark.validation import require_month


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
    require_month(month)
    clause = "AND substr(occurred_on, 1, 7) = ?" if month is not None else ""
    params: tuple[object, ...] = (month,) if month is not None else ()
    return store.query(
        "SELECT kind, COUNT(*) AS movements, SUM(qty_delta) AS net_qty, "
        "SUM(value_cents) AS net_value_cents "
        f"FROM spare_movements WHERE status != 'void' {clause} "
        "GROUP BY kind ORDER BY kind",
        params,
    )
