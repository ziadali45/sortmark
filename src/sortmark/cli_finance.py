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
    add_domain_command(
        subparsers,
        "post-accrual",
        "post an accrual",
        (
            CommandArg("--code", required=True),
            CommandArg("--cost-centre-id", kind=int, required=True),
            CommandArg("--description", required=True),
            CommandArg("--amount-cents", kind=int, required=True),
            CommandArg("--accrued-on", required=True, help_text="ISO date"),
            CommandArg("--kind", default="expense"),
            CommandArg("--budget-line-id", kind=int),
            CommandArg("--reversal-on", default="", help_text="ISO date"),
        ),
        call_handler(
            post_accrual,
            "code",
            "cost_centre_id",
            "description",
            "amount_cents",
            "accrued_on",
            "kind",
            "budget_line_id",
            "reversal_on",
        ),
    )
    add_domain_command(
        subparsers,
        "reverse-accrual",
        "reverse a posted accrual",
        (
            CommandArg("--accrual-id", kind=int, required=True),
            CommandArg("--reversal-code", required=True),
            CommandArg("--reversed-on", required=True, help_text="ISO date"),
        ),
        id_handler(reverse_accrual, "accrual_id", "reversal_code", "reversed_on"),
    )


def _add_capex_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "submit-capex",
        "submit a capex project for review",
        (CommandArg("--project-id", kind=int, required=True),),
        id_handler(submit_capex, "project_id"),
    )
    add_domain_command(
        subparsers,
        "approve-capex",
        "approve a capex project",
        (
            CommandArg("--project-id", kind=int, required=True),
            CommandArg("--approved-cents", kind=int, required=True),
            CommandArg("--approval-level", required=True, help_text="manager director or board"),
        ),
        id_handler(approve_capex, "project_id", "approved_cents", "approval_level"),
    )
    add_domain_command(
        subparsers,
        "reject-capex",
        "reject a capex project",
        (CommandArg("--project-id", kind=int, required=True),),
        id_handler(reject_capex, "project_id"),
    )
    add_domain_command(
        subparsers,
        "start-capex",
        "start an approved capex project",
        (CommandArg("--project-id", kind=int, required=True),),
        id_handler(start_capex, "project_id"),
    )
    add_domain_command(
        subparsers,
        "record-capex-spend",
        "record capex spend",
        (
            CommandArg("--code", required=True),
            CommandArg("--project-id", kind=int, required=True),
            CommandArg("--description", required=True),
            CommandArg("--amount-cents", kind=int, required=True),
            CommandArg("--spent-on", required=True, help_text="ISO date"),
            CommandArg("--supplier-name", default=""),
        ),
        call_handler(
            record_capex_spend,
            "code",
            "project_id",
            "description",
            "amount_cents",
            "spent_on",
            "supplier_name",
        ),
    )
    add_domain_command(
        subparsers,
        "void-capex-spend",
        "void a capex spend",
        (CommandArg("--spend-id", kind=int, required=True),),
        id_handler(void_capex_spend, "spend_id"),
    )
    add_domain_command(
        subparsers,
        "complete-capex",
        "complete a capex project",
        (
            CommandArg("--project-id", kind=int, required=True),
            CommandArg("--ends-on", required=True, help_text="ISO date"),
        ),
        id_handler(complete_capex, "project_id", "ends_on"),
    )


def _finance_report(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return finance_summary(store, on_date=args.on_date)


def _add_asset_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "capitalise-capex",
        "capitalise a completed project as a fixed asset",
        (
            CommandArg("--code", required=True),
            CommandArg("--project-id", kind=int, required=True),
            CommandArg("--name", required=True),
            CommandArg("--acquired-on", required=True, help_text="ISO date"),
            CommandArg("--category", default="plant"),
            CommandArg("--residual-cents", kind=int, default=0),
            CommandArg("--useful-life-months", kind=int, default=60),
        ),
        call_handler(
            capitalise_capex,
            "code",
            "project_id",
            "name",
            "acquired_on",
            "category",
            "residual_cents",
            "useful_life_months",
        ),
    )
    add_domain_command(
        subparsers,
        "run-depreciation",
        "post a depreciation entry for an asset",
        (
            CommandArg("--code", required=True),
            CommandArg("--asset-id", kind=int, required=True),
            CommandArg("--period-start", required=True, help_text="ISO date"),
            CommandArg("--period-end", required=True, help_text="ISO date"),
            CommandArg("--months", kind=int, default=1),
        ),
        call_handler(
            run_depreciation,
            "code",
            "asset_id",
            "period_start",
            "period_end",
            "months",
        ),
    )
    add_domain_command(
        subparsers,
        "dispose-asset",
        "dispose a fixed asset",
        (
            CommandArg("--asset-id", kind=int, required=True),
            CommandArg("--proceeds-cents", kind=int, required=True),
            CommandArg("--disposed-on", required=True, help_text="ISO date"),
        ),
        id_handler(dispose_asset, "asset_id", "proceeds_cents", "disposed_on"),
    )
    add_domain_command(
        subparsers,
        "finance-report",
        "budget capex and asset report",
        (
            CommandArg(
                "--on", required=True, help_text="ISO date for overdue reversals", dest="on_date"
            ),
        ),
        _finance_report,
    )


def add_finance_commands(subparsers: SubParsers) -> None:
    """Register finance domain commands on the parser."""
    _add_budget_commands(subparsers)
    _add_forecast_commands(subparsers)
    _add_accrual_commands(subparsers)
    _add_capex_commands(subparsers)
    _add_asset_commands(subparsers)
