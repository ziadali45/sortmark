"""Water CLI commands: readings, runs, quality, leaks, targets.

Entity groups cover record CRUD for the eight water entities;
the commands here run the gated operations on top. Write
commands need the ``water.write`` permission; the combined
report is a read.
"""

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    call_handler,
    code_arg,
    facility_arg,
    id_handler,
    on_arg,
    operator_arg,
    report_handler,
)
from sortmark.water import (
    clean_tank,
    close_water_target,
    record_dust_run,
    record_quality_test,
    record_tank_reading,
    record_washdown,
    refill_tank,
    repair_leak,
)
from sortmark.water_reports import water_report

WATER_COMMAND_PERMISSIONS = {
    "record-tank-reading": "water.write",
    "record-dust-run": "water.write",
    "record-washdown": "water.write",
    "record-quality-test": "water.write",
    "refill-tank": "water.write",
    "clean-tank": "water.write",
    "repair-leak": "water.write",
    "close-water-target": "water.write",
    "water-report": "report.view",
}


def add_water_commands(subparsers: SubParsers) -> None:
    """Register water domain commands on the parser."""
    add_domain_command(
        subparsers,
        "record-tank-reading",
        "record a tank level reading",
        (
            CommandArg("--tank-id", kind=int, required=True),
            code_arg(),
            CommandArg("--read-on", required=True, help_text="ISO date"),
            CommandArg("--reader", required=True),
            CommandArg("--level-litres", kind=int, required=True),
        ),
        id_handler(record_tank_reading, "tank_id", "code", "read_on", "reader", "level_litres"),
    )
    add_domain_command(
        subparsers,
        "record-dust-run",
        "record a dust suppression run",
        (
            code_arg(),
            facility_arg(),
            CommandArg("--area", required=True),
            CommandArg("--run-on", required=True, help_text="ISO date"),
            operator_arg(),
            CommandArg("--duration-minutes", kind=int, required=True),
            CommandArg("--litres-used", kind=int, required=True),
            CommandArg("--tank-id", kind=int),
        ),
        call_handler(
            record_dust_run,
            "code",
            "facility_id",
            "area",
            "run_on",
            "operator",
            "duration_minutes",
            "litres_used",
            "tank_id",
        ),
    )
    add_domain_command(
        subparsers,
        "record-washdown",
        "record a washdown event",
        (
            code_arg(),
            facility_arg(),
            CommandArg("--area", required=True),
            CommandArg("--washed-on", required=True, help_text="ISO date"),
            operator_arg(),
            CommandArg("--litres-used", kind=int, required=True),
            CommandArg("--detergent-ml", kind=int, default=0),
            CommandArg("--tank-id", kind=int),
        ),
        call_handler(
            record_washdown,
            "code",
            "facility_id",
            "area",
            "washed_on",
            "operator",
            "litres_used",
            "detergent_ml",
            "tank_id",
        ),
    )
    add_domain_command(
        subparsers,
        "record-quality-test",
        "record a water quality test",
        (
            code_arg(),
            facility_arg(),
            CommandArg("--tested-on", required=True, help_text="ISO date"),
            CommandArg("--tester", required=True),
            CommandArg("--ph-x10", kind=int, required=True),
            CommandArg("--turbidity-ntu-x10", kind=int, required=True),
            CommandArg("--conductivity-us-cm", kind=int, required=True),
            CommandArg("--source-id", kind=int),
            CommandArg("--tank-id", kind=int),
        ),
        call_handler(
            record_quality_test,
            "code",
            "facility_id",
            "tested_on",
            "tester",
            "ph_x10",
            "turbidity_ntu_x10",
            "conductivity_us_cm",
            "source_id",
            "tank_id",
        ),
    )
    add_domain_command(
        subparsers,
        "refill-tank",
        "refill a water tank from its source",
        (
            CommandArg("--tank-id", kind=int, required=True),
            CommandArg("--litres", kind=int, required=True),
        ),
        id_handler(refill_tank, "tank_id", "litres"),
    )
    add_domain_command(
        subparsers,
        "clean-tank",
        "clean a water tank and return it to service",
        (
            CommandArg("--tank-id", kind=int, required=True),
            CommandArg("--cleaned-on", required=True, help_text="ISO date"),
        ),
        id_handler(clean_tank, "tank_id", "cleaned_on"),
    )
    add_domain_command(
        subparsers,
        "repair-leak",
        "repair an open leak report",
        (
            CommandArg("--leak-id", kind=int, required=True),
            CommandArg("--repaired-on", required=True, help_text="ISO date"),
        ),
        id_handler(repair_leak, "leak_id", "repaired_on"),
    )
    add_domain_command(
        subparsers,
        "close-water-target",
        "close a water target on its actual use",
        (
            CommandArg("--target-id", kind=int, required=True),
            CommandArg("--actual-litres", kind=int, required=True),
        ),
        id_handler(close_water_target, "target_id", "actual_litres"),
    )
    add_domain_command(
        subparsers,
        "water-report",
        "water management report",
        (on_arg(),),
        report_handler(water_report, "on_date=on"),
    )
