"""Carbon read models: scope totals, offsets, projects, targets.

Aggregation happens in SQL: activities, credits, retirements and
projects are grouped and summed by the database, never loaded
whole into Python to count. Per-row figures (shares, progress,
standing) are then derived from those exact aggregates through
the shared arithmetic in :mod:`sortmark.carbon`. Void activities
and retirements never count toward a total.
"""

from __future__ import annotations

from sortmark.carbon import annualised_kg, scope_share_bp
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store, filter_params

LIVE_ACTIVITY = "status IN ('recorded', 'verified')"


def scope_totals(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Live activity kilograms by scope, with shares of gross."""
    clause = " AND facility_id = ?" if facility_id is not None else ""
    rows = store.query(
        "SELECT scope, COUNT(*) AS activities, COALESCE(SUM(kg_co2e), 0) AS kg "
        f"FROM carbon_activities WHERE {LIVE_ACTIVITY}{clause} GROUP BY scope",
        filter_params(facility_id),
    )
    by_scope = {str(row["scope"]): row for row in rows}
    gross = sum(row_int(row, "kg") for row in rows)
    scopes: list[dict[str, object]] = []
    for scope in ("scope1", "scope2", "scope3"):
        row = by_scope.get(scope)
        kg = row_int(row, "kg") if row else 0
        scopes.append(
            {
                "scope": scope,
                "activities": row_int(row, "activities") if row else 0,
                "kg_co2e": kg,
                "share_bp": scope_share_bp(kg, gross),
            }
        )
    return {"facility_id": facility_id, "gross_kg": gross, "scopes": scopes}


def emissions_by_category(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Live emissions grouped by activity category, heaviest first."""
    clause = " AND facility_id = ?" if facility_id is not None else ""
    rows = store.query(
        "SELECT category, scope, COUNT(*) AS activities, "
        "COALESCE(SUM(quantity_milliunits), 0) AS quantity_milliunits, "
        "COALESCE(SUM(kg_co2e), 0) AS kg FROM carbon_activities "
        f"WHERE {LIVE_ACTIVITY}{clause} GROUP BY category, scope "
        "ORDER BY kg DESC, category, scope",
        filter_params(facility_id),
    )
    return [
        {
            "category": str(row["category"]),
            "scope": str(row["scope"]),
            "activities": row_int(row, "activities"),
            "quantity_milliunits": row_int(row, "quantity_milliunits"),
            "kg_co2e": row_int(row, "kg"),
        }
        for row in rows
    ]


def emissions_by_facility(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live emissions per facility, heaviest first."""
    rows = store.query(
        "SELECT a.facility_id AS facility_id, f.code AS facility_code, "
        "COUNT(*) AS activities, COALESCE(SUM(a.kg_co2e), 0) AS kg, "
        "COALESCE(SUM(CASE WHEN a.scope = 'scope1' THEN a.kg_co2e ELSE 0 END), 0) "
        "AS scope1_kg, "
        "COALESCE(SUM(CASE WHEN a.scope = 'scope2' THEN a.kg_co2e ELSE 0 END), 0) "
        "AS scope2_kg, "
        "COALESCE(SUM(CASE WHEN a.scope = 'scope3' THEN a.kg_co2e ELSE 0 END), 0) "
        "AS scope3_kg "
        "FROM carbon_activities a JOIN facilities f ON f.id = a.facility_id "
        f"WHERE a.{LIVE_ACTIVITY} GROUP BY a.facility_id, f.code "
        "ORDER BY kg DESC, f.code",
    )
    return [
        {
            "facility_id": row_int(row, "facility_id"),
            "facility_code": str(row["facility_code"]),
            "activities": row_int(row, "activities"),
            "scope1_kg": row_int(row, "scope1_kg"),
            "scope2_kg": row_int(row, "scope2_kg"),
            "scope3_kg": row_int(row, "scope3_kg"),
            "gross_kg": row_int(row, "kg"),
        }
        for row in rows
    ]


def inventory_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Inventories with live activity sums beside closed totals.

    The activity aggregate is a SQL left join, so an open
    inventory shows what closing it now would state, and a
    closed one can be checked against its stored total.
    """
    rows = store.query(
        "SELECT i.id AS inventory_id, i.code AS code, i.facility_id AS facility_id, "
        "i.label AS label, i.period_start AS period_start, "
        "i.period_days AS period_days, i.status AS status, "
        "i.scope1_kg AS stored_scope1_kg, i.scope2_kg AS stored_scope2_kg, "
        "i.scope3_kg AS stored_scope3_kg, i.total_kg AS stored_total_kg, "
        "COUNT(a.id) AS activities, COALESCE(SUM(a.kg_co2e), 0) AS live_kg "
        "FROM ghg_inventories i LEFT JOIN carbon_activities a "
        "ON a.inventory_id = i.id AND a.status IN ('recorded', 'verified') "
        "GROUP BY i.id ORDER BY i.period_start, i.code"
    )
    standings: list[dict[str, object]] = []
    for row in rows:
        live = row_int(row, "live_kg")
        standings.append(
            {
                "inventory_id": row_int(row, "inventory_id"),
                "code": str(row["code"]),
                "facility_id": row_int(row, "facility_id"),
                "label": str(row["label"]),
                "period_start": str(row["period_start"]),
                "period_days": row_int(row, "period_days"),
                "status": str(row["status"]),
                "activities": row_int(row, "activities"),
                "live_kg": live,
                "stored_scope1_kg": row_int(row, "stored_scope1_kg"),
                "stored_scope2_kg": row_int(row, "stored_scope2_kg"),
                "stored_scope3_kg": row_int(row, "stored_scope3_kg"),
                "stored_total_kg": row_int(row, "stored_total_kg"),
                "annualised_live_kg": annualised_kg(live, row_int(row, "period_days")),
            }
        )
    return standings
