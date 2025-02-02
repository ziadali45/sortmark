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
    book_value_cents,
    capex_ceiling_cents,
    depreciable_cents,
    depreciation_for_months,
    require_positive_cents,
    required_approval_level,
)
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

__all__ = [
    "approve_capex",
    "capitalise_capex",
    "complete_capex",
    "dispose_asset",
    "record_capex_spend",
    "reject_capex",
    "run_depreciation",
    "start_capex",
    "submit_capex",
    "void_capex_spend",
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
    """Record spend within approval, atomically; spend past the
    approved sum is refused whole."""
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
    """Complete an in-progress project that has spent; stamps
    ``ends_on`` and freezes spend."""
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
        return _move_project(store, registry, project_id, "completed", actor)


def capitalise_capex(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    project_id: int,
    name: str,
    acquired_on: str,
    category: str = "plant",
    residual_cents: int = 0,
    useful_life_months: int = 60,
    actor: str = "cli",
) -> dict[str, object]:
    """Capitalise a completed project at its exact spent total;
    a project capitalises once, never double-counted."""
    require_date("acquired_on", acquired_on)
    project = get_record(store, registry, "capex-project", project_id)
    if str(project["status"]) != "completed":
        raise ConflictError(
            f"capex project {project['code']} is {project['status']}, not completed"
        )
    existing = store.query_one(
        "SELECT id FROM fixed_assets WHERE capex_project_id = ?", (project_id,)
    )
    if existing is not None:
        raise ConflictError(f"capex project {project['code']} is already capitalised")
    cost = row_int(project, "spent_cents")
    depreciable_cents(cost, residual_cents)
    return create_record(
        store,
        registry,
        "fixed-asset",
        {
            "code": code,
            "cost_centre_id": row_int(project, "cost_centre_id"),
            "capex_project_id": project_id,
            "name": name,
            "category": category,
            "acquired_on": acquired_on,
            "cost_cents": cost,
            "residual_cents": residual_cents,
            "useful_life_months": useful_life_months,
        },
        actor=actor,
    )


def run_depreciation(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    asset_id: int,
    period_start: str,
    period_end: str,
    months: int = 1,
    actor: str = "cli",
) -> dict[str, object]:
    """Post one straight-line entry, atomically; reaching cost
    minus residual fully depreciates the asset in the same unit."""
    require_date("period_start", period_start)
    require_date("period_end", period_end)
    if period_end < period_start:
        raise ValidationError("period_end must not be before period_start")
    asset = get_record(store, registry, "fixed-asset", asset_id)
    if str(asset["status"]) != "in_service":
        raise ConflictError(f"fixed asset {asset['code']} is {asset['status']}, not in_service")
    life = row_int(asset, "useful_life_months")
    elapsed = row_int(asset, "months_depreciated")
    if elapsed >= life:
        raise ConflictError(f"fixed asset {asset['code']} has no life remaining")
    amount = depreciation_for_months(
        row_int(asset, "cost_cents"),
        row_int(asset, "residual_cents"),
        life,
        months_elapsed=elapsed,
        months=months,
    )
    accumulated = row_int(asset, "accumulated_cents") + amount
    months_after = min(life, elapsed + months)
    with store.transaction():
        entry = create_record(
            store,
            registry,
            "depreciation-entry",
            {
                "code": code,
                "asset_id": asset_id,
                "period_start": period_start,
                "period_end": period_end,
                "months": months_after - elapsed,
                "amount_cents": amount,
                "accumulated_after_cents": accumulated,
                "book_value_after_cents": book_value_cents(
                    row_int(asset, "cost_cents"), accumulated
                ),
            },
            actor=actor,
        )
        update_record(
            store,
            registry,
            "fixed-asset",
            asset_id,
            {"accumulated_cents": accumulated, "months_depreciated": months_after},
            actor=actor,
        )
        if accumulated >= depreciable_cents(
            row_int(asset, "cost_cents"), row_int(asset, "residual_cents")
        ):
            transition_record(
                store, registry, "fixed-asset", asset_id, "fully_depreciated", actor=actor
            )
    return entry


def dispose_asset(
    store: Store,
    registry: SpecRegistry,
    asset_id: int,
    *,
    proceeds_cents: int,
    disposed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispose an asset; gain is proceeds minus book value."""
    _require_non_negative("proceeds_cents", proceeds_cents)
    require_date("disposed_on", disposed_on)
    asset = get_record(store, registry, "fixed-asset", asset_id)
    if str(asset["status"]) == "disposed":
        raise ConflictError(f"fixed asset {asset['code']} is already disposed")
    if disposed_on < str(asset["acquired_on"]):
        raise ValidationError("disposed_on must not be before acquired_on")
    book = book_value_cents(row_int(asset, "cost_cents"), row_int(asset, "accumulated_cents"))
    with store.transaction():
        update_record(
            store,
            registry,
            "fixed-asset",
            asset_id,
            {"disposal_proceeds_cents": proceeds_cents, "disposed_on": disposed_on},
            actor=actor,
        )
        disposed = transition_record(
            store, registry, "fixed-asset", asset_id, "disposed", actor=actor
        )
    return {
        "asset": disposed,
        "book_value_cents": book,
        "gain_loss_cents": proceeds_cents - book,
    }
