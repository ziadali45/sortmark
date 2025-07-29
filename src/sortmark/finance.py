"""Finance planning: budgets, accruals and forecasts.

Every figure is exact integer cents; the pure variance,
allocation and depreciation arithmetic lives in
:mod:`sortmark.finance_rules` and is re-exported here.
Multi-step operations run in one transaction through the
declared status transitions. Capex, assets and reports live
in :mod:`sortmark.finance_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.finance_rules import Variance as Variance
from sortmark.finance_rules import allocation_shares as allocation_shares
from sortmark.finance_rules import book_value_cents as book_value_cents
from sortmark.finance_rules import budget_variance as budget_variance
from sortmark.finance_rules import depreciable_cents as depreciable_cents
from sortmark.finance_rules import depreciation_for_months as depreciation_for_months
from sortmark.finance_rules import forecast_delta_cents as forecast_delta_cents
from sortmark.finance_rules import straight_line_schedule as straight_line_schedule
from sortmark.money import BP_WHOLE, div_half_up
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date, require_percent_bp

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
    return list_all_records(store, registry, entity, filters={field: value})


def require_positive_cents(name: str, value: int) -> int:
    """A strictly positive integer-cent amount, or a typed error."""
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
    """Approve a draft budget and activate its lines atomically;
    unset forecasts start at plan."""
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
    """Add actual spend to an active line of an active budget;
    overspend is recorded, not refused."""
    require_positive_cents("amount_cents", amount_cents)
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
    """Restate one line's forecast with the exact delta on record,
    atomically; never below actuals already spent."""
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
    centres = rows_by_status(store, registry, "cost-centre", ("active",))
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
    require_positive_cents("amount_cents", amount_cents)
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
    """Net accrual: originals add (reversed ones included, cancelled
    by their reversal entry), reversal entries subtract, void excluded."""
    total = 0
    for row in rows:
        if str(row["status"]) == "void":
            continue
        if row["reversal_of_id"] is None:
            total += row_int(row, "amount_cents")
        else:
            total -= row_int(row, "amount_cents")
    return total
