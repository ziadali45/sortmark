"""Energy reports.

Periodic operations live in :mod:`sortmark.energy_ops` and are
re-exported here so existing imports are unchanged. Reports
aggregate in SQL and only divide in Python. Void and waived
records never count.
"""

from __future__ import annotations

from sortmark.energy import certificate_coverage_bp, cost_per_tonne_cents
from sortmark.energy_ops import (
    AllocationShare,
    allocate_bill,
    approve_bill,
    evaluate_energy_target,
    pay_bill,
    post_carbon_entry,
    record_demand_event,
    replace_meter,
    retire_certificate,
    sweep_expired_certificates,
    void_bill_allocations,
)
from sortmark.energy_summaries import (
    allocation_by_cost_centre,
    bill_status_totals,
    consumption_by_utility,
    demand_peaks_by_meter,
    unpaid_bills,
)
from sortmark.money import div_half_up, ratio_bp
from sortmark.records import row_int
from sortmark.store import Store

__all__ = [
    "AllocationShare",
    "allocate_bill",
    "allocation_by_cost_centre",
    "approve_bill",
    "bill_status_totals",
    "consumption_by_utility",
    "demand_peaks_by_meter",
    "evaluate_energy_target",
    "pay_bill",
    "post_carbon_entry",
    "record_demand_event",
    "replace_meter",
    "retire_certificate",
    "sweep_expired_certificates",
    "unpaid_bills",
    "void_bill_allocations",
]


def certificate_coverage_by_facility(store: Store) -> list[dict[str, object]]:
    """Held/retired certificate kWh; coverage is retired as floored
    bp of verified electricity consumption per facility."""
    rows = store.query(
        "SELECT f.id AS facility_id, f.code AS facility_code, "
        "COALESCE(c.held_kwh, 0) AS held_kwh, "
        "COALESCE(c.retired_kwh, 0) AS retired_kwh, "
        "COALESCE(c.expired, 0) AS expired, "
        "COALESCE(c.cancelled, 0) AS cancelled, "
        "COALESCE(u.consumption_kwh, 0) AS consumption_kwh "
        "FROM facilities f LEFT JOIN ("
        "SELECT facility_id, "
        "SUM(CASE WHEN status = 'held' THEN quantity_kwh - retired_kwh "
        "ELSE 0 END) AS held_kwh, "
        "SUM(retired_kwh) AS retired_kwh, "
        "SUM(CASE WHEN status = 'expired' THEN 1 ELSE 0 END) AS expired, "
        "SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled "
        "FROM renewable_certificates GROUP BY facility_id"
        ") c ON c.facility_id = f.id LEFT JOIN ("
        "SELECT m.facility_id, SUM(r.consumption_kwh) AS consumption_kwh "
        "FROM meter_readings r JOIN energy_meters m ON m.id = r.meter_id "
        "WHERE r.status = 'verified' AND m.utility = 'electricity' "
        "GROUP BY m.facility_id"
        ") u ON u.facility_id = f.id "
        "WHERE c.facility_id IS NOT NULL OR u.facility_id IS NOT NULL "
        "ORDER BY f.id"
    )
    return [
        {
            **row,
            "coverage_bp": certificate_coverage_bp(
                row_int(row, "retired_kwh"), row_int(row, "consumption_kwh")
            ),
        }
        for row in rows
    ]


def carbon_by_facility(store: Store) -> list[dict[str, object]]:
    """Posted carbon totals per facility; intensity recomputes
    from summed grams/kg, not an average of period figures."""
    rows = store.query(
        "SELECT facility_id, COUNT(*) AS entries, "
        "SUM(energy_kwh) AS energy_kwh, SUM(processed_kg) AS processed_kg, "
        "SUM(co2_grams) AS co2_grams "
        "FROM carbon_entries WHERE status = 'posted' "
        "GROUP BY facility_id ORDER BY facility_id"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        processed = row_int(row, "processed_kg")
        grams = row_int(row, "co2_grams")
        intensity = div_half_up(grams * 1000, processed) if processed else 0
        report.append(
            {**row, "co2_kg": div_half_up(grams, 1000), "intensity_g_per_tonne": intensity}
        )
    return report


def meter_status_totals(store: Store) -> list[dict[str, object]]:
    """Meter count per utility and lifecycle status."""
    return store.query(
        "SELECT utility, status, COUNT(*) AS meters FROM energy_meters "
        "GROUP BY utility, status ORDER BY utility, status"
    )


def energy_cost_per_tonne(store: Store, *, processed_kg: int) -> dict[str, object]:
    """Paid bill cents per tonne processed, exact half-up."""
    row = store.query_one(
        "SELECT COALESCE(SUM(billed_cents), 0) AS paid_cents, "
        "COALESCE(SUM(metered_kwh), 0) AS metered_kwh "
        "FROM utility_bills WHERE status = 'paid'"
    )
    paid = row_int(row, "paid_cents") if row else 0
    metered = row_int(row, "metered_kwh") if row else 0
    return {
        "paid_cents": paid,
        "metered_kwh": metered,
        "processed_kg": processed_kg,
        "cost_cents_per_tonne": cost_per_tonne_cents(paid, processed_kg),
    }


def reading_quality_by_meter(store: Store) -> list[dict[str, object]]:
    """Verified readings per meter with estimated share in bp.

    A high estimated share means bills reconcile against guesses;
    the share floors so quality is never overstated.
    """
    rows = store.query(
        "SELECT r.meter_id, m.code AS meter_code, COUNT(*) AS readings, "
        "SUM(r.consumption_kwh) AS consumption_kwh, "
        "SUM(CASE WHEN r.kind = 'estimated' THEN r.consumption_kwh ELSE 0 END) "
        "AS estimated_kwh FROM meter_readings r "
        "JOIN energy_meters m ON m.id = r.meter_id "
        "WHERE r.status = 'verified' GROUP BY r.meter_id ORDER BY r.meter_id"
    )
    return [
        {
            **row,
            "estimated_bp": ratio_bp(
                row_int(row, "estimated_kwh"), row_int(row, "consumption_kwh")
            ),
        }
        for row in rows
    ]


def target_outcomes(store: Store) -> list[dict[str, object]]:
    """Target count and target/actual kWh per lifecycle status."""
    return store.query(
        "SELECT status, COUNT(*) AS targets, SUM(target_kwh) AS target_kwh, "
        "SUM(actual_kwh) AS actual_kwh, SUM(variance_kwh) AS variance_kwh "
        "FROM energy_targets GROUP BY status ORDER BY status"
    )
