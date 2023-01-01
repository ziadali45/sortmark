"""Domain CLI commands for people, environment and commercial areas.

Entity groups come from specs in ``cli_common``; these are the
explicit commands that run domain rules and reports on top of the
record engine. Every handler returns JSON-serialisable data.
"""

from __future__ import annotations

import argparse

from sortmark.commercial_reports import receivables_ageing, settlements_by_party_month
from sortmark.env_reports import diversion_summary, permit_conditions_due
from sortmark.gate import expire_gate_passes
from sortmark.people import assign_role, authorize, revoke_role
from sortmark.people_reports import headcount_by_role, overdue_passes
from sortmark.visitors import overdue_visitors


def _add_assign_role(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    cmd = subparsers.add_parser("assign-role", help="assign a role to a user")
    cmd.add_argument("--user-id", type=int, required=True)
    cmd.add_argument("--role-id", type=int, required=True)
    cmd.add_argument("--on", required=True, help="ISO date")
    cmd.set_defaults(
        handler=lambda store, reg, args: assign_role(
            store, reg, args.user_id, args.role_id, on_date=args.on, actor=args.actor
        )
    )


def _add_revoke_role(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    cmd = subparsers.add_parser("revoke-role", help="revoke a role from a user")
    cmd.add_argument("--user-id", type=int, required=True)
    cmd.add_argument("--role-id", type=int, required=True)
    cmd.add_argument("--on", required=True, help="ISO date")
    cmd.set_defaults(
        handler=lambda store, reg, args: revoke_role(
            store, reg, args.user_id, args.role_id, on_date=args.on, actor=args.actor
        )
    )


def _add_authorize(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    cmd = subparsers.add_parser("authorize", help="check a user permission")
    cmd.add_argument("--user-id", type=int, required=True)
    cmd.add_argument("--permission", required=True)
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "user_id": args.user_id,
            "permission": args.permission,
            "allowed": authorize(store, args.user_id, args.permission),
        }
    )


def _add_gate_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    expire = subparsers.add_parser("expire-passes", help="expire gate passes past validity")
    expire.add_argument("--on", required=True, help="ISO date")
    expire.set_defaults(
        handler=lambda store, reg, args: {
            "expired": expire_gate_passes(store, reg, on_date=args.on, actor=args.actor)
        }
    )
    overdue = subparsers.add_parser("overdue-passes", help="issued passes past validity")
    overdue.add_argument("--on", required=True, help="ISO date")
    overdue.set_defaults(
        handler=lambda store, reg, args: {"passes": overdue_passes(store, args.on)}
    )
    visitors = subparsers.add_parser("overdue-visitors", help="visitors past allowed dwell")
    visitors.add_argument("--now", required=True, help="ISO datetime")
    visitors.add_argument("--max-dwell-minutes", type=int, default=480)
    visitors.set_defaults(
        handler=lambda store, reg, args: {
            "visitors": overdue_visitors(store, args.now, max_dwell_minutes=args.max_dwell_minutes)
        }
    )


def _add_env_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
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


def _add_commercial_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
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


def add_domain_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register every explicit domain command on the parser."""
    _add_assign_role(subparsers)
    _add_revoke_role(subparsers)
    _add_authorize(subparsers)
    _add_gate_commands(subparsers)
    _add_env_commands(subparsers)
    _add_commercial_commands(subparsers)
