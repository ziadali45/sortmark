"""Energy summary reports.

Read-only SQL aggregations over meters, bills, allocations and
demand events. Reports aggregate in SQL and only divide in Python;
void and waived records never count. Split from
``energy_reports`` (periodic operations) at the read/write seam.
"""

from __future__ import annotations

from sortmark.reports import status_totals
from sortmark.store import Store
from sortmark.validation import require_date, require_month


def consumption_by_utility(store: Store, *, month: str | None = None) -> list[dict[str, object]]:
    """Verified consumption per facility/utility; optional month."""
    require_month(month)
    where = "AND substr(r.read_on, 1, 7) = ?" if month else ""
    params: tuple[object, ...] = (month,) if month else ()
    return store.query(
        "SELECT m.facility_id, m.utility, COUNT(*) AS readings, "
        "SUM(r.consumption_kwh) AS consumption_kwh, "
        "SUM(CASE WHEN r.kind = 'estimated' THEN r.consumption_kwh ELSE 0 END) "
        "AS estimated_kwh "
        "FROM meter_readings r JOIN energy_meters m ON m.id = r.meter_id "
        f"WHERE r.status = 'verified' {where} "
        "GROUP BY m.facility_id, m.utility ORDER BY m.facility_id, m.utility",
        params,
    )


def bill_status_totals(store: Store) -> list[dict[str, object]]:
    """Bill count, billed/expected cents and variance per status."""
    return status_totals(
        store,
        "utility_bills",
        "bills",
        (
            ("billed_kwh", "billed_kwh"),
            ("metered_kwh", "metered_kwh"),
            ("billed_cents", "billed_cents"),
            ("expected_cents", "expected_cents"),
            ("variance_cents", "variance_cents"),
        ),
    )


def unpaid_bills(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Approved bills due on or before ``on_date``, oldest first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT id AS bill_id, code, meter_id, period_start, period_end, "
        "due_on, billed_cents, expected_cents, variance_bp "
        "FROM utility_bills WHERE status = 'approved' "
        "AND due_on != '' AND due_on <= ? ORDER BY due_on, id",
        (on_date,),
    )


def allocation_by_cost_centre(store: Store) -> list[dict[str, object]]:
    """Posted allocated kWh and cents per cost centre."""
    return store.query(
        "SELECT cost_centre, COUNT(*) AS allocations, "
        "SUM(allocated_kwh) AS allocated_kwh, "
        "SUM(allocated_cents) AS allocated_cents "
        "FROM energy_allocations WHERE status = 'posted' "
        "GROUP BY cost_centre ORDER BY allocated_cents DESC, cost_centre"
    )


def demand_peaks_by_meter(store: Store) -> list[dict[str, object]]:
    """Peak/excess kW and charges per meter; waived/void excluded."""
    return store.query(
        "SELECT d.meter_id, m.code AS meter_code, m.utility, "
        "COUNT(*) AS events, MAX(d.peak_kw) AS peak_kw, "
        "SUM(d.excess_kw) AS excess_kw, SUM(d.charge_cents) AS charge_cents "
        "FROM demand_events d JOIN energy_meters m ON m.id = d.meter_id "
        "WHERE d.status IN ('recorded', 'verified') "
        "GROUP BY d.meter_id ORDER BY peak_kw DESC, d.meter_id"
    )
