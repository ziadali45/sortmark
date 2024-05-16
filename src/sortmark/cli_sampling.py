"""Sampling CLI commands: plans, events and the missed sweep.

Handlers return JSON-serialisable data and record ``--actor``
through the domain functions in :mod:`sortmark.inbound_sampling`.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
    values_handler,
)
from sortmark.inbound_sampling import (
    activate_sampling_plan,
    assign_sampling_event,
    collect_sampling_event,
    create_sampling_plan,
    schedule_sampling_events,
    sweep_missed_sampling_events,
    verify_sampling_event,
    waive_sampling_event,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _schedule_sampling(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "events": schedule_sampling_events(
            store,
            registry,
            args.plan_id,
            code_prefix=args.code_prefix,
            start_on=args.start_on,
            actor=args.actor,
        )
    }


def add_sampling_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "create-sampling-plan",
        "create a band-sized plan",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--material-id", kind=int, required=True),
            CommandArg("--party-id", kind=int),
            CommandArg("--expected-period-kg", kind=int, required=True),
            CommandArg("--period-days", kind=int, default=30),
            CommandArg("--min-load-kg", kind=int, default=0),
        ),
        values_handler(
            create_sampling_plan,
            "code",
            "facility_id",
            "material_id",
            "party_id",
            "expected_period_kg",
            "period_days",
            "min_load_kg",
        ),
    )
    add_domain_command(
        subparsers,
        "activate-sampling-plan",
        "activate a sampling plan",
        (CommandArg("--plan-id", kind=int, required=True),),
        id_handler(activate_sampling_plan, "plan_id"),
    )
    add_domain_command(
        subparsers,
        "schedule-sampling",
        "schedule a period of samples",
        (
            CommandArg("--plan-id", kind=int, required=True),
            CommandArg("--code-prefix", required=True),
            CommandArg("--start-on", required=True, help_text="ISO date"),
        ),
        _schedule_sampling,
    )
    add_domain_command(
        subparsers,
        "assign-sample",
        "assign one sampling event",
        (
            CommandArg("--code", required=True),
            CommandArg("--plan-id", kind=int, required=True),
            CommandArg("--due-on", required=True, help_text="ISO date"),
            CommandArg("--load-id", kind=int),
        ),
        call_handler(assign_sampling_event, "code", "plan_id", "due_on", "load_id"),
    )
    collect = subparsers.add_parser("collect-sample", help="collect a sampling event")
    collect.add_argument("--event-id", type=int, required=True)
    collect.add_argument("--sample-id", type=int, required=True)
    collect.add_argument("--collected-on", required=True, help="ISO date")
    collect.set_defaults(
        handler=lambda store, reg, args: collect_sampling_event(
            store,
            reg,
            args.event_id,
            sample_id=args.sample_id,
            collected_on=args.collected_on,
            actor=args.actor,
        )
    )
    for name, func, help_text in (
        ("verify-sample-event", verify_sampling_event, "verify a collected sampling event"),
        ("waive-sample-event", waive_sampling_event, "waive a sampling event"),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--event-id", type=int, required=True)
        cmd.set_defaults(
            handler=lambda store, reg, args, f=func: f(store, reg, args.event_id, actor=args.actor)
        )
    sweep = subparsers.add_parser("sweep-missed-samples", help="mark overdue samples missed")
    sweep.add_argument("--on", required=True, help="ISO date")
    sweep.set_defaults(
        handler=lambda store, reg, args: {
            "missed": sweep_missed_sampling_events(store, reg, on_date=args.on, actor=args.actor)
        }
    )
