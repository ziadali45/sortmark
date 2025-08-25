"""Lab claim CLI commands."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    id_handler,
    values_handler,
)
from sortmark.lab import claim_valuation
from sortmark.lab_claims import (
    add_claim_evidence,
    decide_claim,
    open_claim,
    request_claim_evidence,
    review_claim,
    settle_claim,
    verify_claim_evidence,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _valuation(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return asdict(claim_valuation(args.claimed_kg, args.price_cents_per_tonne, args.excess_bp))


def add_claim_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "claim-valuation",
        "price a claim shortfall",
        (
            CommandArg("--claimed-kg", kind=int, required=True),
            CommandArg("--price-cents-per-tonne", kind=int, required=True),
            CommandArg("--excess-bp", kind=int, required=True),
        ),
        _valuation,
    )
    add_domain_command(
        subparsers,
        "open-claim",
        "open a priced buyer claim",
        (
            CommandArg("--code", required=True),
            CommandArg("--shipment-id", kind=int, required=True),
            CommandArg("--party-id", kind=int, required=True),
            CommandArg("--material-id", kind=int, required=True),
            CommandArg("--certificate-id", kind=int),
            CommandArg("--claim-kind", default="contamination"),
            CommandArg("--claimed-on", required=True, help_text="ISO date"),
            CommandArg("--claimed-kg", kind=int, required=True),
            CommandArg("--price-cents-per-tonne", kind=int, required=True),
            CommandArg("--excess-bp", kind=int, required=True),
        ),
        values_handler(
            open_claim,
            "code",
            "shipment_id",
            "party_id",
            "material_id",
            "certificate_id",
            "claim_kind",
            "claimed_on",
            "claimed_kg",
            "price_cents_per_tonne",
            "excess_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "add-claim-evidence",
        "attach evidence to a claim",
        (
            CommandArg("--code", required=True),
            CommandArg("--claim-id", kind=int, required=True),
            CommandArg("--sample-id", kind=int),
            CommandArg("--result-id", kind=int),
            CommandArg("--evidence-kind", default="lab_report"),
            CommandArg("--reference", required=True),
            CommandArg("--received-on", default=""),
        ),
        values_handler(
            add_claim_evidence,
            "code",
            "claim_id",
            "sample_id",
            "result_id",
            "evidence_kind",
            "reference",
            "received_on",
        ),
    )
    add_domain_command(
        subparsers,
        "verify-claim-evidence",
        "verify claim evidence",
        (CommandArg("--evidence-id", kind=int, required=True),),
        id_handler(verify_claim_evidence, "evidence_id"),
    )
    add_domain_command(
        subparsers,
        "review-claim",
        "move a claim under review",
        (CommandArg("--claim-id", kind=int, required=True),),
        id_handler(review_claim, "claim_id"),
    )
    add_domain_command(
        subparsers,
        "request-claim-evidence",
        "ask buyer for evidence",
        (CommandArg("--claim-id", kind=int, required=True),),
        id_handler(request_claim_evidence, "claim_id"),
    )
    add_domain_command(
        subparsers,
        "decide-claim",
        "decide a claim under review",
        (
            CommandArg("--claim-id", kind=int, required=True),
            CommandArg("--decision", required=True),
            CommandArg("--decided-on", required=True, help_text="ISO date"),
            CommandArg("--approved-cents", kind=int),
        ),
        id_handler(decide_claim, "claim_id", "decision", "decided_on", "approved_cents"),
    )
    add_domain_command(
        subparsers,
        "settle-claim",
        "settle an accepted claim",
        (CommandArg("--claim-id", kind=int, required=True),),
        id_handler(settle_claim, "claim_id"),
    )
