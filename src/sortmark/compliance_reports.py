"""Compliance reports: accreditation, evidence, shortfalls, deadlines.

Each report reads its records in status-filtered passes and
groups in one sweep, so a report never queries per row. Values
are exact integer kilograms, cents and basis points.
"""

from __future__ import annotations

from sortmark.compliance import (
    accreditation_headroom_kg,
    evidence_value_cents,
    evidenced_bp,
    expiry_standing,
    fulfilment_bp,
    shortfall_kg,
)
from sortmark.records import list_all_records, row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def accreditation_report(
    store: Store, registry: SpecRegistry, on_date: str
) -> list[dict[str, object]]:
    """Every accreditation with headroom and expiry standing."""
    rows: list[dict[str, object]] = []
    for row in list_all_records(store, registry, "accreditation"):
        rows.append(
            {
                "code": str(row["code"]),
                "scheme": str(row["scheme"]),
                "status": str(row["status"]),
                "expires_on": str(row["expires_on"]),
                "standing": expiry_standing(str(row["expires_on"]), on_date),
                "annual_limit_kg": row_int(row, "annual_limit_kg"),
                "issued_kg": row_int(row, "issued_kg"),
                "headroom_kg": accreditation_headroom_kg(
                    row_int(row, "annual_limit_kg"), row_int(row, "issued_kg")
                ),
            }
        )
    return rows


def evidence_balance(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Outstanding evidence value by material."""
    totals: dict[int, dict[str, int]] = {}
    for row in rows_by_status(store, registry, "evidence-note", ("issued", "partially_redeemed")):
        bucket = totals.setdefault(
            row_int(row, "material_id"), {"remaining_kg": 0, "value_cents": 0, "notes": 0}
        )
        bucket["remaining_kg"] += row_int(row, "remaining_kg")
        bucket["value_cents"] += evidence_value_cents(
            row_int(row, "remaining_kg"), row_int(row, "price_cents_per_tonne")
        )
        bucket["notes"] += 1
    return [{"material_id": material_id, **totals[material_id]} for material_id in sorted(totals)]


def return_shortfalls(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Submitted producer returns with evidenced share and gap."""
    rows: list[dict[str, object]] = []
    for row in rows_by_status(store, registry, "producer-return", ("submitted",)):
        declared = row_int(row, "declared_kg")
        evidenced = row_int(row, "evidenced_kg")
        rows.append(
            {
                "code": str(row["code"]),
                "party_id": row_int(row, "party_id"),
                "declared_kg": declared,
                "evidenced_kg": evidenced,
                "shortfall_kg": shortfall_kg(declared, evidenced),
                "evidenced_bp": evidenced_bp(evidenced, declared),
            }
        )
    return rows


def submission_deadlines(
    store: Store, registry: SpecRegistry, on_date: str
) -> list[dict[str, object]]:
    """Draft submissions still owed, flagged overdue."""
    rows: list[dict[str, object]] = []
    for row in rows_by_status(store, registry, "regulatory-submission", ("draft",)):
        rows.append(
            {
                "code": str(row["code"]),
                "kind": str(row["kind"]),
                "period": str(row["period"]),
                "due_on": str(row["due_on"]),
                "overdue": str(row["due_on"]) < on_date,
            }
        )
    return rows


def obligation_report(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Open and overdue obligations with fulfilment share."""
    rows: list[dict[str, object]] = []
    for row in rows_by_status(store, registry, "obligation", ("open", "overdue")):
        rows.append(
            {
                "code": str(row["code"]),
                "party_id": row_int(row, "party_id"),
                "status": str(row["status"]),
                "obligation_kg": row_int(row, "obligation_kg"),
                "fulfilled_kg": row_int(row, "fulfilled_kg"),
                "fulfilment_bp": fulfilment_bp(
                    row_int(row, "fulfilled_kg"), row_int(row, "obligation_kg")
                ),
                "deadline_on": str(row["deadline_on"]),
            }
        )
    return rows


def visit_report(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Regulator visits with actions still open."""
    rows: list[dict[str, object]] = []
    for row in rows_by_status(store, registry, "regulator-visit", ("actions_open",)):
        rows.append(
            {
                "code": str(row["code"]),
                "facility_id": row_int(row, "facility_id"),
                "visited_on": str(row["visited_on"]),
                "inspector": str(row["inspector"]),
                "findings": row_int(row, "findings"),
                "major_findings": row_int(row, "major_findings"),
            }
        )
    return rows


def permit_return_report(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Permit returns still in draft, with tonnage and breaches."""
    rows: list[dict[str, object]] = []
    for row in rows_by_status(store, registry, "permit-return", ("draft",)):
        rows.append(
            {
                "code": str(row["code"]),
                "facility_id": row_int(row, "facility_id"),
                "permit_ref": str(row["permit_ref"]),
                "period_start": str(row["period_start"]),
                "period_end": str(row["period_end"]),
                "tonnes_kg": row_int(row, "tonnes_kg"),
                "breaches": row_int(row, "breaches"),
            }
        )
    return rows


def compliance_report(store: Store, registry: SpecRegistry, on_date: str) -> dict[str, object]:
    """Combined compliance picture for one date."""
    return {
        "accreditations": accreditation_report(store, registry, on_date),
        "evidence_balance": evidence_balance(store, registry),
        "return_shortfalls": return_shortfalls(store, registry),
        "submission_deadlines": submission_deadlines(store, registry, on_date),
        "obligations": obligation_report(store, registry),
        "open_visit_actions": visit_report(store, registry),
        "draft_permit_returns": permit_return_report(store, registry),
    }
