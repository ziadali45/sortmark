"""Mass-balance and operations reports (SQL aggregates)."""

from __future__ import annotations

from sortmark.store import Store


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
    return baled_kg * 10_000 // inbound_kg


def status_counts(store: Store, table: str) -> list[dict[str, object]]:
    allowed = {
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
    }
    if table not in allowed:
        raise ValueError(f"unknown table {table}")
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
