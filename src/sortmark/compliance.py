"""Compliance operations: evidence issue, redemption, submissions.

Evidence balances move only through issue and redemption, each
in one transaction with its checks under the write lock, so a
kilogram of accredited tonnage cannot be evidenced twice. A
producer return totals its lines at submission and states its
shortfall rather than hiding it. Reports live in
:mod:`sortmark.compliance_reports`.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import kg_value_cents, ratio_bp, require_non_negative, require_positive
from sortmark.validation import days_between


def evidence_value_cents(quantity_kg: int, price_cents_per_tonne: int) -> int:
    """Value of an evidence quantity at its per-tonne price."""
    require_non_negative("quantity_kg", quantity_kg)
    require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    return kg_value_cents(quantity_kg, price_cents_per_tonne)


def shortfall_kg(declared_kg: int, evidenced_kg: int) -> int:
    """Declared tonnage still without evidence, never negative."""
    require_non_negative("declared_kg", declared_kg)
    require_non_negative("evidenced_kg", evidenced_kg)
    return max(0, declared_kg - evidenced_kg)


def evidenced_bp(evidenced_kg: int, declared_kg: int) -> int:
    """Evidenced share of a declaration in basis points."""
    require_non_negative("evidenced_kg", evidenced_kg)
    require_non_negative("declared_kg", declared_kg)
    if declared_kg == 0:
        return 0
    return ratio_bp(evidenced_kg, declared_kg)


def fulfilment_bp(fulfilled_kg: int, obligation_kg: int) -> int:
    """Fulfilled share of an obligation in basis points."""
    require_non_negative("fulfilled_kg", fulfilled_kg)
    require_positive("obligation_kg", obligation_kg)
    return ratio_bp(fulfilled_kg, obligation_kg)


def accreditation_headroom_kg(annual_limit_kg: int, issued_kg: int) -> int:
    """Evidence tonnage an accreditation may still issue."""
    require_non_negative("annual_limit_kg", annual_limit_kg)
    require_non_negative("issued_kg", issued_kg)
    if issued_kg > annual_limit_kg:
        raise ValidationError("issued_kg cannot exceed annual_limit_kg")
    return annual_limit_kg - issued_kg


def expiry_standing(expires_on: str, on_date: str) -> str:
    """Accreditation expiry standing: expired, expiring or ok."""
    days = days_between("on_date", on_date, "expires_on", expires_on)
    if days < 0:
        return "expired"
    if days <= 90:
        return "expiring"
    return "ok"


def submission_late_days(due_on: str, submitted_on: str) -> int:
    """Whole days a submission was late, never negative."""
    return max(0, days_between("due_on", due_on, "submitted_on", submitted_on))


def visit_outcome(findings: int, major_findings: int) -> str:
    """Regulator visit outcome from its findings."""
    require_non_negative("findings", findings)
    require_non_negative("major_findings", major_findings)
    if major_findings > findings:
        raise ValidationError("major_findings cannot exceed findings")
    if major_findings > 0:
        return "actions_open"
    return "completed"
