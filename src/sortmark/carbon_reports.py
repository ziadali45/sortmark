"""Carbon read models: scope totals, offsets, projects, targets.

Aggregation happens in SQL: activities, credits, retirements and
projects are grouped and summed by the database, never loaded
whole into Python to count. Per-row figures (shares, progress,
standing) are then derived from those exact aggregates through
the shared arithmetic in :mod:`sortmark.carbon`. Void activities
and retirements never count toward a total.
"""

from __future__ import annotations

from sortmark.carbon import (
    annualised_kg,
    net_emissions_kg,
    offset_balance_kg,
    offset_coverage_bp,
    retirement_share_bp,
    saving_share_bp,
    scope_share_bp,
    target_progress_bp,
    target_standing,
)
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store, filter_params

LIVE_ACTIVITY = "status IN ('recorded', 'verified')"


def _grouped_rows(
    store: Store, sql: str, fields: tuple[str, ...], text_fields: tuple[str, ...]
) -> list[dict[str, object]]:
    """Shape a SQL GROUP BY result into typed report rows.

    Grouped aggregates come back as untyped dicts; this spells
    the text/integer conversion once for every grouped report
    instead of a comprehension per query.
    """
    return [
        {
            field: str(row[field]) if field in text_fields else row_int(row, field)
            for field in fields
        }
        for row in store.query(sql)
    ]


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


def offset_portfolio(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Offset credits by standing, with balance and coverage.

    Credit quantities, retirements and cost are summed in SQL
    by status; the live retirement total is a second SQL sum,
    so void retirements never inflate coverage of gross.
    """
    rows = store.query(
        "SELECT status, COUNT(*) AS credits, "
        "COALESCE(SUM(quantity_kg), 0) AS quantity_kg, "
        "COALESCE(SUM(retired_kg), 0) AS retired_kg, "
        "COALESCE(SUM(total_cost_cents), 0) AS total_cost_cents "
        "FROM offset_credits GROUP BY status ORDER BY status"
    )
    by_status: list[dict[str, object]] = []
    for row in rows:
        quantity = row_int(row, "quantity_kg")
        retired = row_int(row, "retired_kg")
        by_status.append(
            {
                "status": str(row["status"]),
                "credits": row_int(row, "credits"),
                "quantity_kg": quantity,
                "retired_kg": retired,
                "balance_kg": offset_balance_kg(quantity, retired),
                "total_cost_cents": row_int(row, "total_cost_cents"),
            }
        )
    totals = store.query_one(
        "SELECT COALESCE(SUM(quantity_kg), 0) AS quantity_kg, "
        "COALESCE(SUM(retired_kg), 0) AS retired_kg, "
        "COALESCE(SUM(total_cost_cents), 0) AS total_cost_cents FROM offset_credits "
        "WHERE status IN ('held', 'partially_retired', 'fully_retired')"
    )
    live_retired = store.query_one(
        "SELECT COALESCE(SUM(quantity_kg), 0) AS kg, COUNT(*) AS retirements "
        "FROM offset_retirements WHERE status IN ('recorded', 'verified')"
    )
    quantity = row_int(totals, "quantity_kg") if totals else 0
    retired = row_int(totals, "retired_kg") if totals else 0
    gross = row_int(scope_totals(store, registry), "gross_kg")
    return {
        "by_status": by_status,
        "quantity_kg": quantity,
        "retired_kg": retired,
        "balance_kg": offset_balance_kg(quantity, retired),
        "retirement_share_bp": retirement_share_bp(quantity, retired) if quantity else 0,
        "total_cost_cents": row_int(totals, "total_cost_cents") if totals else 0,
        "live_retirements": row_int(live_retired, "retirements") if live_retired else 0,
        "live_retired_kg": row_int(live_retired, "kg") if live_retired else 0,
        "gross_kg": gross,
        "net_kg": net_emissions_kg(gross, retired),
        "offset_coverage_bp": offset_coverage_bp(gross, retired),
    }


def retirements_by_year(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Live retirements grouped by retirement year, oldest first."""
    return _grouped_rows(
        store,
        "SELECT substr(retired_on, 1, 4) AS year, COUNT(*) AS retirements, "
        "COALESCE(SUM(quantity_kg), 0) AS kg FROM offset_retirements "
        "WHERE status IN ('recorded', 'verified') "
        "GROUP BY year ORDER BY year",
        ("year", "retirements", "kg"),
        ("year",),
    )


def project_pipeline(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Reduction projects by status and kind, summed in SQL."""
    status_rows = store.query(
        "SELECT status, COUNT(*) AS projects, "
        "COALESCE(SUM(expected_annual_saving_kg), 0) AS expected_kg, "
        "COALESCE(SUM(realised_saving_kg), 0) AS realised_kg, "
        "COALESCE(SUM(capex_cents), 0) AS capex_cents, "
        "COALESCE(SUM(annual_saving_cents), 0) AS annual_saving_cents "
        "FROM reduction_projects GROUP BY status ORDER BY status"
    )
    by_status: list[dict[str, object]] = []
    for row in status_rows:
        expected = row_int(row, "expected_kg")
        realised = row_int(row, "realised_kg")
        by_status.append(
            {
                "status": str(row["status"]),
                "projects": row_int(row, "projects"),
                "expected_annual_saving_kg": expected,
                "realised_saving_kg": realised,
                "saving_share_bp": saving_share_bp(realised, expected) if expected else 0,
                "capex_cents": row_int(row, "capex_cents"),
                "annual_saving_cents": row_int(row, "annual_saving_cents"),
            }
        )
    by_kind = _grouped_rows(
        store,
        "SELECT kind, COUNT(*) AS projects, "
        "COALESCE(SUM(expected_annual_saving_kg), 0) AS expected_annual_saving_kg, "
        "COALESCE(SUM(realised_saving_kg), 0) AS realised_saving_kg "
        "FROM reduction_projects WHERE status IN ('approved', 'active', 'completed') "
        "GROUP BY kind ORDER BY expected_annual_saving_kg DESC, kind",
        ("kind", "projects", "expected_annual_saving_kg", "realised_saving_kg"),
        ("kind",),
    )
    return {"by_status": by_status, "by_kind": by_kind}


def target_standings(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Carbon targets with progress against each ceiling."""
    rows = store.query(
        "SELECT id, code, facility_id, label, base_year, base_kg, target_year, "
        "reduction_bp, target_kg, current_kg, status FROM carbon_targets "
        "ORDER BY target_year, code"
    )
    standings: list[dict[str, object]] = []
    for row in rows:
        base = row_int(row, "base_kg")
        target = row_int(row, "target_kg")
        current = row_int(row, "current_kg")
        standings.append(
            {
                "target_id": row_int(row, "id"),
                "code": str(row["code"]),
                "facility_id": row_int(row, "facility_id"),
                "label": str(row["label"]),
                "base_year": row_int(row, "base_year"),
                "base_kg": base,
                "target_year": row_int(row, "target_year"),
                "reduction_bp": row_int(row, "reduction_bp"),
                "target_kg": target,
                "current_kg": current,
                "headroom_kg": target - current,
                "progress_bp": target_progress_bp(base, target, current) if base > target else 0,
                "standing": target_standing(base, target, current) if base > target else "behind",
                "status": str(row["status"]),
            }
        )
    return standings


def verification_summary(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Issued verification opinions and discrepancies, summed in SQL."""
    by_opinion = _grouped_rows(
        store,
        "SELECT opinion, COUNT(*) AS statements, "
        "COALESCE(SUM(verified_kg), 0) AS verified_kg, "
        "COALESCE(SUM(discrepancy_kg), 0) AS discrepancy_kg "
        "FROM verification_statements WHERE status = 'issued' "
        "GROUP BY opinion ORDER BY opinion",
        ("opinion", "statements", "verified_kg", "discrepancy_kg"),
        ("opinion",),
    )
    totals = store.query_one(
        "SELECT COUNT(*) AS statements, "
        "COALESCE(SUM(discrepancy_kg), 0) AS discrepancy_kg "
        "FROM verification_statements WHERE status = 'issued'"
    )
    return {
        "by_opinion": by_opinion,
        "issued": row_int(totals, "statements") if totals else 0,
        "discrepancy_kg": row_int(totals, "discrepancy_kg") if totals else 0,
    }


def factor_catalogue(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Emission factors counted by scope and standing, in SQL."""
    return _grouped_rows(
        store,
        "SELECT scope, status, COUNT(*) AS factors FROM emission_factors "
        "GROUP BY scope, status ORDER BY scope, status",
        ("scope", "status", "factors"),
        ("scope", "status"),
    )


def carbon_report(
    store: Store, registry: SpecRegistry, *, facility_id: int | None = None
) -> dict[str, object]:
    """Combined carbon report: scopes, offsets, projects, targets."""
    scopes = scope_totals(store, registry, facility_id=facility_id)
    portfolio = offset_portfolio(store, registry)
    return {
        "facility_id": facility_id,
        "gross_kg": scopes["gross_kg"],
        "scopes": scopes["scopes"],
        "by_category": emissions_by_category(store, registry, facility_id=facility_id),
        "by_facility": emissions_by_facility(store, registry),
        "inventories": inventory_standings(store, registry),
        "offsets": portfolio,
        "net_kg": portfolio["net_kg"],
        "retirements_by_year": retirements_by_year(store, registry),
        "projects": project_pipeline(store, registry),
        "targets": target_standings(store, registry),
        "verification": verification_summary(store, registry),
        "factors": factor_catalogue(store, registry),
    }
