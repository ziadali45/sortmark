"""Core CLI commands: database, loads, bales, reports, transfer."""

from __future__ import annotations

import argparse

from sortmark.audit import audit_counts, audit_trail
from sortmark.bales import grade_bale, price_shipment
from sortmark.health_server import serve_health
from sortmark.loads import process_load, receive_load
from sortmark.observability import health, render_metrics
from sortmark.reports import equipment_due, mass_balance, status_counts
from sortmark.transfer import backup_database, read_import, write_export


def add_core_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register the core (non-domain) commands on ``subparsers``."""
    subparsers.add_parser("init", help="create/migrate the database").set_defaults(
        handler=lambda store, reg, args: {"migrations": store.applied_migrations()}
    )
    subparsers.add_parser("health", help="database health check").set_defaults(
        handler=lambda store, reg, args: health(store)
    )
    subparsers.add_parser("metrics", help="Prometheus metrics text").set_defaults(
        handler=lambda store, reg, args: {"metrics": render_metrics()}
    )
    serve = subparsers.add_parser(
        "serve-health", help="serve HTTP /health /ready /metrics endpoints"
    )
    serve.add_argument("--host", default="127.0.0.1", help="bind host (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8080, help="bind port (default 8080)")
    serve.set_defaults(
        handler=lambda store, reg, args: serve_health(store, host=args.host, port=args.port)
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
    counts.set_defaults(
        handler=lambda store, reg, args: status_counts(store, args.table, reg)
    )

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
