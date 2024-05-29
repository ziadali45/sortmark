"""Domain CLI commands for people, environment and commercial areas.

Entity groups come from specs in ``cli_common``; these are the
explicit commands that run domain rules and reports on top of the
record engine. Every handler returns JSON-serialisable data.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command
from sortmark.commercial_reports import receivables_ageing, settlements_by_party_month
from sortmark.env_reports import diversion_summary, permit_conditions_due
from sortmark.gate import expire_gate_passes
from sortmark.people import assign_role, authorize, revoke_role
from sortmark.people_reports import headcount_by_role, overdue_passes
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.visitors import overdue_visitors


def _assign_role(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return assign_role(
        store, registry, args.user_id, args.role_id, on_date=args.on_date, actor=args.actor
    )


def _add_assign_role(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "assign-role",
        "assign a role to a user",
        (
            CommandArg("--user-id", kind=int, required=True),
            CommandArg("--role-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        _assign_role,
    )


def _revoke_role(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return revoke_role(
        store, registry, args.user_id, args.role_id, on_date=args.on_date, actor=args.actor
    )


def _add_revoke_role(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "revoke-role",
        "revoke a role from a user",
        (
            CommandArg("--user-id", kind=int, required=True),
            CommandArg("--role-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        _revoke_role,
    )


def _authorize(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return {
        "user_id": args.user_id,
        "permission": args.permission,
        "allowed": authorize(store, args.user_id, args.permission),
    }


def _add_authorize(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "authorize",
        "check a user permission",
        (
            CommandArg("--user-id", kind=int, required=True),
            CommandArg("--permission", required=True),
        ),
        _authorize,
    )


def _expire_passes(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    expired = expire_gate_passes(store, registry, on_date=args.on_date, actor=args.actor)
    return {"expired": expired}


def _overdue_passes(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"passes": overdue_passes(store, args.on_date)}


def _overdue_visitors(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    visitors = overdue_visitors(store, args.now, max_dwell_minutes=args.max_dwell_minutes)
    return {"visitors": visitors}


def _add_gate_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "expire-passes",
        "expire gate passes past validity",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _expire_passes,
    )
    add_domain_command(
        subparsers,
        "overdue-passes",
        "issued passes past validity",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _overdue_passes,
    )
    add_domain_command(
        subparsers,
        "overdue-visitors",
        "visitors past allowed dwell",
        (
            CommandArg("--now", required=True, help_text="ISO datetime"),
            CommandArg("--max-dwell-minutes", kind=int, default=480),
        ),
        _overdue_visitors,
    )


def _add_env_commands(subparsers: SubParsers) -> None:
    diversion = subparsers.add_parser("diversion", help="diversion rate by facility/month")
    diversion.add_argument("--facility-id", type=int, default=None)
    diversion.add_argument("--month", default=None, help="YYYY-MM")
    diversion.set_defaults(
        handler=lambda store, reg, args: {
            "rows": diversion_summary(store, args.facility_id, args.month)
        }
    )
    permit = subparsers.add_parser("permit-due", help="permit conditions due soon")
    permit.add_argument("--on", required=True, help="ISO date")
    permit.add_argument("--within-days", type=int, default=30)
    permit.set_defaults(
        handler=lambda store, reg, args: {
            "conditions": permit_conditions_due(store, args.on, args.within_days)
        }
    )


def _add_commercial_commands(subparsers: SubParsers) -> None:
    ageing = subparsers.add_parser("receivables-ageing", help="outstanding invoice ageing")
    ageing.add_argument("--as-of", required=True, help="ISO date")
    ageing.add_argument("--terms-days", type=int, default=30)
    ageing.add_argument("--party-id", type=int, default=None)
    ageing.set_defaults(
        handler=lambda store, reg, args: receivables_ageing(
            store, as_of=args.as_of, terms_days=args.terms_days, party_id=args.party_id
        )
    )
    settlements = subparsers.add_parser("settlements-report", help="settlements by party and month")
    settlements.set_defaults(
        handler=lambda store, reg, args: {"rows": settlements_by_party_month(store)}
    )
    headcount = subparsers.add_parser("headcount", help="active users by role")
    headcount.set_defaults(handler=lambda store, reg, args: {"rows": headcount_by_role(store)})


def add_domain_commands(subparsers: SubParsers) -> None:
    """Register every explicit domain command on the parser."""
    _add_assign_role(subparsers)
    _add_revoke_role(subparsers)
    _add_authorize(subparsers)
    _add_gate_commands(subparsers)
    _add_env_commands(subparsers)
    _add_commercial_commands(subparsers)
