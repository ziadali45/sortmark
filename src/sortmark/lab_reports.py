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

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import row_int
from sortmark.store import Store
from sortmark.validation import add_days, require_date

OPEN_SAMPLE_STATUSES = "('collected', 'sealed', 'in_transit', 'received', 'in_analysis')"


def sample_status_totals(store: Store) -> list[dict[str, object]]:
    """Sample counts and total grams per custody status."""
    return store.query(
        "SELECT status, COUNT(*) AS samples, SUM(weight_grams) AS weight_grams "
        "FROM lab_samples GROUP BY status ORDER BY status"
    )


TURNAROUND_COLUMNS = frozenset({"material_id", "facility_id"})


def _turnaround(store: Store, group_column: str) -> list[dict[str, object]]:
    """Turnaround grouped by an allowlisted column, never raw input."""
    if group_column not in TURNAROUND_COLUMNS:
        raise ValidationError(f"unknown turnaround column: {group_column}")
    rows = store.query(
        f"SELECT {group_column}, COUNT(*) AS samples, "
        "SUM(CAST(julianday(reported_on) - julianday(taken_on) AS INTEGER)) AS total_days, "
        "MAX(CAST(julianday(reported_on) - julianday(taken_on) AS INTEGER)) AS max_days "
        "FROM lab_samples WHERE reported_on != '' "
        f"GROUP BY {group_column} ORDER BY {group_column}"
    )
    enriched: list[dict[str, object]] = []
    for row in rows:
        samples = row_int(row, "samples")
        total_days = row_int(row, "total_days")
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
    return [{**row, "days_overdue": row_int(row, "age_days") - sla_days} for row in rows]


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
        results = row_int(row, "results")
        passes = row_int(row, "passes")
        enriched.append({**row, "pass_bp": ratio_bp(passes, results)})
    return enriched


def test_status_totals(store: Store) -> list[dict[str, object]]:
    """Lab test counts per status and parameter."""
    return store.query(
        "SELECT parameter, status, COUNT(*) AS tests FROM lab_tests "
        "GROUP BY parameter, status ORDER BY parameter, status"
    )


def certificate_status_totals(store: Store) -> list[dict[str, object]]:
    """Certificate counts and snapshotted verdict totals per status."""
    return store.query(
        "SELECT status, COUNT(*) AS certificates, SUM(result_count) AS results, "
        "SUM(pass_count) AS passes, SUM(marginal_count) AS marginals, "
        "SUM(fail_count) AS fails FROM quality_certificates "
        "GROUP BY status ORDER BY status"
    )


def expiring_certificates(
    store: Store, *, on_date: str, within_days: int = 30
) -> list[dict[str, object]]:
    """Issued certificates expiring within the window from on_date."""
    require_date("on_date", on_date)
    _require_non_negative("within_days", within_days)
    horizon = add_days("on_date", on_date, within_days)
    return store.query(
        "SELECT id, code, shipment_id, party_id, issued_on, expires_on, status "
        "FROM quality_certificates WHERE status = 'issued' "
        "AND expires_on != '' AND expires_on >= ? AND expires_on <= ? "
        "ORDER BY expires_on, id",
        (on_date, horizon),
    )


def claim_status_totals(store: Store) -> list[dict[str, object]]:
    """Claim counts and exact cent totals per workflow status."""
    return store.query(
        "SELECT status, COUNT(*) AS claims, SUM(claimed_kg) AS claimed_kg, "
        "SUM(claimed_cents) AS claimed_cents, SUM(assessed_cents) AS assessed_cents, "
        "SUM(approved_cents) AS approved_cents FROM buyer_claims "
        "GROUP BY status ORDER BY status"
    )


def claims_by_buyer(store: Store) -> list[dict[str, object]]:
    """Claim exposure per buyer, with approval share in basis points.

    The approval share is approved over assessed cents, floored;
    a buyer with no assessed cents reports zero rather than
    dividing by nothing.
    """
    rows = store.query(
        "SELECT party_id, COUNT(*) AS claims, SUM(claimed_cents) AS claimed_cents, "
        "SUM(assessed_cents) AS assessed_cents, SUM(approved_cents) AS approved_cents "
        "FROM buyer_claims WHERE status != 'withdrawn' "
        "GROUP BY party_id ORDER BY party_id"
    )
    enriched: list[dict[str, object]] = []
    for row in rows:
        assessed = row_int(row, "assessed_cents")
        approved = row_int(row, "approved_cents")
        enriched.append({**row, "approved_bp": ratio_bp(approved, assessed)})
    return enriched


def calibration_due(
    store: Store, *, on_date: str, within_days: int = 30
) -> list[dict[str, object]]:
    """Calibration checks due within the window, or already overdue.

    Only the latest check per instrument counts: a superseded due
    date must not keep alarming after a fresh check was recorded.
    """
    require_date("on_date", on_date)
    _require_non_negative("within_days", within_days)
    horizon = add_days("on_date", on_date, within_days)
    return store.query(
        "SELECT c.id, c.code, c.facility_id, c.instrument_name, c.parameter, "
        "c.checked_on, c.next_due_on, c.verdict, c.status "
        "FROM calibration_checks c WHERE c.status != 'void' "
        "AND c.next_due_on != '' AND c.next_due_on <= ? "
        "AND c.id = (SELECT MAX(c2.id) FROM calibration_checks c2 "
        "WHERE c2.instrument_name = c.instrument_name "
        "AND c2.facility_id = c.facility_id AND c2.status != 'void') "
        "ORDER BY c.next_due_on, c.id",
        (horizon,),
    )


def calibration_failures(store: Store) -> list[dict[str, object]]:
    """Failed calibration checks per instrument and parameter."""
    return store.query(
        "SELECT facility_id, instrument_name, parameter, COUNT(*) AS checks, "
        "SUM(CASE WHEN verdict = 'fail' THEN 1 ELSE 0 END) AS failures, "
        "MAX(ABS(deviation_value)) AS worst_deviation_value "
        "FROM calibration_checks WHERE status != 'void' "
        "GROUP BY facility_id, instrument_name, parameter "
        "ORDER BY facility_id, instrument_name, parameter"
    )


def lab_compliance(store: Store, *, on_date: str, sla_days: int = 7) -> dict[str, object]:
    """One-screen compliance summary for the lab on ``on_date``."""
    require_date("on_date", on_date)
    open_samples = int(
        str(
            store.scalar(f"SELECT COUNT(*) FROM lab_samples WHERE status IN {OPEN_SAMPLE_STATUSES}")
        )
    )
    verified = store.query(
        "SELECT verdict, COUNT(*) AS results FROM test_results "
        "WHERE status = 'verified' GROUP BY verdict"
    )
    verdict_counts = {str(row["verdict"]): row_int(row, "results") for row in verified}
    total_verified = sum(verdict_counts.values())
    return {
        "on_date": on_date,
        "open_samples": open_samples,
        "overdue_samples": len(overdue_samples(store, on_date=on_date, sla_days=sla_days)),
        "verified_results": total_verified,
        "pass_bp": ratio_bp(verdict_counts.get("pass", 0), total_verified),
        "failures": verdict_counts.get("fail", 0),
        "issued_certificates": int(
            str(store.scalar("SELECT COUNT(*) FROM quality_certificates WHERE status = 'issued'"))
        ),
        "open_claims": int(
            str(
                store.scalar(
                    "SELECT COUNT(*) FROM buyer_claims WHERE status IN "
                    "('open', 'under_review', 'evidence_requested')"
                )
            )
        ),
        "calibration_due": len(calibration_due(store, on_date=on_date)),
    }
