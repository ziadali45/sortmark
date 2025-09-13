"""Site services summary read models.

Credit, patrol, uniform and inspection aggregates split from
:mod:`sortmark.services_reports`, which re-exports these names.
Reports are exact integer aggregates — counts, floored basis
points, and credit cents — never estimates.
"""

from __future__ import annotations

from sortmark.money import ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import row_int
from sortmark.services import inspection_grade
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def uniform_balance(stock_on_hand: int, outstanding: int) -> int:
    """Garments accounted for: on the shelf plus out on issue."""
    _require_non_negative("stock_on_hand", stock_on_hand)
    _require_non_negative("outstanding", outstanding)
    return stock_on_hand + outstanding


def service_credit_totals(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Missed-visit credits grouped by contractor party, largest first.

    Schedules run by site staff group under a NULL party, so internal
    misses stay visible instead of vanishing from the credit report.
    """
    return store.query(
        "SELECT s.party_id AS party_id, COUNT(*) AS missed_visits, "
        "COALESCE(SUM(v.credit_cents), 0) AS credit_cents "
        "FROM service_visits v JOIN service_schedules s ON s.id = v.schedule_id "
        "WHERE v.status = 'missed' GROUP BY s.party_id "
        "ORDER BY credit_cents DESC, CAST(s.party_id AS TEXT)"
    )


def patrol_coverage_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Completed patrol coverage per facility, checkpoint-weighted.

    Coverage is total checkpoints hit over total checkpoints on
    completed patrols, floored in basis points — a long route counts
    for more than a short one, unlike a mean of patrol scores.
    """
    rows = store.query(
        "SELECT facility_id, COUNT(*) AS patrols, "
        "COALESCE(SUM(checkpoints_hit), 0) AS checkpoints_hit, "
        "COALESCE(SUM(checkpoints_total), 0) AS checkpoints_total "
        "FROM security_patrols WHERE status = 'completed' "
        "GROUP BY facility_id ORDER BY facility_id"
    )
    return [
        {
            **row,
            "coverage_bp": ratio_bp(
                row_int(row, "checkpoints_hit"), row_int(row, "checkpoints_total")
            ),
        }
        for row in rows
    ]


def uniform_balances(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Stock balance per uniform item: on hand, outstanding, accounted.

    Outstanding is issued minus returned over open issues; written
    off garments leave the accounted total. ``low_stock`` flags
    active items at or below their reorder level, and the shelf
    value is stock on hand at unit cost in exact cents.
    """
    items = store.query(
        "SELECT i.*, COALESCE((SELECT SUM(quantity - returned_quantity) "
        "FROM uniform_issues WHERE item_id = i.id "
        "AND status IN ('issued', 'partially_returned')), 0) AS outstanding "
        "FROM uniform_items i ORDER BY i.id"
    )
    rows: list[dict[str, object]] = []
    for item in items:
        outstanding = row_int(item, "outstanding")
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
    rows = store.query(
        "SELECT id AS inspection_id, code, facility_id, area, score_bp "
        "FROM facility_inspections WHERE status = 'completed' "
        "ORDER BY score_bp, id"
    )
    return [{**row, "grade": inspection_grade(row_int(row, "score_bp"))} for row in rows]
