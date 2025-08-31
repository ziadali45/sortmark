"""Energy CLI queries: bill variance and certificate remaining."""

from __future__ import annotations

import argparse

from sortmark.cli_common import CommandArg, SubParsers, add_domain_command
from sortmark.energy import bill_variance, certificate_remaining_kwh
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _bill_variance(store: Store, registry: SpecRegistry, bill_id: int) -> dict[str, object]:
    """Stored billed/expected figures with recomputed variance."""
    bill = get_record(store, registry, "utility-bill", bill_id)
    variance_cents, variance_bp = bill_variance(
        row_int(bill, "billed_cents"), row_int(bill, "expected_cents")
    )
    return {
        "bill_id": bill_id,
        "code": bill["code"],
        "status": bill["status"],
        "billed_cents": row_int(bill, "billed_cents"),
        "expected_cents": row_int(bill, "expected_cents"),
        "variance_cents": variance_cents,
        "variance_bp": variance_bp,
    }


def _certificate_remaining(
    store: Store, registry: SpecRegistry, certificate_id: int
) -> dict[str, object]:
    """Quantity, retired and remaining kWh for one certificate."""
    cert = get_record(store, registry, "renewable-certificate", certificate_id)
    return {
        "certificate_id": certificate_id,
        "code": cert["code"],
        "status": cert["status"],
        "quantity_kwh": row_int(cert, "quantity_kwh"),
        "retired_kwh": row_int(cert, "retired_kwh"),
        "remaining_kwh": certificate_remaining_kwh(
            row_int(cert, "quantity_kwh"), row_int(cert, "retired_kwh")
        ),
        "expires_on": cert["expires_on"],
    }


def _variance(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return _bill_variance(store, registry, args.bill_id)


def _remaining(store: Store, registry: SpecRegistry, args: argparse.Namespace) -> dict[str, object]:
    return _certificate_remaining(store, registry, args.certificate_id)


def _add_query_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "bill-variance",
        "show bill variance",
        (CommandArg("--bill-id", kind=int, required=True),),
        _variance,
    )
    add_domain_command(
        subparsers,
        "certificate-remaining",
        "show certificate remaining kWh",
        (CommandArg("--certificate-id", kind=int, required=True),),
        _remaining,
    )
