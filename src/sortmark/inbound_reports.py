"""Inbound quality reports: supplier, audit, appeal and sampling.

Aggregates are exact integer sums from SQL; rates are derived in
Python through the same basis-point helpers the logic layer uses, so
a report figure always agrees with the scorecard built from the
same loads. Compliance and reversal shares floor (never overstate),
while scorecard-style acceptance and contamination round half-up.
"""

from __future__ import annotations

from sortmark.inbound_quality import acceptance_bp, grade_for
from sortmark.money import div_half_up, share_bp
from sortmark.store import Store
from sortmark.validation import require_date


def _int(row: dict[str, object], key: str) -> int:
    return int(str(row[key]))


def supplier_quality(
    store: Store,
    facility_id: int | None = None,
    period_start: str | None = None,
    period_end: str | None = None,
) -> list[dict[str, object]]:
    """Decided-load quality per supplier, worst contamination first."""
    clauses = ["l.status IN ('accepted', 'processed', 'rejected')"]
    params: list[object] = []
    if facility_id is not None:
        clauses.append("l.facility_id = ?")
        params.append(facility_id)
    if period_start is not None:
        require_date("period_start", period_start)
        clauses.append("l.arrived_on >= ?")
        params.append(period_start)
    if period_end is not None:
        require_date("period_end", period_end)
        clauses.append("l.arrived_on <= ?")
        params.append(period_end)
    rows = store.query(
        "SELECT p.code AS party_code, COUNT(*) AS load_count, "
        "SUM(l.status IN ('accepted', 'processed')) AS accepted_count, "
        "SUM(l.status = 'rejected') AS rejected_count, "
        "SUM(l.net_kg) AS net_kg, "
        "SUM(l.net_kg * l.contamination_bp) AS weighted_bp_kg "
        "FROM inbound_loads l JOIN parties p ON p.id = l.party_id "
        f"WHERE {' AND '.join(clauses)} GROUP BY p.code",
        tuple(params),
    )
    report: list[dict[str, object]] = []
    for row in rows:
        net_kg = _int(row, "net_kg")
        # Weighted sum divided once, half-up: exact from stored loads.
        contamination = div_half_up(_int(row, "weighted_bp_kg"), net_kg) if net_kg else 0
        acceptance = acceptance_bp(_int(row, "accepted_count"), _int(row, "load_count"))
        report.append(
            {
                "party_code": row["party_code"],
                "load_count": _int(row, "load_count"),
                "accepted_count": _int(row, "accepted_count"),
                "rejected_count": _int(row, "rejected_count"),
                "net_kg": net_kg,
                "contamination_bp": contamination,
                "acceptance_bp": acceptance,
                "grade": grade_for(contamination, acceptance),
            }
        )
    report.sort(key=lambda item: (-int(str(item["contamination_bp"])), str(item["party_code"])))
    return report


def contamination_trend(store: Store, facility_id: int | None = None) -> list[dict[str, object]]:
    """Monthly weighted contamination per material, decided loads."""
    clause = "AND l.facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    rows = store.query(
        "SELECT substr(l.arrived_on, 1, 7) AS month, m.code AS material_code, "
        "COUNT(*) AS load_count, SUM(l.net_kg) AS net_kg, "
        "SUM(l.net_kg * l.contamination_bp) AS weighted_bp_kg "
        "FROM inbound_loads l JOIN materials m ON m.id = l.material_id "
        f"WHERE l.status IN ('accepted', 'processed', 'rejected') {clause} "
        "GROUP BY month, m.code ORDER BY month, m.code",
        params,
    )
    return [
        {
            "month": row["month"],
            "material_code": row["material_code"],
            "load_count": _int(row, "load_count"),
            "net_kg": _int(row, "net_kg"),
            "contamination_bp": (
                div_half_up(_int(row, "weighted_bp_kg"), _int(row, "net_kg"))
                if _int(row, "net_kg")
                else 0
            ),
        }
        for row in rows
    ]


def published_scorecards(store: Store, facility_id: int | None = None) -> list[dict[str, object]]:
    """Currently published scorecards, best grade first."""
    clause = "AND s.facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    return store.query(
        "SELECT s.code, p.code AS party_code, s.period_start, s.period_end, "
        "s.load_count, s.net_kg, s.contamination_bp, s.acceptance_bp, s.grade "
        "FROM supplier_scorecards s JOIN parties p ON p.id = s.party_id "
        f"WHERE s.status = 'published' {clause} "
        "ORDER BY s.grade, s.contamination_bp, s.code",
        params,
    )


def findings_summary(store: Store, on_date: str) -> dict[str, object]:
    """Open findings by severity, plus how many are overdue."""
    require_date("on_date", on_date)
    by_severity = store.query(
        "SELECT severity, COUNT(*) AS findings FROM audit_findings "
        "WHERE status NOT IN ('verified', 'closed') GROUP BY severity ORDER BY severity"
    )
    overdue = int(
        str(
            store.scalar(
                "SELECT COUNT(*) FROM audit_findings WHERE due_on < ? "
                "AND status NOT IN ('verified', 'closed')",
                (on_date,),
            )
        )
    )
    return {"open_by_severity": by_severity, "overdue": overdue}


def audit_summary(store: Store) -> dict[str, object]:
    """Audits by status and findings by category."""
    return {
        "audits_by_status": store.query(
            "SELECT status, COUNT(*) AS audits FROM contamination_audits "
            "GROUP BY status ORDER BY status"
        ),
        "findings_by_category": store.query(
            "SELECT category, COUNT(*) AS findings FROM audit_findings "
            "GROUP BY category ORDER BY category"
        ),
    }


def appeal_outcomes(store: Store) -> dict[str, object]:
    """Appeal counts, fees and reversals by outcome, with totals."""
    rows = store.query(
        "SELECT outcome, COUNT(*) AS appeals, SUM(fee_cents) AS fee_cents, "
        "SUM(reversal_cents) AS reversal_cents FROM rejection_appeals "
        "GROUP BY outcome ORDER BY outcome"
    )
    fee_total = sum(_int(row, "fee_cents") for row in rows)
    reversal_total = sum(_int(row, "reversal_cents") for row in rows)
    return {
        "by_outcome": rows,
        "fee_cents": fee_total,
        "reversal_cents": reversal_total,
        "reversal_share_bp": share_bp(reversal_total, fee_total),
    }


def sampling_compliance(store: Store, facility_id: int | None = None) -> list[dict[str, object]]:
    """Per-plan sampling compliance in floored basis points.

    Collected and verified events count as done; waived events leave
    the denominator, so a waived duty neither helps nor hurts.
    """
    clause = "WHERE p.facility_id = ?" if facility_id is not None else ""
    params: tuple[object, ...] = (facility_id,) if facility_id is not None else ()
    rows = store.query(
        "SELECT p.code AS plan_code, p.status AS plan_status, "
        "COUNT(e.id) AS events, "
        "SUM(e.status IN ('collected', 'verified')) AS done, "
        "SUM(e.status = 'missed') AS missed, "
        "SUM(e.status = 'waived') AS waived, "
        "SUM(e.status = 'due') AS due "
        "FROM sampling_plans p LEFT JOIN sampling_events e ON e.plan_id = p.id "
        f"{clause} GROUP BY p.code, p.status ORDER BY p.code",
        params,
    )
    report: list[dict[str, object]] = []
    for row in rows:
        events = _int(row, "events")
        done = _int(row, "done") if row["done"] is not None else 0
        waived = _int(row, "waived") if row["waived"] is not None else 0
        report.append(
            {
                "plan_code": row["plan_code"],
                "plan_status": row["plan_status"],
                "events": events,
                "done": done,
                "missed": _int(row, "missed") if row["missed"] is not None else 0,
                "waived": waived,
                "due": _int(row, "due") if row["due"] is not None else 0,
                "compliance_bp": share_bp(done, events - waived),
            }
        )
    return report
