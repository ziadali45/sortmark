"""Contracts CLI commands: tenders, activation, milestones, reviews.

Entity groups (``cli_common``) cover record CRUD for tenders, bids,
lines, amendments, milestones, reviews and credits; the commands
here run the gated domain operations on top, so nothing in
:mod:`sortmark.contracts` or :mod:`sortmark.contract_reports` is
library-only. Every handler returns JSON-serialisable data and
records ``--actor`` in the audit log through the domain functions.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command, id_handler
from sortmark.contract_reports import (
    apply_price_review,
    committed_vs_delivered,
    complete_milestone,
    contract_status_totals,
    expiring_contracts,
    milestone_outcomes,
    overdue_milestones,
    party_contract_exposure,
    service_credit_totals,
    sweep_contracts,
    tender_pipeline,
    unsigned_amendments,
)
from sortmark.contracts import (
    activate_contract,
    activation_blockers,
    apply_amendment,
    award_tender,
    record_delivery,
    score_tender_bids,
    sign_amendment,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _score_tender(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"ranked_bids": score_tender_bids(store, registry, args.tender_id, actor=args.actor)}


def _add_score_tender(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "score-tender",
        "score live bids on a tender",
        (CommandArg("--tender-id", kind=int, required=True),),
        _score_tender,
    )


def _add_award_tender(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "award-tender",
        "award a tender to its best bid",
        (
            CommandArg("--tender-id", kind=int, required=True),
            CommandArg("--contract-code", required=True),
            CommandArg("--line-code", required=True),
            CommandArg("--starts-on", required=True, help_text="ISO date"),
            CommandArg("--ends-on", required=True, help_text="ISO date"),
            CommandArg("--min-kg-per-month", kind=int, default=0),
        ),
        id_handler(
            award_tender,
            "tender_id",
            "contract_code",
            "line_code",
            "starts_on",
            "ends_on",
            "min_kg_per_month",
        ),
    )


def _contract_blockers(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    blockers = activation_blockers(store, registry, args.contract_id, on_date=args.on_date)
    return {"blockers": list(blockers)}


def _add_activate_contract(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "activate-contract",
        "activate a signed contract",
        (
            CommandArg("--contract-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(activate_contract, "contract_id", "on_date"),
    )
    add_domain_command(
        subparsers,
        "contract-blockers",
        "list why a contract cannot activate",
        (
            CommandArg("--contract-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        _contract_blockers,
    )


def _add_record_delivery(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "record-delivery",
        "record kg against a contract line",
        (
            CommandArg("--line-id", kind=int, required=True),
            CommandArg("--kg", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),
        ),
        id_handler(record_delivery, "line_id", "kg", "on_date"),
    )


def _add_amendment_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "sign-amendment",
        "sign a draft contract amendment",
        (
            CommandArg("--amendment-id", kind=int, required=True),
            CommandArg("--signed-on", required=True, help_text="ISO date"),
            CommandArg("--insurance-expires-on", default="", help_text="ISO date"),
        ),
        id_handler(sign_amendment, "amendment_id", "signed_on", "insurance_expires_on"),
    )
    add_domain_command(
        subparsers,
        "apply-amendment",
        "apply a signed amendment",
        (CommandArg("--amendment-id", kind=int, required=True),),
        id_handler(apply_amendment, "amendment_id"),
    )


def _add_complete_milestone(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("complete-milestone", help="settle a contract milestone")
    cmd.add_argument("--milestone-id", type=int, required=True)
    cmd.add_argument("--achieved-kg", type=int, required=True)
    cmd.add_argument("--completed-on", required=True, help="ISO date")
    cmd.add_argument("--credit-code", default="")
    cmd.set_defaults(
        handler=lambda store, reg, args: complete_milestone(
            store,
            reg,
            args.milestone_id,
            achieved_kg=args.achieved_kg,
            completed_on=args.completed_on,
            credit_code=args.credit_code,
            actor=args.actor,
        )
    )


def _add_price_review(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("apply-price-review", help="apply an index-linked price review")
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--contract-id", type=int, required=True)
    cmd.add_argument("--reviewed-on", required=True, help="ISO date")
    cmd.add_argument("--effective-on", required=True, help="ISO date")
    cmd.add_argument("--index-movement-bp", type=int, required=True)
    cmd.add_argument("--cap-bp", type=int, required=True)
    cmd.add_argument("--floor-bp", type=int, required=True)
    cmd.add_argument("--price-index-id", type=int, default=None)
    cmd.set_defaults(
        handler=lambda store, reg, args: apply_price_review(
            store,
            reg,
            code=args.code,
            contract_id=args.contract_id,
            reviewed_on=args.reviewed_on,
            effective_on=args.effective_on,
            index_movement_bp=args.index_movement_bp,
            cap_bp=args.cap_bp,
            floor_bp=args.floor_bp,
            price_index_id=args.price_index_id,
            actor=args.actor,
        )
    )


def _add_sweep_contracts(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("sweep-contracts", help="expire contracts past their term")
    cmd.add_argument("--on", required=True, help="ISO date")
    cmd.add_argument("--renew-within-days", type=int, default=30)
    cmd.set_defaults(
        handler=lambda store, reg, args: sweep_contracts(
            store, reg, on_date=args.on, renew_within_days=args.renew_within_days, actor=args.actor
        )
    )


def _add_contracts_report(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("contracts-report", help="commitment and tender report")
    cmd.add_argument("--on", required=True, help="ISO date for overdue/expiring rows")
    cmd.add_argument("--within-days", type=int, default=30)
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "committed_vs_delivered": committed_vs_delivered(store),
            "contract_status": contract_status_totals(store),
            "tender_pipeline": tender_pipeline(store),
            "milestone_outcomes": milestone_outcomes(store),
            "overdue_milestones": overdue_milestones(store, on_date=args.on),
            "service_credits": service_credit_totals(store),
            "expiring_contracts": expiring_contracts(
                store, on_date=args.on, within_days=args.within_days
            ),
            "party_exposure": party_contract_exposure(store),
            "unsigned_amendments": unsigned_amendments(store),
        }
    )


def add_contract_commands(subparsers: SubParsers) -> None:
    """Register contracts domain commands on the parser."""
    _add_score_tender(subparsers)
    _add_award_tender(subparsers)
    _add_activate_contract(subparsers)
    _add_record_delivery(subparsers)
    _add_amendment_ops(subparsers)
    _add_complete_milestone(subparsers)
    _add_price_review(subparsers)
    _add_sweep_contracts(subparsers)
    _add_contracts_report(subparsers)
