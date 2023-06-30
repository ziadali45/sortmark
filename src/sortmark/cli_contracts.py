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


def _add_amendment_ops(subparsers: SubParsers) -> None:
    sign = subparsers.add_parser("sign-amendment", help="sign a draft contract amendment")
    sign.add_argument("--amendment-id", type=int, required=True)
    sign.add_argument("--signed-on", required=True, help="ISO date")
    sign.add_argument("--insurance-expires-on", default="", help="ISO date")
    sign.set_defaults(
        handler=lambda store, reg, args: sign_amendment(
            store,
            reg,
            args.amendment_id,
            signed_on=args.signed_on,
            insurance_expires_on=args.insurance_expires_on,
            actor=args.actor,
        )
    )
    apply_cmd = subparsers.add_parser("apply-amendment", help="apply a signed amendment")
    apply_cmd.add_argument("--amendment-id", type=int, required=True)
    apply_cmd.set_defaults(
        handler=lambda store, reg, args: apply_amendment(
            store, reg, args.amendment_id, actor=args.actor
        )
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
