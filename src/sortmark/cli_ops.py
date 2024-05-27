"""Operational CLI commands that run the rich domain logic.

Entity groups (``cli_common``) cover record CRUD; the commands here
and in ``cli_commercial``/``cli_domain`` are where money, people, gate, residue and
environment rules actually execute, so nothing in the domain layer
is library-only. Every handler returns JSON-serialisable data and
records ``--actor`` in the audit log through the domain functions.
"""

from __future__ import annotations

import argparse

from sortmark.cli_commercial import add_commercial_commands
from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    id_handler,
    values_handler,
)
from sortmark.cli_gate import add_gate_commands
from sortmark.effluent import overdue_retests, record_sample, schedule_retest
from sortmark.emissions import record_emission
from sortmark.people import activate_user, deactivate_user, suspend_user
from sortmark.residue import (
    accept_residue_load,
    dispatch_residue_load,
    plan_residue_load,
    reject_residue_load,
)
from sortmark.shifts import schedule_shift
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _add_schedule_shift(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "schedule-shift",
        "roster a shift with overlap checks",
        (
            CommandArg("--code", required=True),
            CommandArg("--user-id", kind=int, required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--line-id", kind=int),
            CommandArg("--shift-date", required=True, help_text="ISO date"),
            CommandArg("--start-minute", kind=int, required=True),
            CommandArg("--end-minute", kind=int, required=True),
            CommandArg("--break-minutes", kind=int, default=0),
            CommandArg("--kind", default="early"),
        ),
        values_handler(
            schedule_shift,
            "code",
            "user_id",
            "facility_id",
            "line_id",
            "shift_date",
            "start_minute",
            "end_minute",
            "break_minutes",
            "kind",
        ),
    )


def _add_user_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "activate-user",
        "activate a user holding an active role",
        (CommandArg("--user-id", kind=int, required=True),),
        id_handler(activate_user, "user_id"),
    )
    add_domain_command(
        subparsers,
        "suspend-user",
        "suspend a user (not the last admin)",
        (CommandArg("--user-id", kind=int, required=True),),
        id_handler(suspend_user, "user_id"),
    )
    add_domain_command(
        subparsers,
        "deactivate-user",
        "deactivate a user and revoke all roles",
        (
            CommandArg("--user-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(deactivate_user, "user_id", "on_date"),
    )


def _add_residue_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "plan-residue",
        "plan a residue load with estimated cost",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--disposal-site-id", kind=int, required=True),
            CommandArg("--material-id", kind=int),
            CommandArg("--party-id", kind=int),
            CommandArg("--gross-kg", kind=int, required=True),
            CommandArg("--tare-kg", kind=int, required=True),
            CommandArg("--dispatched-on", required=True, help_text="ISO date"),
        ),
        values_handler(
            plan_residue_load,
            "code",
            "facility_id",
            "disposal_site_id",
            "material_id",
            "party_id",
            "gross_kg",
            "tare_kg",
            "dispatched_on",
        ),
    )
    add_domain_command(
        subparsers,
        "dispatch-residue",
        "dispatch a planned residue load",
        (CommandArg("--load-id", kind=int, required=True),),
        id_handler(dispatch_residue_load, "load_id"),
    )
    add_domain_command(
        subparsers,
        "reject-residue",
        "mark a dispatched residue load rejected",
        (CommandArg("--load-id", kind=int, required=True),),
        id_handler(reject_residue_load, "load_id"),
    )
    add_domain_command(
        subparsers,
        "accept-residue",
        "mark a residue load accepted",
        (
            CommandArg("--load-id", kind=int, required=True),
            CommandArg("--accepted-on", required=True, help_text="ISO date"),
        ),
        id_handler(accept_residue_load, "load_id", "accepted_on"),
    )


def _add_env_ops(subparsers: SubParsers) -> None:
    emission = subparsers.add_parser(
        "record-emission", help="record an emission reading, classified"
    )
    emission.add_argument("--code", required=True)
    emission.add_argument("--facility-id", type=int, required=True)
    emission.add_argument("--parameter", required=True)
    emission.add_argument("--value-milli", type=int, required=True)
    emission.add_argument("--limit-milli", type=int, required=True)
    emission.add_argument("--source", default="")
    emission.add_argument("--measured-on", required=True, help="ISO date")
    emission.set_defaults(
        handler=lambda store, reg, args: record_emission(
            store,
            reg,
            {
                "code": args.code,
                "facility_id": args.facility_id,
                "parameter": args.parameter,
                "value_milli": args.value_milli,
                "limit_milli": args.limit_milli,
                "source": args.source,
                "measured_on": args.measured_on,
            },
            actor=args.actor,
        )
    )
    effluent = subparsers.add_parser("record-effluent", help="record an effluent sample, assessed")
    effluent.add_argument("--code", required=True)
    effluent.add_argument("--facility-id", type=int, required=True)
    effluent.add_argument("--parameter", required=True)
    effluent.add_argument("--value-milli", type=int, required=True)
    effluent.add_argument("--limit-milli", type=int, required=True)
    effluent.add_argument("--sample-point", default="")
    effluent.add_argument("--sampled-on", required=True, help="ISO date")
    effluent.set_defaults(handler=lambda store, reg, args: _record_effluent(store, reg, args))
    retest = subparsers.add_parser("schedule-retest", help="move a sample to retest pending")
    retest.add_argument("--sample-id", type=int, required=True)
    retest.set_defaults(
        handler=lambda store, reg, args: schedule_retest(
            store, reg, args.sample_id, actor=args.actor
        )
    )
    overdue = subparsers.add_parser("overdue-retests", help="samples past their retest date")
    overdue.add_argument("--on", required=True, help="ISO date")
    overdue.set_defaults(
        handler=lambda store, reg, args: {"samples": overdue_retests(store, args.on)}
    )


def _record_effluent(
    store: Store, reg: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    sample, classification = record_sample(
        store,
        reg,
        {
            "code": args.code,
            "facility_id": args.facility_id,
            "parameter": args.parameter,
            "value_milli": args.value_milli,
            "limit_milli": args.limit_milli,
            "sample_point": args.sample_point,
            "sampled_on": args.sampled_on,
        },
        actor=args.actor,
    )
    return {"sample": sample, "classification": classification}


def add_ops_commands(subparsers: SubParsers) -> None:
    """Register operational domain commands on the parser."""
    add_commercial_commands(subparsers)
    _add_schedule_shift(subparsers)
    add_gate_commands(subparsers)
    _add_user_ops(subparsers)
    _add_residue_ops(subparsers)
    _add_env_ops(subparsers)
