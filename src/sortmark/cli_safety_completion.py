"""Safety CLI completion commands: inspections, drills, PPE, training."""

from __future__ import annotations

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    id_handler,
    values_handler,
)
from sortmark.safety_reports import (
    complete_inspection,
    complete_training,
    conduct_drill,
    issue_ppe,
)


def _add_completion_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "complete-inspection",
        "complete and score a safety inspection",
        (
            CommandArg("--inspection-id", kind=int, required=True),
            CommandArg("--completed-on", required=True, help_text="ISO date"),
            CommandArg("--items-total", kind=int, required=True),
            CommandArg("--items-passed", kind=int, required=True),
        ),
        id_handler(
            complete_inspection, "inspection_id", "completed_on", "items_total", "items_passed"
        ),
    )
    add_domain_command(
        subparsers,
        "conduct-drill",
        "conduct a safety drill",
        (
            CommandArg("--drill-id", kind=int, required=True),
            CommandArg("--conducted-on", required=True, help_text="ISO date"),
            CommandArg("--participants", kind=int, required=True),
        ),
        id_handler(conduct_drill, "drill_id", "conducted_on", "participants"),
    )
    add_domain_command(
        subparsers,
        "issue-ppe",
        "issue PPE to an active user",
        (
            CommandArg("--code", required=True),
            CommandArg("--user-id", kind=int, required=True),
            CommandArg("--facility-id", kind=int),
            CommandArg("--item", required=True),
            CommandArg("--quantity", kind=int, default=1),
            CommandArg("--unit-cost-cents", kind=int, default=0),
            CommandArg("--issued-on", required=True, help_text="ISO date"),
            CommandArg("--expires-on", default=""),
        ),
        values_handler(
            issue_ppe,
            "code",
            "user_id",
            "facility_id",
            "item",
            "quantity",
            "unit_cost_cents",
            "issued_on",
            "expires_on",
        ),
    )
    add_domain_command(
        subparsers,
        "complete-training",
        "record a safety training result",
        (
            CommandArg("--training-id", kind=int, required=True),
            CommandArg("--completed-on", required=True, help_text="ISO date"),
            CommandArg("--expires-on", required=True, help_text="ISO date"),
            CommandArg("--score-bp", kind=int, required=True),
        ),
        id_handler(complete_training, "training_id", "completed_on", "expires_on", "score_bp"),
    )
