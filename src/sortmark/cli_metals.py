"""Scrap metals CLI commands: lots, separation, bales, targets.

Entity groups cover record CRUD for the eight metals
entities; the commands here run the gated operations on top.
Write commands need the ``metals.write`` permission; the
combined report is a read.
"""

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    code_arg,
    facility_arg,
    id_handler,
    label_arg,
    on_arg,
    operator_arg,
    party_arg,
    report_handler,
)
from sortmark.domain_metals import METAL_TYPES
from sortmark.metals import accept_metal_lot, record_eddy_run, record_magnet_run
from sortmark.metals_reports import metals_report
from sortmark.metals_trading import (
    activate_metal_grade,
    advance_metal_bale,
    bale_metal,
    close_metal_target,
    complete_shear_order,
)

METALS_COMMAND_PERMISSIONS = {
    "accept-metal-lot": "metals.write",
    "record-magnet-run": "metals.write",
    "record-eddy-run": "metals.write",
    "activate-metal-grade": "metals.write",
    "complete-shear-order": "metals.write",
    "bale-metal": "metals.write",
    "advance-metal-bale": "metals.write",
    "close-metal-target": "metals.write",
    "metals-report": "report.view",
}


def add_metals_commands(subparsers: SubParsers) -> None:
    """Register metals domain commands on the parser."""
    add_domain_command(
        subparsers,
        "accept-metal-lot",
        "gate and price a scrap lot on moisture and contamination",
        (CommandArg("--lot-id", kind=int, required=True),),
        id_handler(accept_metal_lot, "lot_id"),
    )
    add_domain_command(
        subparsers,
        "record-magnet-run",
        "run an accepted lot over the magnet into ferrous and rest",
        (
            CommandArg("--lot-id", kind=int, required=True),
            code_arg(),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            operator_arg(),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--ferrous-kg", kind=int, required=True),
            CommandArg("--nonferrous-kg", kind=int, required=True),
            CommandArg("--reject-kg", kind=int, default=0),
            CommandArg("--magnet-strength-mt", kind=int, default=0),
        ),
        id_handler(
            record_magnet_run,
            "lot_id",
            "code",
            "run_on",
            "operator",
            "input_kg",
            "ferrous_kg",
            "nonferrous_kg",
            "reject_kg",
            "magnet_strength_mt",
        ),
    )
    add_domain_command(
        subparsers,
        "record-eddy-run",
        "run the non-ferrous fraction over the eddy separator",
        (
            CommandArg("--lot-id", kind=int, required=True),
            code_arg(),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            operator_arg(),
            CommandArg("--input-kg", kind=int, required=True),
            CommandArg("--recovered-kg", kind=int, required=True),
            CommandArg("--residue-kg", kind=int, required=True),
            CommandArg("--reject-kg", kind=int, default=0),
            CommandArg("--rotor-hz", kind=int, default=0),
        ),
        id_handler(
            record_eddy_run,
            "lot_id",
            "code",
            "run_on",
            "operator",
            "input_kg",
            "recovered_kg",
            "residue_kg",
            "reject_kg",
            "rotor_hz",
        ),
    )
    add_domain_command(
        subparsers,
        "activate-metal-grade",
        "activate a draft grade, pricing it from its band if unset",
        (CommandArg("--grade-id", kind=int, required=True),),
        id_handler(activate_metal_grade, "grade_id"),
    )
    add_domain_command(
        subparsers,
        "complete-shear-order",
        "complete a shear order with yield and scrap shares",
        (
            CommandArg("--order-id", kind=int, required=True),
            CommandArg("--output-kg", kind=int, required=True),
            CommandArg("--scrap-kg", kind=int, default=0),
        ),
        id_handler(complete_shear_order, "order_id", "output_kg", "scrap_kg"),
    )
    add_domain_command(
        subparsers,
        "bale-metal",
        "book a metal bale with density and total priced",
        (
            code_arg(),
            facility_arg(),
            label_arg(),
            CommandArg("--metal-type", required=True, choices=METAL_TYPES),
            CommandArg("--baled-on", required=True, help_text="ISO date"),
            CommandArg("--kg", kind=int, required=True),
            CommandArg("--length-mm", kind=int, required=True),
            CommandArg("--width-mm", kind=int, required=True),
            CommandArg("--height-mm", kind=int, required=True),
            CommandArg("--price-cents-per-kg", kind=int, default=0),
            CommandArg("--metal-lot-id", kind=int),
            CommandArg("--metal-grade-id", kind=int),
            party_arg(),
        ),
        call_handler(
            bale_metal,
            "code",
            "facility_id",
            "label",
            "metal_type",
            "baled_on",
            "kg",
            "length_mm",
            "width_mm",
            "height_mm",
            "price_cents_per_kg",
            "metal_lot_id",
            "metal_grade_id",
            "party_id",
        ),
    )
    add_domain_command(
        subparsers,
        "advance-metal-bale",
        "reserve, ship or restore a metal bale",
        (
            CommandArg("--bale-id", kind=int, required=True),
            CommandArg(
                "--to-status",
                required=True,
                choices=("reserved", "shipped", "stored"),
            ),
        ),
        id_handler(advance_metal_bale, "bale_id", "to_status"),
    )
    add_domain_command(
        subparsers,
        "close-metal-target",
        "close a metal target met or missed on its actual weight",
        (
            CommandArg("--target-id", kind=int, required=True),
            CommandArg("--actual-kg", kind=int),
        ),
        id_handler(close_metal_target, "target_id", "actual_kg"),
    )
    add_domain_command(
        subparsers,
        "metals-report",
        "scrap metals sorting and trading report",
        (on_arg(),),
        report_handler(metals_report, "on_date=on"),
    )
