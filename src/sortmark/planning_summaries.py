"""Planning report queries: summaries over live plan data.

Reports aggregate in SQL and divide only in Python through
the exact planning rules, so variance, utilisation and
forecast accuracy figures are never estimates. Planning
operations live in :mod:`sortmark.planning_reports`, which
re-exports these queries.
"""

from __future__ import annotations

from sortmark.planning import (
    coverage_bp,
    mape_bp,
    mean_bias_bp,
    shortage_kg,
    utilisation_bp,
    variance_bp,
    variance_kg,
)
from sortmark.records import row_int
from sortmark.store import Store


def plan_summary(store: Store) -> list[dict[str, object]]:
    """Planned versus actual kg per plan, with signed variance bp."""
    rows = store.query(
        "SELECT p.id AS plan_id, p.code, p.facility_id, p.horizon, p.starts_on, "
        "p.ends_on, p.status, COUNT(l.id) AS lines, "
        "COALESCE(SUM(l.planned_kg), 0) AS planned_kg, "
        "COALESCE(SUM(l.actual_kg), 0) AS actual_kg "
        "FROM production_plans p LEFT JOIN plan_lines l "
        "ON l.plan_id = p.id AND l.status != 'cancelled' "
        "GROUP BY p.id ORDER BY p.starts_on, p.code"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        planned, actual = row_int(row, "planned_kg"), row_int(row, "actual_kg")
        report.append(
            {
                **row,
                "variance_kg": variance_kg(planned, actual),
                "variance_bp": variance_bp(planned, actual),
            }
        )
    return report


def line_utilisation(store: Store) -> list[dict[str, object]]:
    """Effective capacity and utilisation per capacity row."""
    rows = store.query(
        "SELECT c.id AS capacity_id, c.code, c.line_id, c.starts_on, c.ends_on, "
        "c.available_minutes, c.downtime_minutes, c.capacity_kg, "
        "c.effective_capacity_kg, c.planned_kg, c.status "
        "FROM line_capacities c ORDER BY c.starts_on, c.code"
    )
    return [
        {
            **row,
            "utilisation_bp": utilisation_bp(
                row_int(row, "planned_kg"), row_int(row, "effective_capacity_kg")
            ),
            "headroom_kg": row_int(row, "effective_capacity_kg") - row_int(row, "planned_kg"),
        }
        for row in rows
    ]


def forecast_accuracy(store: Store) -> list[dict[str, object]]:
    """Exact MAPE and bias per material over scored forecasts."""
    rows = store.query(
        "SELECT material_id, forecast_kg, actual_kg FROM material_forecasts "
        "WHERE status = 'scored' AND forecast_kg > 0 ORDER BY material_id, starts_on, id"
    )
    by_material: dict[int, list[tuple[int, int]]] = {}
    for row in rows:
        by_material.setdefault(row_int(row, "material_id"), []).append(
            (row_int(row, "forecast_kg"), row_int(row, "actual_kg"))
        )
    return [
        {
            "material_id": material_id,
            "periods": len(pairs),
            "forecast_kg": sum(pair[0] for pair in pairs),
            "actual_kg": sum(pair[1] for pair in pairs),
            "mape_bp": mape_bp(pairs),
            "bias_bp": mean_bias_bp(pairs),
        }
        for material_id, pairs in sorted(by_material.items())
    ]


def open_variance_reviews(store: Store) -> list[dict[str, object]]:
    """Open/actioned variance reviews, largest drift first."""
    return store.query(
        "SELECT id AS review_id, code, plan_id, plan_line_id, reviewed_on, "
        "planned_kg, actual_kg, variance_kg, variance_bp, cause, status "
        "FROM plan_variance_reviews WHERE status IN ('open', 'actioned') "
        "ORDER BY ABS(variance_bp) DESC, reviewed_on, code"
    )


def material_coverage(store: Store) -> list[dict[str, object]]:
    """Availability versus commitment per material, with shortage."""
    rows = store.query(
        "SELECT material_id, COUNT(*) AS rows_count, SUM(available_kg) AS available_kg, "
        "SUM(committed_kg) AS committed_kg FROM material_availabilities "
        "WHERE status = 'confirmed' GROUP BY material_id ORDER BY material_id"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        available, committed = row_int(row, "available_kg"), row_int(row, "committed_kg")
        report.append(
            {
                **row,
                "shortage_kg": shortage_kg(available, committed),
                "coverage_bp": coverage_bp(available, committed),
            }
        )
    return report
