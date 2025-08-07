"""Sortmark command-line interface.

Global flags: ``--db PATH`` (default ``sortmark.db``) and
``--actor NAME`` recorded in the audit log. Entity groups are built
from specs; domain commands sit alongside them. All output is JSON;
errors print a JSON object to stderr and exit 1.

With ``--as-user ID`` the command also requires the permission
mapped in :data:`COMMAND_PERMISSIONS` (entity reads need
``record.read``, entity writes ``record.write``); the user must be
active and hold the permission through a role. Without it the CLI
runs under the local trust model in ``docs/security.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from sortmark import __version__
from sortmark.app import build_registry, open_store
from sortmark.cli_carbon import CARBON_COMMAND_PERMISSIONS, add_carbon_commands
from sortmark.cli_collections import COLLECTIONS_COMMAND_PERMISSIONS, add_collections_commands
from sortmark.cli_common import add_entity_group, emit
from sortmark.cli_compliance import COMPLIANCE_COMMAND_PERMISSIONS, add_compliance_commands
from sortmark.cli_contracts import add_contract_commands
from sortmark.cli_core import add_core_commands
from sortmark.cli_domain import add_domain_commands
from sortmark.cli_energy import ENERGY_COMMAND_PERMISSIONS, add_energy_commands
from sortmark.cli_ewaste import EWASTE_COMMAND_PERMISSIONS, add_ewaste_commands
from sortmark.cli_finance import FINANCE_COMMAND_PERMISSIONS, add_finance_commands
from sortmark.cli_fire import FIRE_COMMAND_PERMISSIONS, add_fire_commands
from sortmark.cli_fleet import FLEET_COMMAND_PERMISSIONS, add_fleet_commands
from sortmark.cli_glass import GLASS_COMMAND_PERMISSIONS, add_glass_commands
from sortmark.cli_inbound import add_inbound_commands
from sortmark.cli_lab import add_lab_commands
from sortmark.cli_logistics import add_logistics_commands
from sortmark.cli_maintenance import add_maintenance_commands
from sortmark.cli_metals import METALS_COMMAND_PERMISSIONS, add_metals_commands
from sortmark.cli_ops import add_ops_commands
from sortmark.cli_organics import ORGANICS_COMMAND_PERMISSIONS, add_organics_commands
from sortmark.cli_packaging import PACKAGING_COMMAND_PERMISSIONS, add_packaging_commands
from sortmark.cli_paper import PAPER_COMMAND_PERMISSIONS, add_paper_commands
from sortmark.cli_planning import PLANNING_COMMAND_PERMISSIONS, add_planning_commands
from sortmark.cli_plastics import PLASTICS_COMMAND_PERMISSIONS, add_plastics_commands
from sortmark.cli_procurement import (
    PROCUREMENT_COMMAND_PERMISSIONS,
    add_procurement_commands,
)
from sortmark.cli_rdf import RDF_COMMAND_PERMISSIONS, add_rdf_commands
from sortmark.cli_residual import RESIDUAL_COMMAND_PERMISSIONS, add_residual_commands
from sortmark.cli_safety import add_safety_commands
from sortmark.cli_services import SERVICES_COMMAND_PERMISSIONS, add_services_commands
from sortmark.cli_textiles import TEXTILES_COMMAND_PERMISSIONS, add_textiles_commands
from sortmark.cli_timber import TIMBER_COMMAND_PERMISSIONS, add_timber_commands
from sortmark.cli_tyres import TYRES_COMMAND_PERMISSIONS, add_tyres_commands
from sortmark.cli_warehouse import WAREHOUSE_COMMAND_PERMISSIONS, add_warehouse_commands
from sortmark.cli_water import WATER_COMMAND_PERMISSIONS, add_water_commands
from sortmark.errors import SortmarkError
from sortmark.observability import (
    COMMAND_SECONDS,
    COMMANDS,
    capture_error,
    configure_logging,
    get_logger,
    init_error_tracking,
)
from sortmark.people import require_permission

COMMAND_PERMISSIONS = {
    "init": "data.admin",
    "health": "report.view",
    "serve-health": "report.view",
    "metrics": "report.view",
    "receive-load": "load.accept",
    "process-load": "load.accept",
    "grade-bale": "bale.grade",
    "price-shipment": "shipment.dispatch",
    "mass-balance": "report.view",
    "equipment-due": "report.view",
    "status-counts": "report.view",
    "audit": "report.view",
    "export": "data.admin",
    "import": "data.admin",
    "backup": "data.admin",
    "assign-role": "user.admin",
    "revoke-role": "user.admin",
    "authorize": "report.view",
    "expire-passes": "gate.revoke",
    "overdue-passes": "report.view",
    "overdue-visitors": "report.view",
    "diversion": "report.view",
    "permit-due": "report.view",
    "receivables-ageing": "report.view",
    "settlements-report": "report.view",
    "headcount": "report.view",
    "allocate-payment": "commercial.write",
    "build-settlement": "commercial.write",
    "invoice-shipment": "invoice.issue",
    "apply-credit-note": "commercial.write",
    "schedule-shift": "shift.roster",
    "check-in-vehicle": "vehicle.checkin",
    "check-out-vehicle": "vehicle.checkin",
    "sign-in-visitor": "visitor.signin",
    "sign-out-visitor": "visitor.signin",
    "issue-gate-pass": "gate.issue",
    "revoke-gate-pass": "gate.revoke",
    "activate-user": "user.admin",
    "suspend-user": "user.admin",
    "deactivate-user": "user.admin",
    "plan-residue": "residue.write",
    "dispatch-residue": "residue.write",
    "accept-residue": "residue.write",
    "reject-residue": "residue.write",
    "record-emission": "env.write",
    "record-effluent": "env.write",
    "schedule-retest": "env.write",
    "overdue-retests": "report.view",
    "open-work-order": "maintenance.write",
    "start-work-order": "maintenance.write",
    "hold-work-order": "maintenance.write",
    "resume-work-order": "maintenance.write",
    "cancel-work-order": "maintenance.write",
    "complete-work-order": "maintenance.write",
    "generate-due-work": "maintenance.write",
    "escalate-work-orders": "maintenance.write",
    "complete-schedule": "maintenance.write",
    "overdue-schedules": "report.view",
    "receive-spare": "maintenance.write",
    "issue-spare": "maintenance.write",
    "return-spare": "maintenance.write",
    "adjust-spare": "maintenance.write",
    "record-downtime": "maintenance.write",
    "verify-downtime": "maintenance.write",
    "low-stock": "report.view",
    "availability-report": "report.view",
    "overdue-work-orders": "report.view",
    "maintenance-report": "report.view",
    "build-scorecard": "quality.write",
    "publish-scorecard": "quality.write",
    "start-audit": "quality.write",
    "complete-audit": "quality.write",
    "cancel-audit": "quality.write",
    "raise-finding": "quality.write",
    "acknowledge-finding": "quality.write",
    "escalate-finding": "quality.write",
    "verify-finding": "quality.write",
    "correct-finding": "quality.write",
    "close-finding": "quality.write",
    "lodge-appeal": "quality.write",
    "review-appeal": "quality.write",
    "withdraw-appeal": "quality.write",
    "decide-appeal": "quality.write",
    "create-sampling-plan": "quality.write",
    "activate-sampling-plan": "quality.write",
    "schedule-sampling": "quality.write",
    "assign-sample": "quality.write",
    "collect-sample": "quality.write",
    "verify-sample-event": "quality.write",
    "waive-sample-event": "quality.write",
    "sweep-missed-samples": "quality.write",
    "supplier-quality": "report.view",
    "contamination-trend": "report.view",
    "published-scorecards": "report.view",
    "findings-summary": "report.view",
    "appeal-outcomes": "report.view",
    "sampling-compliance": "report.view",
    "quote-haulage": "report.view",
    "book-dispatch": "shipment.dispatch",
    "allocate-bale": "shipment.dispatch",
    "start-loading": "shipment.dispatch",
    "dispatch-load": "shipment.dispatch",
    "deliver-load": "shipment.dispatch",
    "cancel-load": "shipment.dispatch",
    "export-checklist": "shipment.dispatch",
    "prepare-export-doc": "shipment.dispatch",
    "verify-export-doc": "shipment.dispatch",
    "logistics-report": "report.view",
    "issue-permit": "safety.write",
    "close-permit": "safety.write",
    "expire-permits": "safety.write",
    "risk-score": "report.view",
    "assess-risk": "safety.write",
    "approve-risk": "safety.write",
    "severity-score": "report.view",
    "apply-lockout": "safety.write",
    "release-lockout": "safety.write",
    "create-incident-action": "safety.write",
    "complete-incident-action": "safety.write",
    "overdue-actions-sweep": "safety.write",
    "resolve-incident": "safety.write",
    "complete-inspection": "safety.write",
    "conduct-drill": "safety.write",
    "issue-ppe": "safety.write",
    "complete-training": "safety.write",
    "safety-report": "report.view",
    "register-sample": "lab.write",
    "seal-sample": "lab.write",
    "dispatch-sample": "lab.write",
    "receive-sample": "lab.write",
    "report-sample": "lab.write",
    "activate-spec-limit": "lab.write",
    "schedule-test": "lab.write",
    "start-test": "lab.write",
    "record-result": "lab.write",
    "verify-result": "lab.write",
    "issue-certificate": "lab.write",
    "revoke-certificate": "lab.write",
    "claim-valuation": "report.view",
    "open-claim": "lab.write",
    "add-claim-evidence": "lab.write",
    "verify-claim-evidence": "lab.write",
    "review-claim": "lab.write",
    "request-claim-evidence": "lab.write",
    "decide-claim": "lab.write",
    "settle-claim": "lab.write",
    "record-calibration": "lab.write",
    "verify-calibration": "lab.write",
    "lab-report": "report.view",
    "score-tender": "report.view",
    "award-tender": "contract.write",
    "activate-contract": "contract.write",
    "contract-blockers": "report.view",
    "record-delivery": "contract.write",
    "sign-amendment": "contract.write",
    "apply-amendment": "contract.write",
    "complete-milestone": "contract.write",
    "apply-price-review": "contract.write",
    "sweep-contracts": "contract.write",
    "contracts-report": "report.view",
    **ENERGY_COMMAND_PERMISSIONS,
    **FINANCE_COMMAND_PERMISSIONS,
    **SERVICES_COMMAND_PERMISSIONS,
    **PLANNING_COMMAND_PERMISSIONS,
    **PROCUREMENT_COMMAND_PERMISSIONS,
    **FLEET_COMMAND_PERMISSIONS,
    **WAREHOUSE_COMMAND_PERMISSIONS,
    **FIRE_COMMAND_PERMISSIONS,
    **PACKAGING_COMMAND_PERMISSIONS,
    **COLLECTIONS_COMMAND_PERMISSIONS,
    **COMPLIANCE_COMMAND_PERMISSIONS,
    **WATER_COMMAND_PERMISSIONS,
    **ORGANICS_COMMAND_PERMISSIONS,
    **RESIDUAL_COMMAND_PERMISSIONS,
    **CARBON_COMMAND_PERMISSIONS,
    **TEXTILES_COMMAND_PERMISSIONS,
    **GLASS_COMMAND_PERMISSIONS,
    **METALS_COMMAND_PERMISSIONS,
    **PLASTICS_COMMAND_PERMISSIONS,
    **PAPER_COMMAND_PERMISSIONS,
    **EWASTE_COMMAND_PERMISSIONS,
    **TYRES_COMMAND_PERMISSIONS,
    **TIMBER_COMMAND_PERMISSIONS,
    **RDF_COMMAND_PERMISSIONS,
}


def permission_for_command(command: str, action: str | None) -> str:
    """Permission a command needs under ``--as-user``."""
    if command in COMMAND_PERMISSIONS:
        return COMMAND_PERMISSIONS[command]
    if action in ("list", "show"):
        return "record.read"
    return "record.write"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sortmark", description=__doc__)
    parser.add_argument(
        "--db",
        default=os.environ.get("SORTMARK_DB", "sortmark.db"),
        help="SQLite database path (default $SORTMARK_DB or sortmark.db)",
    )
    parser.add_argument(
        "--actor",
        default=os.environ.get("SORTMARK_ACTOR", "cli"),
        help="actor recorded in audit log (default $SORTMARK_ACTOR or cli)",
    )
    parser.add_argument(
        "--as-user",
        type=int,
        default=None,
        help="require this active user's role permission for the command",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    registry = build_registry()
    for spec in registry.all():
        add_entity_group(subparsers, spec)

    add_core_commands(subparsers)

    add_domain_commands(subparsers)
    add_ops_commands(subparsers)
    add_maintenance_commands(subparsers)
    add_inbound_commands(subparsers)
    add_logistics_commands(subparsers)
    add_safety_commands(subparsers)
    add_lab_commands(subparsers)
    add_contract_commands(subparsers)
    add_energy_commands(subparsers)
    add_finance_commands(subparsers)
    add_services_commands(subparsers)
    add_planning_commands(subparsers)
    add_procurement_commands(subparsers)
    add_fleet_commands(subparsers)
    add_warehouse_commands(subparsers)
    add_fire_commands(subparsers)
    add_packaging_commands(subparsers)
    add_collections_commands(subparsers)
    add_compliance_commands(subparsers)
    add_water_commands(subparsers)
    add_organics_commands(subparsers)
    add_residual_commands(subparsers)
    add_carbon_commands(subparsers)
    add_textiles_commands(subparsers)
    add_glass_commands(subparsers)
    add_metals_commands(subparsers)
    add_plastics_commands(subparsers)
    add_paper_commands(subparsers)
    add_ewaste_commands(subparsers)
    add_tyres_commands(subparsers)
    add_timber_commands(subparsers)
    add_rdf_commands(subparsers)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging()
    init_error_tracking()
    logger = get_logger()
    registry = build_registry()
    store = open_store(args.db)
    started = time.monotonic()
    try:
        if args.as_user is not None:
            require_permission(
                store,
                args.as_user,
                permission_for_command(args.command, getattr(args, "action", None)),
            )
        result = args.handler(store, registry, args)
    except SortmarkError as exc:
        COMMANDS.labels(command=args.command, outcome="error").inc()
        logger.warning("command_failed", command=args.command, actor=args.actor, error=exc.code)
        print(json.dumps(exc.to_dict(), sort_keys=True), file=sys.stderr)
        return 1
    except Exception as exc:
        # Unhandled: report to error tracking (when configured),
        # then let the traceback surface unchanged.
        capture_error(exc)
        raise
    finally:
        COMMAND_SECONDS.labels(command=args.command).observe(time.monotonic() - started)
        store.close()
    COMMANDS.labels(command=args.command, outcome="ok").inc()
    logger.info("command_completed", command=args.command, actor=args.actor)
    emit(result)
    if args.command == "health" and result.get("status") != "ok":
        # The health command is the container healthcheck: a
        # degraded database must fail it, not just print JSON.
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
