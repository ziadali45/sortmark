"""Energy CLI commands: readings, bills, allocations, certificates.

Entity groups (``cli_common``) cover record CRUD for meters,
readings, tariffs, bills, allocations, demand events, certificates
and carbon entries; the commands here run the gated domain
operations on top, so nothing in :mod:`sortmark.energy` or
:mod:`sortmark.energy_reports` is library-only. Every handler
returns JSON-serialisable data and records ``--actor`` in the
audit log through the domain functions. Write commands need the
``energy.write`` permission; the report needs ``report.view``.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    id_handler,
)
from sortmark.energy import (
    activate_tariff,
    bill_variance,
    certificate_remaining_kwh,
    reconcile_bill,
    record_reading,
    verify_reading,
)
from sortmark.energy_reports import (
    AllocationShare,
    allocate_bill,
    allocation_by_cost_centre,
    approve_bill,
    bill_status_totals,
    carbon_by_facility,
    certificate_coverage_by_facility,
    consumption_by_utility,
    demand_peaks_by_meter,
    energy_cost_per_tonne,
    evaluate_energy_target,
    meter_status_totals,
    pay_bill,
    post_carbon_entry,
    reading_quality_by_meter,
    record_demand_event,
    replace_meter,
    retire_certificate,
    sweep_expired_certificates,
    target_outcomes,
    unpaid_bills,
    void_bill_allocations,
)
from sortmark.errors import ValidationError
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store

ENERGY_COMMAND_PERMISSIONS = {
    "record-meter-reading": "energy.write",
    "verify-meter-reading": "energy.write",
    "activate-tariff": "energy.write",
    "reconcile-bill": "energy.write",
    "approve-bill": "energy.write",
    "pay-bill": "energy.write",
    "allocate-bill": "energy.write",
    "record-demand-event": "energy.write",
    "retire-certificate": "energy.write",
    "sweep-certificates": "energy.write",
    "post-carbon-entry": "energy.write",
    "replace-meter": "energy.write",
    "evaluate-energy-target": "energy.write",
    "void-allocations": "energy.write",
    "bill-variance": "report.view",
    "certificate-remaining": "report.view",
    "energy-report": "report.view",
}


def _parse_shares(raw: list[str]) -> tuple[AllocationShare, ...]:
    """Parse CODE:COST_CENTRE:WEIGHT[:LINE_ID] allocation shares."""
    shares: list[AllocationShare] = []
    for item in raw:
        parts = item.split(":")
        if len(parts) not in (3, 4):
            raise ValidationError(f"share {item!r} must be CODE:CENTRE:WEIGHT[:LINE_ID]")
        try:
            weight = int(parts[2])
            line_id = int(parts[3]) if len(parts) == 4 else None
        except ValueError:
            raise ValidationError(f"share {item!r} weight/line must be integers") from None
        shares.append(
            AllocationShare(code=parts[0], cost_centre=parts[1], weight=weight, line_id=line_id)
        )
    return tuple(shares)


def _allocate(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "allocations": allocate_bill(
            store, registry, args.bill_id, _parse_shares(args.share), actor=args.actor
        )
    }


def _add_reading_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "record-meter-reading",
        "record a register reading",
        (
            CommandArg("--code", required=True),
            CommandArg("--meter-id", kind=int, required=True),
            CommandArg("--read-on", required=True, help_text="ISO date"),
            CommandArg("--register-kwh", kind=int, required=True),
            CommandArg("--kind", default="actual", choices=("actual", "estimated")),
        ),
        call_handler(record_reading, "code", "meter_id", "read_on", "register_kwh", "kind"),
    )
    add_domain_command(
        subparsers,
        "verify-meter-reading",
        "verify a reading",
        (CommandArg("--reading-id", kind=int, required=True),),
        id_handler(verify_reading, "reading_id"),
    )


def _add_tariff_and_bill_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "activate-tariff",
        "activate a draft tariff",
        (CommandArg("--tariff-id", kind=int, required=True),),
        id_handler(activate_tariff, "tariff_id"),
    )
    add_domain_command(
        subparsers,
        "reconcile-bill",
        "reconcile a bill",
        (
            CommandArg("--bill-id", kind=int, required=True),
            CommandArg("--tolerance-bp", kind=int, default=200),
        ),
        id_handler(reconcile_bill, "bill_id", "tolerance_bp"),
    )
    add_domain_command(
        subparsers,
        "approve-bill",
        "approve a reconciled bill",
        (CommandArg("--bill-id", kind=int, required=True),),
        id_handler(approve_bill, "bill_id"),
    )
    add_domain_command(
        subparsers,
        "pay-bill",
        "mark an approved bill paid",
        (CommandArg("--bill-id", kind=int, required=True),),
        id_handler(pay_bill, "bill_id"),
    )


def _add_allocate_bill(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "allocate-bill",
        "split a bill by cost centre",
        (
            CommandArg("--bill-id", kind=int, required=True),
            CommandArg(
                "--share",
                append=True,
                required=True,
                help_text="CODE:CENTRE:WEIGHT[:LINE_ID], repeat per centre",
            ),
        ),
        _allocate,
    )


def _sweep_certificates(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return sweep_expired_certificates(store, registry, on_date=args.on, actor=args.actor)


def _add_demand_and_certificate_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "record-demand-event",
        "record peak demand",
        (
            CommandArg("--code", required=True),
            CommandArg("--meter-id", kind=int, required=True),
            CommandArg("--occurred-on", required=True, help_text="ISO date"),
            CommandArg("--peak-kw", kind=int, required=True),
            CommandArg("--duration-minutes", kind=int, default=0),
            CommandArg("--demand-cents-per-kw", kind=int, required=True),
            CommandArg("--excess-demand-bp", kind=int, default=15000),
        ),
        call_handler(
            record_demand_event,
            "code",
            "meter_id",
            "occurred_on",
            "peak_kw",
            "duration_minutes",
            "demand_cents_per_kw",
            "excess_demand_bp",
        ),
    )
    add_domain_command(
        subparsers,
        "retire-certificate",
        "retire certificate kWh",
        (
            CommandArg("--certificate-id", kind=int, required=True),
            CommandArg("--kwh", kind=int, required=True),
            CommandArg("--retired-on", required=True, help_text="ISO date"),
        ),
        id_handler(retire_certificate, "certificate_id", "kwh", "retired_on"),
    )
    add_domain_command(
        subparsers,
        "sweep-certificates",
        "expire old certificates",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _sweep_certificates,
    )


def _add_carbon_and_meter_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "post-carbon-entry",
        "post a carbon entry",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--period-start", required=True, help_text="ISO date"),
            CommandArg("--period-end", required=True, help_text="ISO date"),
            CommandArg("--energy-kwh", kind=int, required=True),
            CommandArg("--processed-kg", kind=int, required=True),
            CommandArg("--emission-factor-g-per-kwh", kind=int, required=True),
        ),
        call_handler(
            post_carbon_entry,
            "code",
            "facility_id",
            "period_start",
            "period_end",
            "energy_kwh",
            "processed_kg",
            "emission_factor_g_per_kwh",
        ),
    )
    add_domain_command(
        subparsers,
        "replace-meter",
        "retire and replace a meter",
        (
            CommandArg("--meter-id", kind=int, required=True),
            CommandArg("--code", required=True),
            CommandArg("--name", required=True),
            CommandArg("--installed-on", required=True, help_text="ISO date"),
            CommandArg("--serial-ref", default=""),
        ),
        id_handler(replace_meter, "meter_id", "code", "name", "installed_on", "serial_ref"),
    )


def _energy_report(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {
        "consumption_by_utility": consumption_by_utility(store, month=args.month),
        "bill_status": bill_status_totals(store),
        "unpaid_bills": unpaid_bills(store, on_date=args.on),
        "allocation_by_cost_centre": allocation_by_cost_centre(store),
        "demand_peaks": demand_peaks_by_meter(store),
        "certificate_coverage": certificate_coverage_by_facility(store),
        "carbon_by_facility": carbon_by_facility(store),
        "meter_status": meter_status_totals(store),
        "reading_quality": reading_quality_by_meter(store),
        "target_outcomes": target_outcomes(store),
        "cost_per_tonne": energy_cost_per_tonne(store, processed_kg=args.processed_kg),
    }


def _add_energy_report(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "energy-report",
        "energy and utilities report",
        (
            CommandArg("--on", required=True, help_text="ISO date for unpaid bills"),
            CommandArg("--month", help_text="YYYY-MM consumption filter"),
            CommandArg("--processed-kg", kind=int, default=0),
        ),
        _energy_report,
    )


def _add_target_and_void_ops(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "evaluate-energy-target",
        "evaluate a consumption target",
        (CommandArg("--target-id", kind=int, required=True),),
        id_handler(evaluate_energy_target, "target_id"),
    )
    add_domain_command(
        subparsers,
        "void-allocations",
        "void a bill's live allocations",
        (CommandArg("--bill-id", kind=int, required=True),),
        id_handler(void_bill_allocations, "bill_id"),
    )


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


def _variance(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return _bill_variance(store, registry, args.bill_id)


def _remaining(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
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


def add_energy_commands(subparsers: SubParsers) -> None:
    """Register energy domain commands on the parser."""
    _add_reading_ops(subparsers)
    _add_tariff_and_bill_ops(subparsers)
    _add_allocate_bill(subparsers)
    _add_demand_and_certificate_ops(subparsers)
    _add_carbon_and_meter_ops(subparsers)
    _add_target_and_void_ops(subparsers)
    _add_query_ops(subparsers)
    _add_energy_report(subparsers)
