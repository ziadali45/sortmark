"""Finance CLI capex commands: submit through completion."""

from __future__ import annotations

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.finance_reports import (
    approve_capex,
    complete_capex,
    record_capex_spend,
    reject_capex,
    start_capex,
    submit_capex,
    void_capex_spend,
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
