"""Lab turnaround and compliance reports.

Every figure is aggregated in SQL; the only Python arithmetic is
exact integer division through :mod:`sortmark.money`, so a reported
rate reproduces from the stored totals. Turnaround is whole days
from collection to report, averaged as hundredths of a day
(``avg_days_x100``) so no float ever appears. Pass rates count
verified results only: a recorded-but-unverified result has not
yet been stood behind, and a void result never happened.
"""

from __future__ import annotations

from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.store import Store
from sortmark.validation import add_days, require_date

OPEN_SAMPLE_STATUSES = "('collected', 'sealed', 'in_transit', 'received', 'in_analysis')"


def sample_status_totals(store: Store) -> list[dict[str, object]]:
    """Sample counts and total grams per custody status."""
    return store.query(
        "SELECT status, COUNT(*) AS samples, SUM(weight_grams) AS weight_grams "
        "FROM lab_samples GROUP BY status ORDER BY status"
    )


def _turnaround(store: Store, group_column: str) -> list[dict[str, object]]:
    """Turnaround grouped by a column named in code, never input."""
    rows = store.query(
        f"SELECT {group_column}, COUNT(*) AS samples, "
        "SUM(CAST(julianday(reported_on) - julianday(taken_on) AS INTEGER)) AS total_days, "
        "MAX(CAST(julianday(reported_on) - julianday(taken_on) AS INTEGER)) AS max_days "
        "FROM lab_samples WHERE reported_on != '' "
        f"GROUP BY {group_column} ORDER BY {group_column}"
    )
    enriched: list[dict[str, object]] = []
    for row in rows:
        samples = int(str(row["samples"]))
        total_days = int(str(row["total_days"]))
        enriched.append(
            {
                **row,
                "avg_days_x100": div_half_up(total_days * 100, samples) if samples else 0,
            }
        )
    return enriched


def turnaround_by_material(store: Store) -> list[dict[str, object]]:
    """Reported-sample turnaround per material, exact hundredths.

    Days are ``julianday(reported_on) - julianday(taken_on)`` in
    SQL, summed as integers; the average divides half-up once.
    """
    return _turnaround(store, "material_id")


def turnaround_by_facility(store: Store) -> list[dict[str, object]]:
    """Reported-sample turnaround per facility, exact hundredths."""
    return _turnaround(store, "facility_id")


def overdue_samples(store: Store, *, on_date: str, sla_days: int = 7) -> list[dict[str, object]]:
    """Open samples older than the turnaround SLA on ``on_date``."""
    require_date("on_date", on_date)
    _require_non_negative("sla_days", sla_days)
    deadline = add_days("on_date", on_date, -sla_days)
    rows = store.query(
        "SELECT id, code, facility_id, material_id, bale_id, shipment_id, "
        "taken_on, status, "
        "CAST(julianday(?) - julianday(taken_on) AS INTEGER) AS age_days "
        f"FROM lab_samples WHERE status IN {OPEN_SAMPLE_STATUSES} AND taken_on < ? "
        "ORDER BY taken_on, id",
        (on_date, deadline),
    )
    return [{**row, "days_overdue": int(str(row["age_days"])) - sla_days} for row in rows]


def pass_rate_by_parameter(store: Store) -> list[dict[str, object]]:
    """Verified verdict counts and pass share per parameter.

    The pass share is floored basis points of verified results;
    marginal results are reported, never folded into passes.
    """
    rows = store.query(
        "SELECT parameter, COUNT(*) AS results, "
        "SUM(CASE WHEN verdict = 'pass' THEN 1 ELSE 0 END) AS passes, "
        "SUM(CASE WHEN verdict = 'marginal' THEN 1 ELSE 0 END) AS marginals, "
        "SUM(CASE WHEN verdict = 'fail' THEN 1 ELSE 0 END) AS fails, "
        "MAX(deviation_bp) AS worst_deviation_bp "
        "FROM test_results WHERE status = 'verified' "
        "GROUP BY parameter ORDER BY parameter"
    )
    enriched: list[dict[str, object]] = []
    for row in rows:
        results = int(str(row["results"]))
        passes = int(str(row["passes"]))
        enriched.append({**row, "pass_bp": ratio_bp(passes, results)})
    return enriched


def test_status_totals(store: Store) -> list[dict[str, object]]:
    """Lab test counts per status and parameter."""
    return store.query(
        "SELECT parameter, status, COUNT(*) AS tests FROM lab_tests "
        "GROUP BY parameter, status ORDER BY parameter, status"
    )
