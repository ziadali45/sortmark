"""Mass-balance and operations reports (SQL aggregates)."""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import ratio_bp
from sortmark.store import Store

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
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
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


def status_counts(store: Store, table: str) -> list[dict[str, object]]:
    if table not in STATUS_TABLES:
        raise ValidationError(f"unknown status table {table}")
    return store.query(
        f"SELECT status, COUNT(*) AS records FROM {table} GROUP BY status ORDER BY status"
    )


def equipment_due(store: Store, on_date: str) -> list[dict[str, object]]:
    """Equipment whose service interval has elapsed by ``on_date``."""
    return store.query(
        "SELECT code, name, last_service_on, service_interval_days FROM equipment "
        "WHERE status != 'out_of_service' AND last_service_on != '' "
        "AND date(last_service_on, '+' || service_interval_days || ' days') <= date(?) "
        "ORDER BY code",
        (on_date,),
    )
