"""Finance CLI commands: budgets, accruals, capex, assets, forecasts.

Entity groups (``cli_common``) cover record CRUD for cost
centres, budgets, lines, accruals, projects, spends, assets,
depreciation entries and forecast revisions; the commands here
run the gated domain operations on top, so nothing in
:mod:`sortmark.finance` or :mod:`sortmark.finance_reports` is
library-only. Write commands need ``finance.write``; read-only
roll-ups and reports need ``report.view``. Every handler returns
JSON-serialisable data and records ``--actor`` in the audit log
through the domain functions.

The command surface mirrors the finance workflow in order:
approve and activate a budget, record actuals against its lines,
restate forecasts and read the roll-up, split shared costs across
cost centres, post and reverse accruals, submit and approve
capital projects through their threshold gates, record and void
spend, complete and capitalise projects, run depreciation,
dispose assets, and read the combined finance report. Amounts on
the command line are always integer cents, never decimal money,
so a typed figure cannot round differently from a stored one.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.finance import (
    activate_budget,
    allocate_to_cost_centres,
    apply_forecast_revision,
    approve_budget,
    budget_blockers,
    forecast_rollup,
    post_accrual,
    record_actual,
    reverse_accrual,
)
from sortmark.finance_reports import (
    approve_capex,
    capitalise_capex,
    complete_capex,
    dispose_asset,
    finance_summary,
    record_capex_spend,
    reject_capex,
    run_depreciation,
    start_capex,
    submit_capex,
    void_capex_spend,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store

FINANCE_COMMAND_PERMISSIONS = {
    "approve-budget": "finance.write",
    "activate-budget": "finance.write",
    "budget-blockers": "report.view",
    "record-actual": "finance.write",
    "apply-forecast-revision": "finance.write",
    "forecast-rollup": "report.view",
    "allocate-costs": "report.view",
    "post-accrual": "finance.write",
    "reverse-accrual": "finance.write",
    "submit-capex": "finance.write",
    "approve-capex": "finance.write",
    "reject-capex": "finance.write",
    "start-capex": "finance.write",
    "record-capex-spend": "finance.write",
    "void-capex-spend": "finance.write",
    "complete-capex": "finance.write",
    "capitalise-capex": "finance.write",
    "run-depreciation": "finance.write",
    "dispose-asset": "finance.write",
    "finance-report": "report.view",
}


def _budget_blockers(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"blockers": list(budget_blockers(store, registry, args.budget_id))}


def _add_budget_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "approve-budget",
        "approve a draft budget",
        (CommandArg("--budget-id", kind=int, required=True),),
        id_handler(approve_budget, "budget_id"),
    )
    add_domain_command(
        subparsers,
        "activate-budget",
        "activate an approved budget",
        (CommandArg("--budget-id", kind=int, required=True),),
        id_handler(activate_budget, "budget_id"),
    )
    add_domain_command(
        subparsers,
        "budget-blockers",
        "list why a budget cannot be approved",
        (CommandArg("--budget-id", kind=int, required=True),),
        _budget_blockers,
    )
    add_domain_command(
        subparsers,
        "record-actual",
        "record actual spend on a line",
        (
            CommandArg("--line-id", kind=int, required=True),
            CommandArg("--amount-cents", kind=int, required=True),
        ),
        id_handler(record_actual, "line_id", "amount_cents"),
    )


def _forecast_rollup(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return forecast_rollup(store, registry, args.budget_id)


def _allocate_costs(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"allocations": allocate_to_cost_centres(store, registry, total_cents=args.total_cents)}


def _add_forecast_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "apply-forecast-revision",
        "restate a budget line forecast",
        (
            CommandArg("--code", required=True),
            CommandArg("--line-id", kind=int, required=True),
            CommandArg("--revised-on", required=True, help_text="ISO date"),
            CommandArg("--reason", required=True),
            CommandArg("--new-forecast-cents", kind=int, required=True),
        ),
        call_handler(
            apply_forecast_revision,
            "code",
            "line_id",
            "revised_on",
            "reason",
            "new_forecast_cents",
        ),
    )
    add_domain_command(
        subparsers,
        "forecast-rollup",
        "planned actual forecast totals",
        (CommandArg("--budget-id", kind=int, required=True),),
        _forecast_rollup,
    )
    add_domain_command(
        subparsers,
        "allocate-costs",
        "split a shared cost across active cost centres",
        (CommandArg("--total-cents", kind=int, required=True),),
        _allocate_costs,
    )


def _add_accrual_commands(subparsers: SubParsers) -> None:
    post = subparsers.add_parser("post-accrual", help="post an accrual")
    post.add_argument("--code", required=True)
    post.add_argument("--cost-centre-id", type=int, required=True)
    post.add_argument("--description", required=True)
    post.add_argument("--amount-cents", type=int, required=True)
    post.add_argument("--accrued-on", required=True, help="ISO date")
    post.add_argument("--kind", default="expense")
    post.add_argument("--budget-line-id", type=int, default=None)
    post.add_argument("--reversal-on", default="", help="ISO date")
    post.set_defaults(
        handler=lambda store, reg, args: post_accrual(
            store,
            reg,
            code=args.code,
            cost_centre_id=args.cost_centre_id,
            description=args.description,
            amount_cents=args.amount_cents,
            accrued_on=args.accrued_on,
            kind=args.kind,
            budget_line_id=args.budget_line_id,
            reversal_on=args.reversal_on,
            actor=args.actor,
        )
    )
    reverse = subparsers.add_parser("reverse-accrual", help="reverse a posted accrual")
    reverse.add_argument("--accrual-id", type=int, required=True)
    reverse.add_argument("--reversal-code", required=True)
    reverse.add_argument("--reversed-on", required=True, help="ISO date")
    reverse.set_defaults(
        handler=lambda store, reg, args: reverse_accrual(
            store,
            reg,
            args.accrual_id,
            reversal_code=args.reversal_code,
            reversed_on=args.reversed_on,
            actor=args.actor,
        )
    )


def _add_capex_commands(subparsers: SubParsers) -> None:
    submit = subparsers.add_parser("submit-capex", help="submit a capex project for review")
    submit.add_argument("--project-id", type=int, required=True)
    submit.set_defaults(
        handler=lambda store, reg, args: submit_capex(store, reg, args.project_id, actor=args.actor)
    )
    approve = subparsers.add_parser("approve-capex", help="approve a capex project")
    approve.add_argument("--project-id", type=int, required=True)
    approve.add_argument("--approved-cents", type=int, required=True)
    approve.add_argument("--approval-level", required=True, help="manager director or board")
    approve.set_defaults(
        handler=lambda store, reg, args: approve_capex(
            store,
            reg,
            args.project_id,
            approved_cents=args.approved_cents,
            approval_level=args.approval_level,
            actor=args.actor,
        )
    )
    reject = subparsers.add_parser("reject-capex", help="reject a capex project")
    reject.add_argument("--project-id", type=int, required=True)
    reject.set_defaults(
        handler=lambda store, reg, args: reject_capex(store, reg, args.project_id, actor=args.actor)
    )
    start = subparsers.add_parser("start-capex", help="start an approved capex project")
    start.add_argument("--project-id", type=int, required=True)
    start.set_defaults(
        handler=lambda store, reg, args: start_capex(store, reg, args.project_id, actor=args.actor)
    )
    spend = subparsers.add_parser("record-capex-spend", help="record capex spend")
    spend.add_argument("--code", required=True)
    spend.add_argument("--project-id", type=int, required=True)
    spend.add_argument("--description", required=True)
    spend.add_argument("--amount-cents", type=int, required=True)
    spend.add_argument("--spent-on", required=True, help="ISO date")
    spend.add_argument("--supplier-name", default="")
    spend.set_defaults(
        handler=lambda store, reg, args: record_capex_spend(
            store,
            reg,
            code=args.code,
            project_id=args.project_id,
            description=args.description,
            amount_cents=args.amount_cents,
            spent_on=args.spent_on,
            supplier_name=args.supplier_name,
            actor=args.actor,
        )
    )
    void = subparsers.add_parser("void-capex-spend", help="void a capex spend")
    void.add_argument("--spend-id", type=int, required=True)
    void.set_defaults(
        handler=lambda store, reg, args: void_capex_spend(
            store, reg, args.spend_id, actor=args.actor
        )
    )
    complete = subparsers.add_parser("complete-capex", help="complete a capex project")
    complete.add_argument("--project-id", type=int, required=True)
    complete.add_argument("--ends-on", required=True, help="ISO date")
    complete.set_defaults(
        handler=lambda store, reg, args: complete_capex(
            store, reg, args.project_id, ends_on=args.ends_on, actor=args.actor
        )
    )


def _add_asset_commands(subparsers: SubParsers) -> None:
    capitalise = subparsers.add_parser(
        "capitalise-capex", help="capitalise a completed project as a fixed asset"
    )
    capitalise.add_argument("--code", required=True)
    capitalise.add_argument("--project-id", type=int, required=True)
    capitalise.add_argument("--name", required=True)
    capitalise.add_argument("--acquired-on", required=True, help="ISO date")
    capitalise.add_argument("--category", default="plant")
    capitalise.add_argument("--residual-cents", type=int, default=0)
    capitalise.add_argument("--useful-life-months", type=int, default=60)
    capitalise.set_defaults(
        handler=lambda store, reg, args: capitalise_capex(
            store,
            reg,
            code=args.code,
            project_id=args.project_id,
            name=args.name,
            acquired_on=args.acquired_on,
            category=args.category,
            residual_cents=args.residual_cents,
            useful_life_months=args.useful_life_months,
            actor=args.actor,
        )
    )
    depreciate = subparsers.add_parser(
        "run-depreciation", help="post a depreciation entry for an asset"
    )
    depreciate.add_argument("--code", required=True)
    depreciate.add_argument("--asset-id", type=int, required=True)
    depreciate.add_argument("--period-start", required=True, help="ISO date")
    depreciate.add_argument("--period-end", required=True, help="ISO date")
    depreciate.add_argument("--months", type=int, default=1)
    depreciate.set_defaults(
        handler=lambda store, reg, args: run_depreciation(
            store,
            reg,
            code=args.code,
            asset_id=args.asset_id,
            period_start=args.period_start,
            period_end=args.period_end,
            months=args.months,
            actor=args.actor,
        )
    )
    dispose = subparsers.add_parser("dispose-asset", help="dispose a fixed asset")
    dispose.add_argument("--asset-id", type=int, required=True)
    dispose.add_argument("--proceeds-cents", type=int, required=True)
    dispose.add_argument("--disposed-on", required=True, help="ISO date")
    dispose.set_defaults(
        handler=lambda store, reg, args: dispose_asset(
            store,
            reg,
            args.asset_id,
            proceeds_cents=args.proceeds_cents,
            disposed_on=args.disposed_on,
            actor=args.actor,
        )
    )
    report = subparsers.add_parser("finance-report", help="budget capex and asset report")
    report.add_argument("--on", required=True, help="ISO date for overdue reversals")
    report.set_defaults(handler=lambda store, reg, args: finance_summary(store, on_date=args.on))


def add_finance_commands(subparsers: SubParsers) -> None:
    """Register finance domain commands on the parser."""
    _add_budget_commands(subparsers)
    _add_forecast_commands(subparsers)
    _add_accrual_commands(subparsers)
    _add_capex_commands(subparsers)
    _add_asset_commands(subparsers)
