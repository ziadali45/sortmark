"""Contracts CLI commands: tenders, activation, milestones, reviews.

Entity groups (``cli_common``) cover record CRUD for tenders, bids,
lines, amendments, milestones, reviews and credits; the commands
here run the gated domain operations on top, so nothing in
:mod:`sortmark.contracts` or :mod:`sortmark.contract_reports` is
library-only. Every handler returns JSON-serialisable data and
records ``--actor`` in the audit log through the domain functions.
"""

from __future__ import annotations

from sortmark.cli_common import SubParsers
from sortmark.contracts import (
    activate_contract,
    activation_blockers,
    award_tender,
    record_delivery,
    score_tender_bids,
)


def _add_score_tender(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("score-tender", help="score live bids on a tender")
    cmd.add_argument("--tender-id", type=int, required=True)
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "ranked_bids": score_tender_bids(store, reg, args.tender_id, actor=args.actor)
        }
    )


def _add_award_tender(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("award-tender", help="award a tender to its best bid")
    cmd.add_argument("--tender-id", type=int, required=True)
    cmd.add_argument("--contract-code", required=True)
    cmd.add_argument("--line-code", required=True)
    cmd.add_argument("--starts-on", required=True, help="ISO date")
    cmd.add_argument("--ends-on", required=True, help="ISO date")
    cmd.add_argument("--min-kg-per-month", type=int, default=0)
    cmd.set_defaults(
        handler=lambda store, reg, args: award_tender(
            store,
            reg,
            args.tender_id,
            contract_code=args.contract_code,
            line_code=args.line_code,
            starts_on=args.starts_on,
            ends_on=args.ends_on,
            min_kg_per_month=args.min_kg_per_month,
            actor=args.actor,
        )
    )


def _add_activate_contract(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("activate-contract", help="activate a signed contract")
    cmd.add_argument("--contract-id", type=int, required=True)
    cmd.add_argument("--on", required=True, help="ISO date")
    cmd.set_defaults(
        handler=lambda store, reg, args: activate_contract(
            store, reg, args.contract_id, on_date=args.on, actor=args.actor
        )
    )
    blockers = subparsers.add_parser(
        "contract-blockers", help="list why a contract cannot activate"
    )
    blockers.add_argument("--contract-id", type=int, required=True)
    blockers.add_argument("--on", required=True, help="ISO date")
    blockers.set_defaults(
        handler=lambda store, reg, args: {
            "blockers": list(activation_blockers(store, reg, args.contract_id, on_date=args.on))
        }
    )


def _add_record_delivery(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("record-delivery", help="record kg against a contract line")
    cmd.add_argument("--line-id", type=int, required=True)
    cmd.add_argument("--kg", type=int, required=True)
    cmd.add_argument("--on", required=True, help="ISO date")
    cmd.set_defaults(
        handler=lambda store, reg, args: record_delivery(
            store, reg, args.line_id, kg=args.kg, on_date=args.on, actor=args.actor
        )
    )
