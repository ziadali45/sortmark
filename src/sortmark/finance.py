"""Finance planning: budgets, accruals, capex, assets, forecasts.

Every figure is exact integer cents. Variance basis points round
half away from zero once through :func:`sortmark.money.div_half_up`;
cost allocation uses largest-remainder apportionment so shares sum
to the allocated total to the cent; straight-line depreciation
floors each month and puts the exact remainder in the final
period, so accumulated depreciation lands precisely on cost minus
residual. Multi-step operations (budget approval, accrual
reversal, capex spend, capitalisation, a depreciation run,
forecast revision) execute in one transaction and move records
only through their declared status transitions, so a refused step
leaves no half-posted finance record behind. Reports live in
:mod:`sortmark.finance_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import BP_WHOLE, div_half_up
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date, require_percent_bp


@dataclass(frozen=True)
class Variance:
    """Planned versus actual for one line or budget, in cents and bp.

    ``variance_cents`` is actual minus planned: positive is an
    overspend. ``variance_bp`` is that variance as basis points of
    the plan, half-up; ``spent_bp`` is actual as basis points of
    the plan, floored so consumption is never overstated.
    """

    planned_cents: int
    actual_cents: int
    variance_cents: int
    variance_bp: int
    spent_bp: int


def budget_variance(planned_cents: int, actual_cents: int) -> Variance:
    """Exact variance of actual against plan; plan must be positive."""
    _require_non_negative("planned_cents", planned_cents)
    _require_non_negative("actual_cents", actual_cents)
    if planned_cents == 0:
        raise ValidationError("planned_cents must be positive to measure variance")
    variance = actual_cents - planned_cents
    return Variance(
        planned_cents=planned_cents,
        actual_cents=actual_cents,
        variance_cents=variance,
        variance_bp=div_half_up(variance * BP_WHOLE, planned_cents),
        spent_bp=actual_cents * BP_WHOLE // planned_cents,
    )


def allocation_shares(total_cents: int, weights_bp: tuple[int, ...]) -> tuple[int, ...]:
    """Apportion ``total_cents`` by basis-point weights, exactly.

    Weights need not sum to 10000; they are normalised by their
    own sum. Each share floors, then the leftover cents go one
    each to the largest fractional remainders, ties broken by
    position, so the shares always sum to ``total_cents`` and a
    zero-weight centre receives exactly zero.
    """
    _require_non_negative("total_cents", total_cents)
    if not weights_bp:
        raise ValidationError("weights_bp must not be empty")
    weights = tuple(
        require_percent_bp(f"weights_bp[{index}]", weight)
        for index, weight in enumerate(weights_bp)
    )
    weight_total = sum(weights)
    if weight_total == 0:
        raise ValidationError("weights_bp must sum to a positive total")
    floors = [total_cents * weight // weight_total for weight in weights]
    remainders = [total_cents * weight % weight_total for weight in weights]
    leftover = total_cents - sum(floors)
    ranked = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for index in ranked[:leftover]:
        floors[index] += 1
    return tuple(floors)


def forecast_delta_cents(previous_cents: int, new_cents: int) -> int:
    """Signed forecast movement: positive means the outturn grew."""
    _require_non_negative("previous_cents", previous_cents)
    _require_non_negative("new_cents", new_cents)
    return new_cents - previous_cents


def depreciable_cents(cost_cents: int, residual_cents: int) -> int:
    """Cost less residual: the exact sum depreciation must reach."""
    _require_non_negative("cost_cents", cost_cents)
    _require_non_negative("residual_cents", residual_cents)
    if residual_cents > cost_cents:
        raise ValidationError("residual_cents cannot exceed cost_cents")
    return cost_cents - residual_cents


def straight_line_schedule(
    cost_cents: int, residual_cents: int, useful_life_months: int
) -> tuple[int, ...]:
    """Monthly straight-line charges summing to cost minus residual.

    Every month floors to ``depreciable // life`` and the final
    month carries the exact remainder, so no cent is lost or
    invented over the asset's life.
    """
    if isinstance(useful_life_months, bool) or not isinstance(useful_life_months, int):
        raise ValidationError("useful_life_months must be an integer")
    if useful_life_months < 1:
        raise ValidationError("useful_life_months must be at least 1")
    depreciable = depreciable_cents(cost_cents, residual_cents)
    monthly = depreciable // useful_life_months
    schedule = [monthly] * useful_life_months
    schedule[-1] += depreciable - monthly * useful_life_months
    return tuple(schedule)


def depreciation_for_months(
    cost_cents: int,
    residual_cents: int,
    useful_life_months: int,
    *,
    months_elapsed: int,
    months: int,
) -> int:
    """Charge for ``months`` starting after ``months_elapsed``.

    The window is clamped to the remaining life, so a run past
    the end of the schedule charges only what is left and a run
    on a fully depreciated asset charges exactly zero.
    """
    _require_non_negative("months_elapsed", months_elapsed)
    if isinstance(months, bool) or not isinstance(months, int) or months < 1:
        raise ValidationError("months must be a positive integer")
    schedule = straight_line_schedule(cost_cents, residual_cents, useful_life_months)
    return sum(schedule[months_elapsed : months_elapsed + months])


def book_value_cents(cost_cents: int, accumulated_cents: int) -> int:
    """Net book value; accumulated depreciation cannot exceed cost."""
    _require_non_negative("cost_cents", cost_cents)
    _require_non_negative("accumulated_cents", accumulated_cents)
    if accumulated_cents > cost_cents:
        raise ValidationError("accumulated_cents cannot exceed cost_cents")
    return cost_cents - accumulated_cents


MANAGER_LIMIT_CENTS = 500_000
"""Up to 5,000.00 a cost-centre manager may approve alone."""

DIRECTOR_LIMIT_CENTS = 5_000_000
"""Up to 50,000.00 needs a director; above that, the board."""

APPROVAL_RANK = {"manager": 1, "director": 2, "board": 3}


def required_approval_level(amount_cents: int) -> str:
    """Lowest approval level whose threshold covers ``amount_cents``."""
    _require_non_negative("amount_cents", amount_cents)
    if amount_cents <= MANAGER_LIMIT_CENTS:
        return "manager"
    if amount_cents <= DIRECTOR_LIMIT_CENTS:
        return "director"
    return "board"


def approval_covers(level: str, amount_cents: int) -> bool:
    """Whether ``level`` may approve ``amount_cents`` at the gate."""
    if level not in APPROVAL_RANK:
        raise ValidationError(f"approval level must be one of {', '.join(APPROVAL_RANK)}")
    return APPROVAL_RANK[level] >= APPROVAL_RANK[required_approval_level(amount_cents)]


def capex_ceiling_cents(requested_cents: int, contingency_bp: int) -> int:
    """Requested sum plus contingency, half-up: the approval ceiling."""
    _require_non_negative("requested_cents", requested_cents)
    require_percent_bp("contingency_bp", contingency_bp)
    return div_half_up(requested_cents * (BP_WHOLE + contingency_bp), BP_WHOLE)


def _rows(
    store: Store, registry: SpecRegistry, entity: str, field: str, value: int
) -> list[dict[str, object]]:
    return list_records(store, registry, entity, filters={field: value}, limit=1000)


def _require_positive(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{name} must be a positive integer")
    return value


def budget_blockers(store: Store, registry: SpecRegistry, budget_id: int) -> tuple[str, ...]:
    """Reasons a draft budget may not be approved.

    The plan must be internally exact: at least one line, every
    line still draft, planned lines summing to the budget total
    to the cent, and a period that does not end before it starts.
    """
    budget = get_record(store, registry, "budget", budget_id)
    blockers: list[str] = []
    if str(budget["status"]) != "draft":
        blockers.append(f"budget {budget['code']} is {budget['status']}, not draft")
    if str(budget["period_end"]) < str(budget["period_start"]):
        blockers.append(f"budget {budget['code']} period ends before it starts")
    lines = _rows(store, registry, "budget-line", "budget_id", budget_id)
    if not lines:
        blockers.append(f"budget {budget['code']} has no lines")
    planned = sum(row_int(line, "planned_cents") for line in lines)
    if lines and planned != row_int(budget, "total_cents"):
        blockers.append(
            f"budget {budget['code']} lines plan {planned} cents, "
            f"total is {row_int(budget, 'total_cents')} cents"
        )
    for line in lines:
        if str(line["status"]) != "draft":
            blockers.append(f"budget line {line['code']} is {line['status']}, not draft")
    return tuple(blockers)


def approve_budget(
    store: Store, registry: SpecRegistry, budget_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Approve a draft budget and activate its lines atomically.

    A line whose forecast was never set starts forecasting at its
    plan, so the forecast roll-up is meaningful from day one.
    """
    blockers = budget_blockers(store, registry, budget_id)
    if blockers:
        raise ConflictError("; ".join(blockers))
    with store.transaction():
        for line in _rows(store, registry, "budget-line", "budget_id", budget_id):
            if row_int(line, "forecast_cents") == 0 and row_int(line, "planned_cents") > 0:
                update_record(
                    store,
                    registry,
                    "budget-line",
                    row_int(line, "id"),
                    {"forecast_cents": row_int(line, "planned_cents")},
                    actor=actor,
                )
            transition_record(
                store, registry, "budget-line", row_int(line, "id"), "active", actor=actor
            )
        return transition_record(store, registry, "budget", budget_id, "approved", actor=actor)


def activate_budget(
    store: Store, registry: SpecRegistry, budget_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Move an approved budget to active; its centre must be active."""
    budget = get_record(store, registry, "budget", budget_id)
    centre = get_record(store, registry, "cost-centre", row_int(budget, "cost_centre_id"))
    if str(centre["status"]) != "active":
        raise ConflictError(f"cost centre {centre['code']} is {centre['status']}, not active")
    return transition_record(store, registry, "budget", budget_id, "active", actor=actor)


def record_actual(
    store: Store,
    registry: SpecRegistry,
    line_id: int,
    *,
    amount_cents: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Add actual spend to an active line of an active budget.

    Overspend is recorded, not refused: variance reporting exists
    to show it. Frozen and closed lines refuse new actuals.
    """
    _require_positive("amount_cents", amount_cents)
    line = get_record(store, registry, "budget-line", line_id)
    if str(line["status"]) != "active":
        raise ConflictError(f"budget line {line['code']} is {line['status']}, not active")
    budget = get_record(store, registry, "budget", row_int(line, "budget_id"))
    if str(budget["status"]) != "active":
        raise ConflictError(f"budget {budget['code']} is {budget['status']}, not active")
    return update_record(
        store,
        registry,
        "budget-line",
        line_id,
        {"actual_cents": row_int(line, "actual_cents") + amount_cents},
        actor=actor,
    )


def apply_forecast_revision(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    line_id: int,
    revised_on: str,
    reason: str,
    new_forecast_cents: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Restate one line's forecast, keeping the exact delta on record.

    The revision row is created and applied and the line updated
    in one transaction; a duplicate revision code rolls the line
    back to its previous forecast. Closed lines cannot be
    reforecast, and a forecast below actuals already spent is
    refused because the outturn cannot unspend money.
    """
    require_date("revised_on", revised_on)
    _require_non_negative("new_forecast_cents", new_forecast_cents)
    line = get_record(store, registry, "budget-line", line_id)
    if str(line["status"]) in ("draft", "closed"):
        raise ConflictError(f"budget line {line['code']} is {line['status']}, not reforecastable")
    if new_forecast_cents < row_int(line, "actual_cents"):
        raise ValidationError("new_forecast_cents cannot be below actual_cents already spent")
    previous = row_int(line, "forecast_cents")
    with store.transaction():
        revision = create_record(
            store,
            registry,
            "forecast-revision",
            {
                "code": code,
                "budget_id": row_int(line, "budget_id"),
                "budget_line_id": line_id,
                "revised_on": revised_on,
                "reason": reason,
                "previous_forecast_cents": previous,
                "new_forecast_cents": new_forecast_cents,
                "delta_cents": forecast_delta_cents(previous, new_forecast_cents),
            },
            actor=actor,
        )
        revision = transition_record(
            store, registry, "forecast-revision", row_int(revision, "id"), "applied", actor=actor
        )
        update_record(
            store,
            registry,
            "budget-line",
            line_id,
            {"forecast_cents": new_forecast_cents},
            actor=actor,
        )
    return revision


def forecast_rollup(store: Store, registry: SpecRegistry, budget_id: int) -> dict[str, object]:
    """Planned, actual and forecast totals for one budget, exact.

    Cancelled and closed lines are excluded; every other line
    counts. ``remaining_cents`` is forecast minus actual — what
    is still expected to be spent — and forecast variance is
    measured against the plan in cents and basis points.
    """
    budget = get_record(store, registry, "budget", budget_id)
    lines = [
        line
        for line in _rows(store, registry, "budget-line", "budget_id", budget_id)
        if str(line["status"]) != "closed"
    ]
    planned = sum(row_int(line, "planned_cents") for line in lines)
    actual = sum(row_int(line, "actual_cents") for line in lines)
    forecast = sum(row_int(line, "forecast_cents") for line in lines)
    return {
        "budget_id": budget_id,
        "budget_code": str(budget["code"]),
        "status": str(budget["status"]),
        "lines": len(lines),
        "planned_cents": planned,
        "actual_cents": actual,
        "forecast_cents": forecast,
        "remaining_cents": forecast - actual,
        "forecast_variance_cents": forecast - planned,
        "forecast_variance_bp": (
            div_half_up((forecast - planned) * BP_WHOLE, planned) if planned > 0 else 0
        ),
        "actual_variance_cents": actual - planned,
    }


def allocate_to_cost_centres(
    store: Store, registry: SpecRegistry, *, total_cents: int
) -> list[dict[str, object]]:
    """Split a shared cost across active centres by allocation weight.

    Shares come from :func:`allocation_shares`, so they sum to
    ``total_cents`` exactly even when weights do not sum to
    10000 bp. Inactive and closed centres take no share.
    """
    centres = [
        centre
        for centre in list_records(store, registry, "cost-centre", limit=1000)
        if str(centre["status"]) == "active"
    ]
    if not centres:
        raise ConflictError("no active cost centres to allocate to")
    weights = tuple(row_int(centre, "allocation_weight_bp") for centre in centres)
    shares = allocation_shares(total_cents, weights)
    return [
        {
            "cost_centre_id": row_int(centre, "id"),
            "cost_centre_code": str(centre["code"]),
            "weight_bp": weight,
            "share_cents": share,
        }
        for centre, weight, share in zip(centres, weights, shares, strict=True)
    ]


def post_accrual(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    cost_centre_id: int,
    description: str,
    amount_cents: int,
    accrued_on: str,
    kind: str = "expense",
    budget_line_id: int | None = None,
    reversal_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Post an accrual against an active cost centre.

    A tied budget line must belong to a budget of the same centre,
    so an accrual can never recognise cost against another
    centre's plan. The planned reversal date, when given, must
    not precede the accrual date.
    """
    _require_positive("amount_cents", amount_cents)
    require_date("accrued_on", accrued_on)
    if reversal_on:
        require_date("reversal_on", reversal_on)
        if reversal_on < accrued_on:
            raise ValidationError("reversal_on must not be before accrued_on")
    centre = get_record(store, registry, "cost-centre", cost_centre_id)
    if str(centre["status"]) != "active":
        raise ConflictError(f"cost centre {centre['code']} is {centre['status']}, not active")
    values: dict[str, object] = {
        "code": code,
        "cost_centre_id": cost_centre_id,
        "kind": kind,
        "description": description,
        "amount_cents": amount_cents,
        "accrued_on": accrued_on,
        "reversal_on": reversal_on,
    }
    if budget_line_id is not None:
        line = get_record(store, registry, "budget-line", budget_line_id)
        budget = get_record(store, registry, "budget", row_int(line, "budget_id"))
        if row_int(budget, "cost_centre_id") != cost_centre_id:
            raise ConflictError(f"budget line {line['code']} belongs to another cost centre")
        values["budget_line_id"] = budget_line_id
    return create_record(store, registry, "accrual", values, actor=actor)


def reverse_accrual(
    store: Store,
    registry: SpecRegistry,
    accrual_id: int,
    *,
    reversal_code: str,
    reversed_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Reverse a posted accrual with an equal opposite entry.

    One transaction: the reversal entry is created posted for the
    same amount, kind, centre and line, pointing back through
    ``reversal_of_id``; the original records ``reversed_on`` and
    moves to ``reversed``. A reversal entry cannot itself be
    reversed, and a duplicate reversal code rolls everything
    back, leaving the original posted.
    """
    require_date("reversed_on", reversed_on)
    accrual = get_record(store, registry, "accrual", accrual_id)
    if str(accrual["status"]) != "posted":
        raise ConflictError(f"accrual {accrual['code']} is {accrual['status']}, not posted")
    if accrual["reversal_of_id"] is not None:
        raise ConflictError(f"accrual {accrual['code']} is itself a reversal entry")
    if reversed_on < str(accrual["accrued_on"]):
        raise ValidationError("reversed_on must not be before accrued_on")
    values: dict[str, object] = {
        "code": reversal_code,
        "cost_centre_id": row_int(accrual, "cost_centre_id"),
        "kind": str(accrual["kind"]),
        "description": f"Reversal of {accrual['code']}",
        "amount_cents": row_int(accrual, "amount_cents"),
        "accrued_on": reversed_on,
        "reversal_of_id": accrual_id,
    }
    if accrual["budget_line_id"] is not None:
        values["budget_line_id"] = row_int(accrual, "budget_line_id")
    with store.transaction():
        reversal = create_record(store, registry, "accrual", values, actor=actor)
        update_record(
            store, registry, "accrual", accrual_id, {"reversed_on": reversed_on}, actor=actor
        )
        original = transition_record(
            store, registry, "accrual", accrual_id, "reversed", actor=actor
        )
    return {"accrual": original, "reversal": reversal}


def net_accrual_cents(rows: list[dict[str, object]]) -> int:
    """Net posted accrual: originals add, reversal entries subtract."""
    total = 0
    for row in rows:
        if str(row["status"]) != "posted":
            continue
        if row["reversal_of_id"] is None:
            total += row_int(row, "amount_cents")
        else:
            total -= row_int(row, "amount_cents")
    return total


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
    return transition_record(store, registry, "capex-project", project_id, "under_review", actor=actor)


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
    _require_positive("approved_cents", approved_cents)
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
    return transition_record(store, registry, "capex-project", project_id, "in_progress", actor=actor)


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
    _require_positive("amount_cents", amount_cents)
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
