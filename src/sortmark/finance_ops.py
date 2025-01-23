"""Capital project and asset operations.

Split from :mod:`sortmark.finance_reports`, which keeps the
reports and re-exports these operations, so existing importers
are unchanged. Each operation runs in one transaction through
the declared status transitions, with exact cents from
:mod:`sortmark.finance`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.finance import (
    approval_covers,
    capex_ceiling_cents,
    require_positive_cents,
    required_approval_level,
)
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record

__all__ = [
    "approve_capex",
    "reject_capex",
    "start_capex",
    "submit_capex",
]


def _move_project(
    store: Store, registry: SpecRegistry, project_id: int, target: str, actor: str
) -> dict[str, object]:
    return transition_record(store, registry, "capex-project", project_id, target, actor=actor)


def submit_capex(
    store: Store, registry: SpecRegistry, project_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Submit a proposed project for review; unfunded projects and
    inactive centres never reach the gate."""
    project = get_record(store, registry, "capex-project", project_id)
    if row_int(project, "requested_cents") <= 0:
        raise ValidationError(f"capex project {project['code']} requests no funding")
    centre = get_record(store, registry, "cost-centre", row_int(project, "cost_centre_id"))
    if str(centre["status"]) != "active":
        raise ConflictError(f"cost centre {centre['code']} is {centre['status']}, not active")
    return _move_project(store, registry, project_id, "under_review", actor)


def approve_capex(
    store: Store,
    registry: SpecRegistry,
    project_id: int,
    *,
    approved_cents: int,
    approval_level: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Approve through the threshold gate: level must cover the sum
    (manager 5,000.00, director 50,000.00, board above) and the sum
    must fit the request-plus-contingency ceiling."""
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
        return _move_project(store, registry, project_id, "approved", actor)


def start_capex(
    store: Store, registry: SpecRegistry, project_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Start work on an approved capital project."""
    return _move_project(store, registry, project_id, "in_progress", actor)


def reject_capex(
    store: Store, registry: SpecRegistry, project_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Reject a project under review; rejected is terminal."""
    return _move_project(store, registry, project_id, "rejected", actor)
