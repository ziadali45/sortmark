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

from sortmark.cli_common import SubParsers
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


def _add_reading_ops(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("record-meter-reading", help="record a register reading")
    cmd.add_argument("--code", required=True)
    cmd.add_argument("--meter-id", type=int, required=True)
    cmd.add_argument("--read-on", required=True, help="ISO date")
    cmd.add_argument("--register-kwh", type=int, required=True)
    cmd.add_argument("--kind", default="actual", choices=("actual", "estimated"))
    cmd.set_defaults(
        handler=lambda store, reg, args: record_reading(
            store,
            reg,
            code=args.code,
            meter_id=args.meter_id,
            read_on=args.read_on,
            register_kwh=args.register_kwh,
            kind=args.kind,
            actor=args.actor,
        )
    )
    verify = subparsers.add_parser("verify-meter-reading", help="verify a reading")
    verify.add_argument("--reading-id", type=int, required=True)
    verify.set_defaults(
        handler=lambda store, reg, args: verify_reading(
            store, reg, args.reading_id, actor=args.actor
        )
    )


def _add_tariff_and_bill_ops(subparsers: SubParsers) -> None:
    tariff = subparsers.add_parser("activate-tariff", help="activate a draft tariff")
    tariff.add_argument("--tariff-id", type=int, required=True)
    tariff.set_defaults(
        handler=lambda store, reg, args: activate_tariff(
            store, reg, args.tariff_id, actor=args.actor
        )
    )
    reconcile = subparsers.add_parser("reconcile-bill", help="reconcile a bill")
    reconcile.add_argument("--bill-id", type=int, required=True)
    reconcile.add_argument("--tolerance-bp", type=int, default=200)
    reconcile.set_defaults(
        handler=lambda store, reg, args: reconcile_bill(
            store,
            reg,
            args.bill_id,
            tolerance_bp=args.tolerance_bp,
            actor=args.actor,
        )
    )
    for name, help_text, func in (
        ("approve-bill", "approve a reconciled bill", approve_bill),
        ("pay-bill", "mark an approved bill paid", pay_bill),
    ):
        cmd = subparsers.add_parser(name, help=help_text)
        cmd.add_argument("--bill-id", type=int, required=True)
        cmd.set_defaults(
            handler=lambda store, reg, args, func=func: func(
                store, reg, args.bill_id, actor=args.actor
            )
        )


def _add_allocate_bill(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("allocate-bill", help="split a bill by cost centre")
    cmd.add_argument("--bill-id", type=int, required=True)
    cmd.add_argument(
        "--share",
        action="append",
        required=True,
        help="CODE:CENTRE:WEIGHT[:LINE_ID], repeat per centre",
    )
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "allocations": allocate_bill(
                store,
                reg,
                args.bill_id,
                _parse_shares(args.share),
                actor=args.actor,
            )
        }
    )


def _add_demand_and_certificate_ops(subparsers: SubParsers) -> None:
    demand = subparsers.add_parser("record-demand-event", help="record peak demand")
    demand.add_argument("--code", required=True)
    demand.add_argument("--meter-id", type=int, required=True)
    demand.add_argument("--occurred-on", required=True, help="ISO date")
    demand.add_argument("--peak-kw", type=int, required=True)
    demand.add_argument("--duration-minutes", type=int, default=0)
    demand.add_argument("--demand-cents-per-kw", type=int, required=True)
    demand.add_argument("--excess-demand-bp", type=int, default=15000)
    demand.set_defaults(
        handler=lambda store, reg, args: record_demand_event(
            store,
            reg,
            code=args.code,
            meter_id=args.meter_id,
            occurred_on=args.occurred_on,
            peak_kw=args.peak_kw,
            duration_minutes=args.duration_minutes,
            demand_cents_per_kw=args.demand_cents_per_kw,
            excess_demand_bp=args.excess_demand_bp,
            actor=args.actor,
        )
    )
    retire = subparsers.add_parser("retire-certificate", help="retire certificate kWh")
    retire.add_argument("--certificate-id", type=int, required=True)
    retire.add_argument("--kwh", type=int, required=True)
    retire.add_argument("--retired-on", required=True, help="ISO date")
    retire.set_defaults(
        handler=lambda store, reg, args: retire_certificate(
            store,
            reg,
            args.certificate_id,
            kwh=args.kwh,
            retired_on=args.retired_on,
            actor=args.actor,
        )
    )
    sweep = subparsers.add_parser("sweep-certificates", help="expire old certificates")
    sweep.add_argument("--on", required=True, help="ISO date")
    sweep.set_defaults(
        handler=lambda store, reg, args: sweep_expired_certificates(
            store, reg, on_date=args.on, actor=args.actor
        )
    )


def _add_carbon_and_meter_ops(subparsers: SubParsers) -> None:
    carbon = subparsers.add_parser("post-carbon-entry", help="post a carbon entry")
    carbon.add_argument("--code", required=True)
    carbon.add_argument("--facility-id", type=int, required=True)
    carbon.add_argument("--period-start", required=True, help="ISO date")
    carbon.add_argument("--period-end", required=True, help="ISO date")
    carbon.add_argument("--energy-kwh", type=int, required=True)
    carbon.add_argument("--processed-kg", type=int, required=True)
    carbon.add_argument("--emission-factor-g-per-kwh", type=int, required=True)
    carbon.set_defaults(
        handler=lambda store, reg, args: post_carbon_entry(
            store,
            reg,
            code=args.code,
            facility_id=args.facility_id,
            period_start=args.period_start,
            period_end=args.period_end,
            energy_kwh=args.energy_kwh,
            processed_kg=args.processed_kg,
            emission_factor_g_per_kwh=args.emission_factor_g_per_kwh,
            actor=args.actor,
        )
    )
    replace = subparsers.add_parser("replace-meter", help="retire and replace a meter")
    replace.add_argument("--meter-id", type=int, required=True)
    replace.add_argument("--code", required=True)
    replace.add_argument("--name", required=True)
    replace.add_argument("--installed-on", required=True, help="ISO date")
    replace.add_argument("--serial-ref", default="")
    replace.set_defaults(
        handler=lambda store, reg, args: replace_meter(
            store,
            reg,
            args.meter_id,
            code=args.code,
            name=args.name,
            installed_on=args.installed_on,
            serial_ref=args.serial_ref,
            actor=args.actor,
        )
    )


def _add_energy_report(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("energy-report", help="energy and utilities report")
    cmd.add_argument("--on", required=True, help="ISO date for unpaid bills")
    cmd.add_argument("--month", default=None, help="YYYY-MM consumption filter")
    cmd.add_argument("--processed-kg", type=int, default=0)
    cmd.set_defaults(
        handler=lambda store, reg, args: {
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
    )


def _add_target_and_void_ops(subparsers: SubParsers) -> None:
    target = subparsers.add_parser("evaluate-energy-target", help="evaluate a consumption target")
    target.add_argument("--target-id", type=int, required=True)
    target.set_defaults(
        handler=lambda store, reg, args: evaluate_energy_target(
            store, reg, args.target_id, actor=args.actor
        )
    )
    void = subparsers.add_parser("void-allocations", help="void a bill's live allocations")
    void.add_argument("--bill-id", type=int, required=True)
    void.set_defaults(
        handler=lambda store, reg, args: void_bill_allocations(
            store, reg, args.bill_id, actor=args.actor
        )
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


def _add_query_ops(subparsers: SubParsers) -> None:
    variance = subparsers.add_parser("bill-variance", help="show bill variance")
    variance.add_argument("--bill-id", type=int, required=True)
    variance.set_defaults(handler=lambda store, reg, args: _bill_variance(store, reg, args.bill_id))
    remaining = subparsers.add_parser(
        "certificate-remaining", help="show certificate remaining kWh"
    )
    remaining.add_argument("--certificate-id", type=int, required=True)
    remaining.set_defaults(
        handler=lambda store, reg, args: _certificate_remaining(store, reg, args.certificate_id)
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
