"""Capital project operations, asset lifecycle and finance reports.

Capex approval, spend, completion, capitalisation, depreciation
runs and disposal are the periodic operations that move capital
money; each runs in one transaction through the declared status
transitions, with exact cents from :mod:`sortmark.finance`. The
reports below aggregate in SQL and only divide in Python, so a
reported variance or utilisation rate reproduces from stored
totals. Void spends and void depreciation entries never count
toward a total.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.finance import (
    approval_covers,
    capex_ceiling_cents,
    require_positive_cents,
    required_approval_level,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def submit_capex(
    store: Store, registry: SpecRegistry, project_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Submit a proposed capital project for approval review.

    A project asking for nothing, or owned by a centre that is
    not active, never reaches the approval gate.
    """
    project = get_record(store, registry, "capex-project", project_id)
    if row_int(project, "requested_cents") <= 0:
        raise ValidationError(f"capex project {project['code']} requests no funding")
    centre = get_record(store, registry, "cost-centre", row_int(project, "cost_centre_id"))
    if str(centre["status"]) != "active":
        raise ConflictError(f"cost centre {centre['code']} is {centre['status']}, not active")
    return transition_record(
        store, registry, "capex-project", project_id, "under_review", actor=actor
    )


def approve_capex(
    store: Store,
    registry: SpecRegistry,
    project_id: int,
    *,
    approved_cents: int,
    approval_level: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Approve a project under review through the threshold gate.

    The approver's level must cover the approved sum (manager to
    5,000.00, director to 50,000.00, board above), and the sum
    may not exceed the request plus its contingency ceiling.
    The approved sum and level are stored with the transition in
    one transaction.
    """
    require_positive_cents("approved_cents", approved_cents)
    project = get_record(store, registry, "capex-project", project_id)
    if str(project["status"]) != "under_review":
        raise ConflictError(
            f"capex project {project['code']} is {project['status']}, not under_review"
        )
    ceiling = capex_ceiling_cents(
        row_int(project, "requested_cents"), row_int(project, "contingency_bp")
    )
    if approved_cents > ceiling:
        raise ConflictError(
            f"approved {approved_cents} cents exceeds ceiling {ceiling} cents "
            f"for project {project['code']}"
        )
    if not approval_covers(approval_level, approved_cents):
        raise ConflictError(
            f"{approval_level} cannot approve {approved_cents} cents; "
            f"needs {required_approval_level(approved_cents)}"
        )
    with store.transaction():
        update_record(
            store,
            registry,
            "capex-project",
            project_id,
            {"approved_cents": approved_cents, "approval_level": approval_level},
            actor=actor,
        )
        return transition_record(
            store, registry, "capex-project", project_id, "approved", actor=actor
        )


def start_capex(
    store: Store, registry: SpecRegistry, project_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Start work on an approved capital project."""
    return transition_record(
        store, registry, "capex-project", project_id, "in_progress", actor=actor
    )


def reject_capex(
    store: Store, registry: SpecRegistry, project_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Reject a project under review; rejected is terminal."""
    return transition_record(store, registry, "capex-project", project_id, "rejected", actor=actor)


def record_capex_spend(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    project_id: int,
    description: str,
    amount_cents: int,
    spent_on: str,
    supplier_name: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Record spend against an in-progress project, within approval.

    The spend row and the project's running ``spent_cents`` move
    in one transaction. Spend that would take the project past
    its approved sum is refused whole — the gate is the approved
    figure, not the original request.
    """
    require_positive_cents("amount_cents", amount_cents)
    require_date("spent_on", spent_on)
    project = get_record(store, registry, "capex-project", project_id)
    if str(project["status"]) != "in_progress":
        raise ConflictError(
            f"capex project {project['code']} is {project['status']}, not in_progress"
        )
    spent = row_int(project, "spent_cents") + amount_cents
    if spent > row_int(project, "approved_cents"):
        raise ConflictError(
            f"spend would take project {project['code']} to {spent} cents, "
            f"past approved {row_int(project, 'approved_cents')} cents"
        )
    with store.transaction():
        spend = create_record(
            store,
            registry,
            "capex-spend",
            {
                "code": code,
                "project_id": project_id,
                "description": description,
                "amount_cents": amount_cents,
                "spent_on": spent_on,
                "supplier_name": supplier_name,
            },
            actor=actor,
        )
        update_record(
            store, registry, "capex-project", project_id, {"spent_cents": spent}, actor=actor
        )
    return spend


def void_capex_spend(
    store: Store, registry: SpecRegistry, spend_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Void a spend and take its amount back off the project total."""
    spend = get_record(store, registry, "capex-spend", spend_id)
    if str(spend["status"]) == "void":
        raise ConflictError(f"capex spend {spend['code']} is already void")
    project = get_record(store, registry, "capex-project", row_int(spend, "project_id"))
    if str(project["status"]) == "completed":
        raise ConflictError(f"capex project {project['code']} is completed; spend is final")
    with store.transaction():
        voided = transition_record(store, registry, "capex-spend", spend_id, "void", actor=actor)
        update_record(
            store,
            registry,
            "capex-project",
            row_int(project, "id"),
            {"spent_cents": row_int(project, "spent_cents") - row_int(spend, "amount_cents")},
            actor=actor,
        )
    return voided


def complete_capex(
    store: Store,
    registry: SpecRegistry,
    project_id: int,
    *,
    ends_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete an in-progress project that has actually spent.

    Completion stamps ``ends_on`` and freezes spend; capitalising
    the result into a fixed asset is a separate, explicit step.
    """
    require_date("ends_on", ends_on)
    project = get_record(store, registry, "capex-project", project_id)
    if str(project["status"]) != "in_progress":
        raise ConflictError(
            f"capex project {project['code']} is {project['status']}, not in_progress"
        )
    if row_int(project, "spent_cents") <= 0:
        raise ConflictError(f"capex project {project['code']} has spent nothing to complete")
    if ends_on < str(project["starts_on"]):
        raise ValidationError("ends_on must not be before starts_on")
    with store.transaction():
        update_record(
            store, registry, "capex-project", project_id, {"ends_on": ends_on}, actor=actor
        )
        return transition_record(
            store, registry, "capex-project", project_id, "completed", actor=actor
        )
