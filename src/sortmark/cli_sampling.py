"""Sampling CLI commands: plans, events and the missed sweep.

Handlers return JSON-serialisable data and record ``--actor``
through the domain functions in :mod:`sortmark.inbound_sampling`.
"""

from __future__ import annotations

import argparse
from typing import TypeAlias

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

SubParsers: TypeAlias = "argparse._SubParsersAction[argparse.ArgumentParser]"


def add_sampling_commands(subparsers: SubParsers) -> None:
    create = subparsers.add_parser("create-sampling-plan", help="create a band-sized plan")
    create.add_argument("--code", required=True)
    create.add_argument("--facility-id", type=int, required=True)
    create.add_argument("--material-id", type=int, required=True)
    create.add_argument("--party-id", type=int, default=None)
    create.add_argument("--expected-period-kg", type=int, required=True)
    create.add_argument("--period-days", type=int, default=30)
    create.add_argument("--min-load-kg", type=int, default=0)
    create.set_defaults(
        handler=lambda store, reg, args: create_sampling_plan(
            store,
            reg,
            {
                "code": args.code,
                "facility_id": args.facility_id,
                "material_id": args.material_id,
                "party_id": args.party_id,
                "expected_period_kg": args.expected_period_kg,
                "period_days": args.period_days,
                "min_load_kg": args.min_load_kg,
            },
            actor=args.actor,
        )
    )
    activate = subparsers.add_parser("activate-sampling-plan", help="activate a sampling plan")
    activate.add_argument("--plan-id", type=int, required=True)
    activate.set_defaults(
        handler=lambda store, reg, args: activate_sampling_plan(
            store, reg, args.plan_id, actor=args.actor
        )
    )
    schedule = subparsers.add_parser("schedule-sampling", help="schedule a period of samples")
    schedule.add_argument("--plan-id", type=int, required=True)
    schedule.add_argument("--code-prefix", required=True)
    schedule.add_argument("--start-on", required=True, help="ISO date")
    schedule.set_defaults(
        handler=lambda store, reg, args: {
            "events": schedule_sampling_events(
                store,
                reg,
                args.plan_id,
                code_prefix=args.code_prefix,
                start_on=args.start_on,
                actor=args.actor,
            )
        }
    )
    assign = subparsers.add_parser("assign-sample", help="assign one sampling event")
    assign.add_argument("--code", required=True)
    assign.add_argument("--plan-id", type=int, required=True)
    assign.add_argument("--due-on", required=True, help="ISO date")
    assign.add_argument("--load-id", type=int, default=None)
    assign.set_defaults(
        handler=lambda store, reg, args: assign_sampling_event(
            store,
            reg,
            code=args.code,
            plan_id=args.plan_id,
            due_on=args.due_on,
            load_id=args.load_id,
            actor=args.actor,
        )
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
