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
    book_value_cents,
    capex_ceiling_cents,
    depreciable_cents,
    depreciation_for_months,
    require_positive_cents,
    required_approval_level,
)
from sortmark.money import div_half_up
from sortmark.money import require_non_negative as _require_non_negative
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
    """Capitalise a completed project into a fixed asset.

    The asset cost is the project's exact spent total, owned by
    the project's cost centre and linked back to it. A project
    capitalises once: a second asset for the same project is a
    conflict, so spend can never be double-counted on the
    register.
    """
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
    """Post one straight-line depreciation entry for an asset.

    The charge comes from the exact schedule (remainder in the
    final period), clamped to the remaining life. Entry, asset
    accumulated total and months depreciated move in one
    transaction; reaching cost minus residual moves the asset to
    ``fully_depreciated`` in the same unit. A duplicate entry
    code rolls the asset back untouched.
    """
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
    """Dispose an asset, reporting exact gain or loss on disposal.

    Gain is proceeds minus net book value at disposal; a negative
    figure is a loss. Proceeds and date are stored with the
    transition in one transaction.
    """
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


def budget_variance_report(store: Store) -> list[dict[str, object]]:
    """Planned, actual and forecast per budget with exact variance.

    Closed lines are excluded. Variance basis points are null
    when nothing was planned, rather than a fabricated rate.
    """
    rows = store.query(
        "SELECT b.id AS budget_id, b.code AS budget_code, b.cost_centre_id, "
        "b.fiscal_year, b.status, COUNT(l.id) AS lines, "
        "COALESCE(SUM(l.planned_cents), 0) AS planned_cents, "
        "COALESCE(SUM(l.actual_cents), 0) AS actual_cents, "
        "COALESCE(SUM(l.forecast_cents), 0) AS forecast_cents "
        "FROM budgets b LEFT JOIN budget_lines l "
        "ON l.budget_id = b.id AND l.status != 'closed' "
        "GROUP BY b.id ORDER BY b.fiscal_year, b.code"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        planned = row_int(row, "planned_cents")
        actual = row_int(row, "actual_cents")
        forecast = row_int(row, "forecast_cents")
        report.append(
            {
                **row,
                "variance_cents": actual - planned,
                "variance_bp": (
                    div_half_up((actual - planned) * 10_000, planned) if planned > 0 else None
                ),
                "forecast_variance_cents": forecast - planned,
                "remaining_cents": forecast - actual,
            }
        )
    return report


def cost_centre_totals(store: Store) -> list[dict[str, object]]:
    """Budget, capex and asset totals per cost centre."""
    return store.query(
        "SELECT c.id AS cost_centre_id, c.code AS cost_centre_code, c.kind, c.status, "
        "c.allocation_weight_bp, "
        "(SELECT COUNT(*) FROM budgets b WHERE b.cost_centre_id = c.id) AS budgets, "
        "(SELECT COALESCE(SUM(l.planned_cents), 0) FROM budget_lines l "
        "JOIN budgets b ON b.id = l.budget_id WHERE b.cost_centre_id = c.id "
        "AND l.status != 'closed') AS planned_cents, "
        "(SELECT COALESCE(SUM(l.actual_cents), 0) FROM budget_lines l "
        "JOIN budgets b ON b.id = l.budget_id WHERE b.cost_centre_id = c.id "
        "AND l.status != 'closed') AS actual_cents, "
        "(SELECT COALESCE(SUM(p.spent_cents), 0) FROM capex_projects p "
        "WHERE p.cost_centre_id = c.id AND p.status != 'cancelled') AS capex_spent_cents, "
        "(SELECT COALESCE(SUM(a.cost_cents - a.accumulated_cents), 0) FROM fixed_assets a "
        "WHERE a.cost_centre_id = c.id AND a.status != 'disposed') AS book_value_cents "
        "FROM cost_centres c ORDER BY c.code"
    )


def accrual_summary(store: Store) -> list[dict[str, object]]:
    """Net posted accrual per kind: originals less reversal entries."""
    rows = store.query(
        "SELECT kind, COUNT(*) AS entries, "
        "SUM(CASE WHEN reversal_of_id IS NULL THEN amount_cents "
        "ELSE -amount_cents END) AS net_cents "
        "FROM accruals WHERE status = 'posted' GROUP BY kind ORDER BY kind"
    )
    return rows


def overdue_reversals(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Posted accruals whose planned reversal date has passed."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT id AS accrual_id, code, cost_centre_id, kind, amount_cents, "
        "accrued_on, reversal_on, "
        "CAST(julianday(?) - julianday(reversal_on) AS INTEGER) AS days_overdue "
        "FROM accruals WHERE status = 'posted' AND reversal_of_id IS NULL "
        "AND reversal_on != '' AND reversal_on < ? ORDER BY reversal_on, code",
        (on_date, on_date),
    )


def capex_pipeline(store: Store) -> list[dict[str, object]]:
    """Project count and requested/approved/spent per lifecycle status."""
    return store.query(
        "SELECT status, COUNT(*) AS projects, SUM(requested_cents) AS requested_cents, "
        "SUM(approved_cents) AS approved_cents, SUM(spent_cents) AS spent_cents "
        "FROM capex_projects GROUP BY status ORDER BY status"
    )


def capex_project_report(store: Store) -> list[dict[str, object]]:
    """Per-project approved, spent, remaining and utilisation bp."""
    rows = store.query(
        "SELECT id AS project_id, code, cost_centre_id, category, status, "
        "requested_cents, approved_cents, spent_cents, approval_level "
        "FROM capex_projects ORDER BY starts_on, code"
    )
    return [
        {
            **row,
            "remaining_cents": row_int(row, "approved_cents") - row_int(row, "spent_cents"),
            "utilisation_bp": (
                row_int(row, "spent_cents") * 10_000 // row_int(row, "approved_cents")
                if row_int(row, "approved_cents") > 0
                else 0
            ),
        }
        for row in rows
    ]


def asset_register(store: Store) -> list[dict[str, object]]:
    """Every asset with exact accumulated depreciation and book value."""
    rows = store.query(
        "SELECT id AS asset_id, code, cost_centre_id, capex_project_id, name, "
        "category, acquired_on, cost_cents, residual_cents, useful_life_months, "
        "accumulated_cents, months_depreciated, status "
        "FROM fixed_assets ORDER BY acquired_on, code"
    )
    return [
        {
            **row,
            "book_value_cents": row_int(row, "cost_cents") - row_int(row, "accumulated_cents"),
            "remaining_months": max(
                0, row_int(row, "useful_life_months") - row_int(row, "months_depreciated")
            ),
        }
        for row in rows
    ]


def depreciation_totals(store: Store) -> list[dict[str, object]]:
    """Posted depreciation cents per cost centre."""
    return store.query(
        "SELECT a.cost_centre_id, COUNT(*) AS entries, SUM(d.amount_cents) AS amount_cents "
        "FROM depreciation_entries d JOIN fixed_assets a ON a.id = d.asset_id "
        "WHERE d.status = 'posted' GROUP BY a.cost_centre_id ORDER BY a.cost_centre_id"
    )


def finance_summary(store: Store, *, on_date: str) -> dict[str, object]:
    """One-call finance picture for the report command."""
    require_date("on_date", on_date)
    return {
        "budgets": budget_variance_report(store),
        "cost_centres": cost_centre_totals(store),
        "accruals": accrual_summary(store),
        "overdue_reversals": overdue_reversals(store, on_date=on_date),
        "capex_pipeline": capex_pipeline(store),
        "capex_projects": capex_project_report(store),
        "assets": asset_register(store),
        "depreciation": depreciation_totals(store),
    }
