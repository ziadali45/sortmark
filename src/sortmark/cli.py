"""Sortmark command-line interface.

Global flags: ``--db PATH`` (default ``sortmark.db``) and
``--actor NAME`` recorded in the audit log. Entity groups are built
from specs; domain commands sit alongside them. All output is JSON;
errors print a JSON object to stderr and exit 1.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from sortmark import __version__
from sortmark.app import build_registry, open_store
from sortmark.audit import audit_counts, audit_trail
from sortmark.bales import grade_bale, price_shipment
from sortmark.cli_common import add_entity_group, emit
from sortmark.cli_domain import add_domain_commands
from sortmark.cli_ops import add_ops_commands
from sortmark.errors import SortmarkError
from sortmark.loads import process_load, receive_load
from sortmark.observability import (
    COMMAND_SECONDS,
    COMMANDS,
    configure_logging,
    get_logger,
    health,
    render_metrics,
)
from sortmark.reports import equipment_due, mass_balance, status_counts
from sortmark.transfer import backup_database, read_import, write_export


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sortmark", description=__doc__)
    parser.add_argument("--db", default="sortmark.db", help="SQLite database path")
    parser.add_argument("--actor", default="cli", help="actor recorded in audit log")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    registry = build_registry()
    for spec in registry.all():
        add_entity_group(subparsers, spec)

    subparsers.add_parser("init", help="create/migrate the database").set_defaults(
        handler=lambda store, reg, args: {"migrations": store.applied_migrations()}
    )
    subparsers.add_parser("health", help="database health check").set_defaults(
        handler=lambda store, reg, args: health(store)
    )
    subparsers.add_parser("metrics", help="Prometheus metrics text").set_defaults(
        handler=lambda store, reg, args: {"metrics": render_metrics()}
    )

    receive = subparsers.add_parser("receive-load", help="weigh and accept/reject a load")
    for flag, kind in (
        ("code", str),
        ("facility-id", int),
        ("party-id", int),
        ("material-id", int),
        ("gross-kg", int),
        ("tare-kg", int),
        ("contamination-bp", int),
        ("arrived-on", str),
    ):
        receive.add_argument(f"--{flag}", type=kind, required=True)
    receive.set_defaults(
        handler=lambda store, reg, args: receive_load(
            store,
            reg,
            {
                "code": args.code,
                "facility_id": args.facility_id,
                "party_id": args.party_id,
                "material_id": args.material_id,
                "gross_kg": args.gross_kg,
                "tare_kg": args.tare_kg,
                "contamination_bp": args.contamination_bp,
                "arrived_on": args.arrived_on,
            },
            actor=args.actor,
        )
    )

    process = subparsers.add_parser("process-load", help="mark an accepted load processed")
    process.add_argument("id", type=int)
    process.set_defaults(
        handler=lambda store, reg, args: process_load(store, reg, args.id, actor=args.actor)
    )

    grade = subparsers.add_parser("grade-bale", help="grade a bale by contamination")
    grade.add_argument("id", type=int)
    grade.set_defaults(
        handler=lambda store, reg, args: grade_bale(store, reg, args.id, actor=args.actor)
    )

    price = subparsers.add_parser("price-shipment", help="price a shipment in cents")
    price.add_argument("id", type=int)
    price.set_defaults(
        handler=lambda store, reg, args: price_shipment(store, reg, args.id, actor=args.actor)
    )

    balance = subparsers.add_parser("mass-balance", help="inbound/baled/shipped by material")
    balance.add_argument("--facility-id", type=int, default=None)
    balance.set_defaults(handler=lambda store, reg, args: mass_balance(store, args.facility_id))

    due = subparsers.add_parser("equipment-due", help="equipment past service interval")
    due.add_argument("--on", required=True, help="ISO date")
    due.set_defaults(handler=lambda store, reg, args: equipment_due(store, args.on))

    counts = subparsers.add_parser("status-counts", help="record counts by status")
    counts.add_argument("table")
    counts.set_defaults(handler=lambda store, reg, args: status_counts(store, args.table))

    audit = subparsers.add_parser("audit", help="recent audit events")
    audit.add_argument("--entity", default=None)
    audit.add_argument("--limit", type=int, default=100)
    audit.set_defaults(
        handler=lambda store, reg, args: {
            "counts": audit_counts(store),
            "events": audit_trail(store, entity=args.entity, limit=args.limit),
        }
    )
    export = subparsers.add_parser("export", help="export all records to JSON")
    export.add_argument("path")
    export.set_defaults(
        handler=lambda store, reg, args: {"bytes": write_export(store, reg, args.path)}
    )

    import_cmd = subparsers.add_parser("import", help="import a JSON export")
    import_cmd.add_argument("path")
    import_cmd.set_defaults(
        handler=lambda store, reg, args: {"imported": read_import(store, reg, args.path)}
    )

    backup = subparsers.add_parser("backup", help="back up the database file")
    backup.add_argument("path")
    backup.set_defaults(
        handler=lambda store, reg, args: {"bytes": backup_database(store, args.path)}
    )
    add_domain_commands(subparsers)
    add_ops_commands(subparsers)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging()
    logger = get_logger()
    registry = build_registry()
    store = open_store(args.db)
    started = time.monotonic()
    try:
        result = args.handler(store, registry, args)
    except SortmarkError as exc:
        COMMANDS.labels(command=args.command, outcome="error").inc()
        logger.warning("command_failed", command=args.command, actor=args.actor, error=exc.code)
        print(json.dumps(exc.to_dict(), sort_keys=True), file=sys.stderr)
        return 1
    finally:
        COMMAND_SECONDS.labels(command=args.command).observe(time.monotonic() - started)
        store.close()
    COMMANDS.labels(command=args.command, outcome="ok").inc()
    logger.info("command_completed", command=args.command, actor=args.actor)
    emit(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
