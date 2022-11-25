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


def exceedances_by_parameter(
    store: Store, facility_id: int | None = None
) -> list[dict[str, object]]:
    """Emission readings per parameter, split by classification."""
    clause = "AND facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT parameter, COUNT(*) AS readings, "
        "SUM(classification = 'compliant') AS compliant, "
        "SUM(classification = 'warning') AS warning, "
        "SUM(classification = 'breach') AS breach, "
        "SUM(classification = 'severe') AS severe, "
        "MAX(value_milli) AS max_value_milli, "
        "CAST(AVG(value_milli) AS INTEGER) AS avg_value_milli "
        "FROM emission_readings WHERE status != 'void' "
        f"{clause} GROUP BY parameter ORDER BY parameter",
        params,
    )


def emission_monthly_average(
    store: Store, facility_id: int, parameter: str
) -> list[dict[str, object]]:
    """Monthly mean and peak for one emission parameter."""
    return store.query(
        "SELECT substr(measured_on, 1, 7) AS month, COUNT(*) AS readings, "
        "CAST(AVG(value_milli) AS INTEGER) AS avg_value_milli, "
        "MAX(value_milli) AS max_value_milli, MAX(limit_milli) AS limit_milli "
        "FROM emission_readings "
        "WHERE facility_id = ? AND parameter = ? AND status != 'void' "
        "GROUP BY month ORDER BY month",
        (facility_id, parameter),
    )


def effluent_by_parameter(store: Store, facility_id: int | None = None) -> list[dict[str, object]]:
    """Effluent samples per parameter, split by assessed status."""
    clause = "AND facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT parameter, COUNT(*) AS samples, "
        "SUM(status = 'compliant') AS compliant, "
        "SUM(status IN ('noncompliant', 'retest_pending')) AS noncompliant, "
        "SUM(retest_due_on != '') AS retests_owed, "
        "MAX(value_milli) AS max_value_milli "
        "FROM effluent_samples WHERE status != 'void' "
        f"{clause} GROUP BY parameter ORDER BY parameter",
        params,
    )


def noise_exceedances(store: Store, facility_id: int | None = None) -> list[dict[str, object]]:
    """Noise readings over their limit, grouped by period."""
    clause = "AND facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT period, COUNT(*) AS readings, "
        "SUM(decibel_tenths > limit_tenths) AS exceedances, "
        "MAX(decibel_tenths - limit_tenths) AS worst_excess_tenths, "
        "CAST(AVG(decibel_tenths) AS INTEGER) AS avg_decibel_tenths "
        "FROM noise_readings WHERE status != 'void' "
        f"{clause} GROUP BY period ORDER BY period",
        params,
    )


def permit_conditions_due(
    store: Store, on_date: str, within_days: int = 30
) -> list[dict[str, object]]:
    """Open permit conditions due by a horizon, soonest first.

    Includes anything already overdue; met and waived conditions are
    excluded. ``within_days`` extends the horizon past ``on_date``.
    """
    if isinstance(within_days, bool) or not isinstance(within_days, int) or within_days < 0:
        raise ValidationError("within_days must be a non-negative integer")
    return store.query(
        "SELECT id, code, facility_id, title, category, due_on, status, "
        "CAST(julianday(due_on) - julianday(?) AS INTEGER) AS days_until_due "
        "FROM permit_conditions "
        "WHERE status IN ('open', 'due', 'overdue') "
        "AND due_on <= date(?, '+' || ? || ' days') "
        "ORDER BY due_on, code",
        (on_date, on_date, within_days),
    )


def permit_conditions_by_category(store: Store) -> list[dict[str, object]]:
    """Permit conditions per category, split by status."""
    return store.query(
        "SELECT category, COUNT(*) AS conditions, "
        "SUM(status IN ('open', 'due')) AS open_count, "
        "SUM(status = 'overdue') AS overdue, "
        "SUM(status = 'met') AS met, SUM(status = 'waived') AS waived "
        "FROM permit_conditions GROUP BY category ORDER BY category"
    )
