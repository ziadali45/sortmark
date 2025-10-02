"""Inbound quality report CLI commands.

Split from :mod:`sortmark.cli_inbound`, which registers
these alongside scorecard, audit, finding, appeal and
sampling commands. Handlers return JSON-serialisable data.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command
from sortmark.inbound_reports import (
    appeal_outcomes,
    contamination_trend,
    findings_summary,
    published_scorecards,
    sampling_compliance,
    supplier_quality,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _supplier_quality(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "rows": supplier_quality(
            store,
            facility_id=args.facility_id,
            period_start=args.period_start,
            period_end=args.period_end,
        )
    }


def _contamination_trend(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"rows": contamination_trend(store, args.facility_id)}


def _published_scorecards(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"rows": published_scorecards(store, args.facility_id)}


def _findings_summary(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return findings_summary(store, args.on_date)


def _appeal_outcomes(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return appeal_outcomes(store)


def _sampling_compliance(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"rows": sampling_compliance(store, args.facility_id)}


def add_report_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "supplier-quality",
        "supplier quality by party",
        (
            CommandArg("--facility-id", kind=int),
            CommandArg("--period-start", help_text="ISO date"),
            CommandArg("--period-end", help_text="ISO date"),
        ),
        _supplier_quality,
    )
    add_domain_command(
        subparsers,
        "contamination-trend",
        "monthly contamination by material",
        (CommandArg("--facility-id", kind=int),),
        _contamination_trend,
    )
    add_domain_command(
        subparsers,
        "published-scorecards",
        "published supplier scorecards",
        (CommandArg("--facility-id", kind=int),),
        _published_scorecards,
    )
    add_domain_command(
        subparsers,
        "findings-summary",
        "open and overdue findings",
        (CommandArg("--on", required=True, help_text="ISO date", dest="on_date"),),
        _findings_summary,
    )
    add_domain_command(
        subparsers,
        "appeal-outcomes",
        "appeal fees and reversals",
        (),
        _appeal_outcomes,
    )
    add_domain_command(
        subparsers,
        "sampling-compliance",
        "sampling compliance by plan",
        (CommandArg("--facility-id", kind=int),),
        _sampling_compliance,
    )
