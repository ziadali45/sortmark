"""Mass-balance and operations reports (SQL aggregates)."""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import ratio_bp
from sortmark.specs import SpecRegistry
from sortmark.store import Store, filter_params

STATUS_TABLES = frozenset(
    {
        "facilities",
        "materials",
        "parties",
        "sorting_lines",
        "inbound_loads",
        "bales",
        "shipments",
        "equipment",
        "incidents",
        "quality_samples",
        "work_orders",
        "invoices",
        "contracts",
        "line_runs",
        "roles",
        "users",
        "shifts",
        "gate_passes",
        "vehicles",
        "visitors",
        "disposal_sites",
        "residue_loads",
        "emission_readings",
        "effluent_samples",
        "noise_readings",
        "permit_conditions",
        "price_indexes",
        "settlements",
        "payments",
        "credit_notes",
        "rebates",
        "deductions",
        "maintenance_schedules",
        "spare_parts",
        "work_order_parts",
        "spare_movements",
        "downtime_events",
        "supplier_scorecards",
        "contamination_audits",
        "audit_findings",
        "rejection_appeals",
        "sampling_plans",
        "sampling_events",
        "carriers",
        "haulage_rates",
        "transport_units",
        "dispatch_bookings",
        "booking_bales",
        "unit_movements",
        "export_documents",
    }
)


def mass_balance(store: Store, facility_id: int | None = None) -> dict[str, object]:
    """Inbound accepted kg vs baled kg vs shipped kg, per material."""
    clause = "WHERE facility_id = ?" if facility_id is not None else ""
    params = filter_params(facility_id)
    inbound = store.query(
        "SELECT material_id, SUM(net_kg) AS kg, COUNT(*) AS loads "
        f"FROM inbound_loads {clause} "
        + ("AND" if clause else "WHERE")
        + " status IN ('accepted', 'processed') GROUP BY material_id",
        params,
    )
    baled = store.query(
        "SELECT material_id, SUM(weight_kg) AS kg, COUNT(*) AS bales "
        f"FROM bales {clause} GROUP BY material_id",
        params,
    )
    shipped = store.query(
        "SELECT material_id, SUM(total_kg) AS kg, SUM(total_cents) AS cents "
        f"FROM shipments {clause} "
        + ("AND" if clause else "WHERE")
        + " status IN ('dispatched', 'delivered') GROUP BY material_id",
        params,
    )
    return {"inbound": inbound, "baled": baled, "shipped": shipped}


def recovery_rate_bp(inbound_kg: int, baled_kg: int) -> int:
    """Baled share of inbound weight in basis points; 0 if no inbound."""
    if inbound_kg <= 0:
        return 0
    return ratio_bp(baled_kg, inbound_kg)


def status_counts(
    store: Store, table: str, registry: SpecRegistry | None = None
) -> list[dict[str, object]]:
    # With a registry, every entity table carrying a status column
    # is allowed; identifiers still come only from specs in code,
    # never from caller input. Without one, the static core set.
    allowed = (
        {spec.table for spec in registry.all() if spec.status_field}
        if registry is not None
        else STATUS_TABLES
    )
    if table not in allowed:
        raise ValidationError(f"unknown status table {table}")
    return store.query(
        f"SELECT status, COUNT(*) AS records FROM {table} GROUP BY status ORDER BY status"
    )


# Tables and integer columns the shared status-totals helper may
# aggregate. Identifiers come only from this allowlist in code,
# never from caller input; values are always bound parameters.
STATUS_TOTAL_COLUMNS: dict[str, frozenset[str]] = {
    "lab_samples": frozenset({"weight_grams"}),
    "quality_certificates": frozenset(
        {"result_count", "pass_count", "marginal_count", "fail_count"}
    ),
    "buyer_claims": frozenset({"claimed_kg", "claimed_cents", "assessed_cents", "approved_cents"}),
    "utility_bills": frozenset(
        {"billed_kwh", "metered_kwh", "billed_cents", "expected_cents", "variance_cents"}
    ),
    "safety_permits": frozenset(),
    "dispatch_bookings": frozenset({"booked_kg", "total_cents"}),
    "textile_lots": frozenset({"gross_kg", "net_kg"}),
    "fibre_bales": frozenset({"weight_kg", "total_cents"}),
    "cullet_lots": frozenset({"net_kg", "processed_kg"}),
    "cullet_shipments": frozenset({"net_kg", "gross_cents", "deduction_cents", "net_cents"}),
    "plastic_bales": frozenset({"gross_kg", "net_kg", "total_cents"}),
    "pellet_lots": frozenset({"weight_kg", "total_cents"}),
    "paper_bales": frozenset({"net_g", "dry_g"}),
    "paper_shipments": frozenset({"net_g", "billable_g", "gross_cents", "net_cents"}),
    "tyre_lots": frozenset({"gross_grams", "usable_grams", "total_cents"}),
    "crumb_lots": frozenset({"weight_grams", "total_cents"}),
    "timber_lots": frozenset({"net_g", "dry_g"}),
    "biomass_shipments": frozenset({"net_g", "billable_g", "gross_cents", "net_cents"}),
}


def status_totals(
    store: Store,
    table: str,
    count_alias: str,
    sum_columns: tuple[tuple[str, str], ...] = (),
) -> list[dict[str, object]]:
    """Count and integer sums per status for an allowlisted table.

    ``sum_columns`` pairs a column with its output alias; both the
    table and every column must be allowlisted above, and aliases
    must be plain identifiers, so no caller text reaches the SQL.
    """
    allowed = STATUS_TOTAL_COLUMNS.get(table)
    if allowed is None:
        raise ValidationError(f"unknown status totals table {table}")
    if not count_alias.isidentifier():
        raise ValidationError(f"invalid count alias {count_alias}")
    sums = []
    for column, alias in sum_columns:
        if column not in allowed:
            raise ValidationError(f"column {column} not allowlisted for {table}")
        if not alias.isidentifier():
            raise ValidationError(f"invalid sum alias {alias}")
        sums.append(f"SUM({column}) AS {alias}")
    select = ", ".join([f"COUNT(*) AS {count_alias}", *sums])
    return store.query(f"SELECT status, {select} FROM {table} GROUP BY status ORDER BY status")


def equipment_due(store: Store, on_date: str) -> list[dict[str, object]]:
    """Equipment whose service interval has elapsed by ``on_date``."""
    return store.query(
        "SELECT code, name, last_service_on, service_interval_days FROM equipment "
        "WHERE status != 'out_of_service' AND last_service_on != '' "
        "AND date(last_service_on, '+' || service_interval_days || ' days') <= date(?) "
        "ORDER BY code",
        (on_date,),
    )
