"""Compliance operations: evidence issue, redemption, submissions.

Evidence balances move only through issue and redemption, each
in one transaction with its checks under the write lock, so a
kilogram of accredited tonnage cannot be evidenced twice. A
producer return totals its lines at submission and states its
shortfall rather than hiding it. Reports live in
:mod:`sortmark.compliance_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import kg_value_cents, ratio_bp, require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import days_between, require_date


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


def issue_evidence_note(
    store: Store,
    registry: SpecRegistry,
    accreditation_id: int,
    *,
    code: str,
    material_id: int,
    party_id: int,
    issued_on: str,
    quantity_kg: int,
    price_cents_per_tonne: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Issue an evidence note against an active accreditation.

    The accreditation's annual limit caps total issued tonnage;
    a note that would pass it refuses whole.
    """
    require_date("issued_on", issued_on)
    require_positive("quantity_kg", quantity_kg)
    require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    with store.transaction():
        accreditation = get_record(store, registry, "accreditation", accreditation_id)
        if str(accreditation["status"]) != "active":
            raise ConflictError(
                f"accreditation {accreditation['code']} is {accreditation['status']}"
            )
        if issued_on > str(accreditation["expires_on"]):
            raise ConflictError(f"accreditation {accreditation['code']} expired before issue")
        headroom = accreditation_headroom_kg(
            row_int(accreditation, "annual_limit_kg"), row_int(accreditation, "issued_kg")
        )
        if quantity_kg > headroom:
            raise ConflictError(
                f"accreditation {accreditation['code']} has {headroom} kg headroom, "
                f"cannot issue {quantity_kg} kg"
            )
        note = create_record(
            store,
            registry,
            "evidence-note",
            {
                "code": code,
                "accreditation_id": accreditation_id,
                "material_id": material_id,
                "party_id": party_id,
                "issued_on": issued_on,
                "quantity_kg": quantity_kg,
                "remaining_kg": quantity_kg,
                "price_cents_per_tonne": price_cents_per_tonne,
            },
            actor=actor,
        )
        updated = update_record(
            store,
            registry,
            "accreditation",
            accreditation_id,
            {"issued_kg": row_int(accreditation, "issued_kg") + quantity_kg},
            actor=actor,
        )
    return {
        "note": note,
        "accreditation": updated,
        "value_cents": evidence_value_cents(quantity_kg, price_cents_per_tonne),
    }


def redeem_evidence(
    store: Store,
    registry: SpecRegistry,
    note_id: int,
    *,
    return_line_id: int,
    quantity_kg: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Redeem evidence against a producer return line.

    Note remainder, line evidenced total and line shortfall move
    together; material must match between note and line.
    """
    require_positive("quantity_kg", quantity_kg)
    with store.transaction():
        note = get_record(store, registry, "evidence-note", note_id)
        if str(note["status"]) not in ("issued", "partially_redeemed"):
            raise ConflictError(f"evidence note {note['code']} is {note['status']}")
        if quantity_kg > row_int(note, "remaining_kg"):
            raise ConflictError(
                f"note {note['code']} has {note['remaining_kg']} kg remaining, "
                f"cannot redeem {quantity_kg} kg"
            )
        line = get_record(store, registry, "return-line", return_line_id)
        if row_int(line, "material_id") != row_int(note, "material_id"):
            raise ConflictError(f"return line {line['code']} is another material")
        remaining = row_int(note, "remaining_kg") - quantity_kg
        update_record(
            store, registry, "evidence-note", note_id, {"remaining_kg": remaining}, actor=actor
        )
        target = "redeemed" if remaining == 0 else "partially_redeemed"
        if str(note["status"]) != target:
            note = transition_record(store, registry, "evidence-note", note_id, target, actor=actor)
        evidenced = row_int(line, "evidenced_kg") + quantity_kg
        updated_line = update_record(
            store,
            registry,
            "return-line",
            return_line_id,
            {
                "evidenced_kg": evidenced,
                "shortfall_kg": shortfall_kg(row_int(line, "declared_kg"), evidenced),
            },
            actor=actor,
        )
    return {"note": note, "line": updated_line}
