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
from sortmark.energy import activate_tariff, record_reading, reconcile_bill, verify_reading
from sortmark.energy_reports import AllocationShare, allocate_bill, approve_bill, pay_bill
from sortmark.errors import ValidationError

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
        shares.append(AllocationShare(code=parts[0], cost_centre=parts[1],
                                      weight=weight, line_id=line_id))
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
            store, reg, code=args.code, meter_id=args.meter_id,
            read_on=args.read_on, register_kwh=args.register_kwh,
            kind=args.kind, actor=args.actor,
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
            store, reg, args.bill_id, tolerance_bp=args.tolerance_bp,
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
    cmd.add_argument("--share", action="append", required=True,
                     help="CODE:CENTRE:WEIGHT[:LINE_ID], repeat per centre")
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "allocations": allocate_bill(
                store, reg, args.bill_id, _parse_shares(args.share),
                actor=args.actor,
            )
        }
    )
