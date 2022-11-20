"""Environment reports: SQL aggregates over residue and monitoring.

Every figure is computed by SQLite GROUP BY / SUM / COUNT; no report
loads a table into Python to add it up. Diversion compares accepted
inbound weight with accepted residue weight for the same facility
and month, and the basis-point rate is integer division in SQL, so
it matches the floored arithmetic in :mod:`sortmark.residue`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.store import Store


def _check_month(month: str | None) -> None:
    if month is None:
        return
    parts = month.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
        raise ValidationError(f"month must be YYYY-MM, got {month}")
    if not parts[0].isdigit() or not parts[1].isdigit() or not 1 <= int(parts[1]) <= 12:
        raise ValidationError(f"month must be YYYY-MM, got {month}")


def residue_by_site_month(store: Store) -> list[dict[str, object]]:
    """Accepted residue kg, loads and cost per disposal site/month."""
    return store.query(
        "SELECT s.code AS site_code, s.kind AS site_kind, "
        "substr(r.dispatched_on, 1, 7) AS month, "
        "COUNT(*) AS loads, SUM(r.net_kg) AS net_kg, "
        "SUM(r.cost_cents) AS cost_cents "
        "FROM residue_loads r JOIN disposal_sites s ON s.id = r.disposal_site_id "
        "WHERE r.status = 'accepted' "
        "GROUP BY s.code, s.kind, month ORDER BY month, s.code"
    )


def residue_by_facility_month(
    store: Store, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Accepted residue kg and cost per facility/month."""
    clause = "AND r.facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT r.facility_id AS facility_id, "
        "substr(r.dispatched_on, 1, 7) AS month, "
        "COUNT(*) AS loads, SUM(r.net_kg) AS net_kg, "
        "SUM(r.cost_cents) AS cost_cents, "
        "CASE WHEN SUM(r.net_kg) > 0 "
        "THEN SUM(r.cost_cents) * 1000 / SUM(r.net_kg) ELSE 0 END "
        "AS cost_cents_per_tonne "
        "FROM residue_loads r WHERE r.status = 'accepted' "
        f"{clause} GROUP BY r.facility_id, month ORDER BY month, r.facility_id",
        params,
    )


def diversion_summary(
    store: Store, facility_id: int | None = None, month: str | None = None
) -> list[dict[str, object]]:
    """Inbound vs residue per facility/month with diversion in bp.

    Months with inbound but no residue report full diversion; months
    with residue but no inbound report zero rather than dividing.
    """
    _check_month(month)
    clauses: list[str] = []
    params: list[object] = []
    if facility_id is not None:
        clauses.append("facility_id = ?")
        params.append(facility_id)
    if month is not None:
        clauses.append("month = ?")
        params.append(month)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return store.query(
        "SELECT facility_id, month, inbound_kg, residue_kg, "
        "CASE WHEN inbound_kg > residue_kg "
        "THEN (inbound_kg - residue_kg) * 10000 / inbound_kg ELSE 0 END "
        "AS diversion_bp, "
        "CASE WHEN inbound_kg > 0 "
        "THEN residue_kg * 10000 / inbound_kg ELSE 0 END AS residue_bp "
        "FROM ("
        "SELECT facility_id, month, SUM(inbound_kg) AS inbound_kg, "
        "SUM(residue_kg) AS residue_kg FROM ("
        "SELECT facility_id, substr(arrived_on, 1, 7) AS month, "
        "net_kg AS inbound_kg, 0 AS residue_kg FROM inbound_loads "
        "WHERE status IN ('accepted', 'processed') "
        "UNION ALL "
        "SELECT facility_id, substr(dispatched_on, 1, 7) AS month, "
        "0 AS inbound_kg, net_kg AS residue_kg FROM residue_loads "
        "WHERE status = 'accepted'"
        ") GROUP BY facility_id, month"
        f") {where} ORDER BY month, facility_id",
        tuple(params),
    )


def residue_status_counts(store: Store) -> list[dict[str, object]]:
    """Residue loads by status with total net kg and cost."""
    return store.query(
        "SELECT status, COUNT(*) AS loads, "
        "COALESCE(SUM(net_kg), 0) AS net_kg, "
        "COALESCE(SUM(cost_cents), 0) AS cost_cents "
        "FROM residue_loads GROUP BY status ORDER BY status"
    )
