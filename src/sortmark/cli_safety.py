"""Safety CLI commands: permits, risk, lockout, actions, reports.

Entity groups (``cli_common``) cover record CRUD for the nine
safety entities; the commands here run the gated domain operations
on top, so nothing in :mod:`sortmark.safety` or
:mod:`sortmark.safety_reports` is library-only. Every handler
returns JSON-serialisable data and records ``--actor`` in the audit
log through the domain functions.
"""

from __future__ import annotations

import argparse

from sortmark.cli_common import (
    CommandArg,
    SubParsers,
    add_domain_command,
    id_handler,
    values_handler,
)
from sortmark.safety import (
    apply_lockout,
    approve_risk_assessment,
    assess_risk,
    close_permit,
    complete_incident_action,
    create_incident_action,
    expire_permits,
    incident_severity_score,
    issue_permit,
    overdue_actions_sweep,
    release_lockout,
    resolve_incident,
    risk_band,
    risk_score,
    severity_band,
)
from sortmark.safety_reports import (
    active_lockouts,
    complete_inspection,
    complete_training,
    conduct_drill,
    drill_compliance_by_facility,
    hazard_status_totals,
    inspection_scores_by_facility,
    issue_ppe,
    overdue_incident_actions,
    permit_status_totals,
    permits_expiring,
    ppe_cost_by_item,
    risk_band_totals,
    safety_summary,
    trainings_expiring,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _expire(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return {"expired": expire_permits(store, registry, on_date=args.on, actor=args.actor)}


def _add_permit_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "issue-permit",
        "issue an active safety permit",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--equipment-id", kind=int),
            CommandArg("--holder-user-id", kind=int),
            CommandArg("--party-id", kind=int),
            CommandArg("--permit-type", default="general"),
            CommandArg("--title", required=True),
            CommandArg("--valid-from", required=True, help_text="ISO date"),
            CommandArg("--valid-to", required=True, help_text="ISO date"),
        ),
        values_handler(
            issue_permit,
            "code",
            "facility_id",
            "equipment_id",
            "holder_user_id",
            "party_id",
            "permit_type",
            "title",
            "valid_from",
            "valid_to",
        ),
    )
    add_domain_command(
        subparsers,
        "close-permit",
        "close an active safety permit",
        (
            CommandArg("--permit-id", kind=int, required=True),
            CommandArg("--closed-on", required=True, help_text="ISO date"),
        ),
        id_handler(close_permit, "permit_id", "closed_on"),
    )
    add_domain_command(
        subparsers,
        "expire-permits",
        "expire permits past their window",
        (CommandArg("--on", required=True, help_text="ISO date"),),
        _expire,
    )


def _risk_score(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    score = risk_score(args.likelihood, args.consequence)
    return {"risk_score": score, "band": risk_band(score)}


def _severity_score(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    score = incident_severity_score(
        args.severity, injuries=args.injuries, lost_days=args.lost_days, near_miss=args.near_miss
    )
    return {"severity_score": score, "band": severity_band(score)}


def _approve_risk(
    store: Store, registry: SpecRegistry, args: argparse.Namespace
) -> dict[str, object]:
    return approve_risk_assessment(
        store, registry, args.assessment_id, on_date=args.on, actor=args.actor
    )


def _add_risk_commands(subparsers: SubParsers) -> None:
    add_domain_command(
        subparsers,
        "risk-score",
        "score a five-by-five risk",
        (
            CommandArg("--likelihood", kind=int, required=True),
            CommandArg("--consequence", kind=int, required=True),
        ),
        _risk_score,
    )
    add_domain_command(
        subparsers,
        "assess-risk",
        "record a scored risk assessment",
        (
            CommandArg("--code", required=True),
            CommandArg("--facility-id", kind=int, required=True),
            CommandArg("--equipment-id", kind=int),
            CommandArg("--assessor-user-id", kind=int, required=True),
            CommandArg("--title", required=True),
            CommandArg("--likelihood", kind=int, required=True),
            CommandArg("--consequence", kind=int, required=True),
            CommandArg("--assessed-on", required=True, help_text="ISO date"),
            CommandArg("--review-on", required=True, help_text="ISO date"),
        ),
        values_handler(
            assess_risk,
            "code",
            "facility_id",
            "equipment_id",
            "assessor_user_id",
            "title",
            "likelihood",
            "consequence",
            "assessed_on",
            "review_on",
        ),
    )
    add_domain_command(
        subparsers,
        "approve-risk",
        "approve a risk assessment",
        (
            CommandArg("--assessment-id", kind=int, required=True),
            CommandArg("--on", required=True, help_text="ISO date"),
        ),
        _approve_risk,
    )
    add_domain_command(
        subparsers,
        "severity-score",
        "score incident severity",
        (
            CommandArg("--severity", required=True),
            CommandArg("--injuries", kind=int, default=0),
            CommandArg("--lost-days", kind=int, default=0),
            CommandArg("--near-miss", store_true=True),
        ),
        _severity_score,
    )


def _add_lockout_commands(subparsers: SubParsers) -> None:
    apply_cmd = subparsers.add_parser("apply-lockout", help="lock out a machine")
    apply_cmd.add_argument("--code", required=True)
    apply_cmd.add_argument("--equipment-id", type=int, required=True)
    apply_cmd.add_argument("--applied-by-user-id", type=int, required=True)
    apply_cmd.add_argument("--reason", required=True)
    apply_cmd.add_argument("--applied-on", required=True, help="ISO date")
    apply_cmd.set_defaults(
        handler=lambda store, reg, args: apply_lockout(
            store,
            reg,
            {
                "code": args.code,
                "equipment_id": args.equipment_id,
                "applied_by_user_id": args.applied_by_user_id,
                "reason": args.reason,
                "applied_on": args.applied_on,
            },
            actor=args.actor,
        )
    )
    release = subparsers.add_parser("release-lockout", help="release a lockout")
    release.add_argument("--lockout-id", type=int, required=True)
    release.add_argument("--released-on", required=True, help="ISO date")
    release.add_argument("--released-by", required=True)
    release.set_defaults(
        handler=lambda store, reg, args: release_lockout(
            store,
            reg,
            args.lockout_id,
            released_on=args.released_on,
            released_by=args.released_by,
            actor=args.actor,
        )
    )


def _add_action_commands(subparsers: SubParsers) -> None:
    create = subparsers.add_parser(
        "create-incident-action", help="open a corrective action on an incident"
    )
    create.add_argument("--code", required=True)
    create.add_argument("--incident-id", type=int, required=True)
    create.add_argument("--owner-user-id", type=int, required=True)
    create.add_argument("--title", required=True)
    create.add_argument("--priority", default="medium")
    create.add_argument("--due-on", required=True, help="ISO date")
    create.set_defaults(
        handler=lambda store, reg, args: create_incident_action(
            store,
            reg,
            {
                "code": args.code,
                "incident_id": args.incident_id,
                "owner_user_id": args.owner_user_id,
                "title": args.title,
                "priority": args.priority,
                "due_on": args.due_on,
            },
            actor=args.actor,
        )
    )
    complete = subparsers.add_parser(
        "complete-incident-action", help="complete a corrective action"
    )
    complete.add_argument("--action-id", type=int, required=True)
    complete.add_argument("--completed-on", required=True, help="ISO date")
    complete.set_defaults(
        handler=lambda store, reg, args: complete_incident_action(
            store, reg, args.action_id, completed_on=args.completed_on, actor=args.actor
        )
    )
    sweep = subparsers.add_parser("overdue-actions-sweep", help="mark actions past due as overdue")
    sweep.add_argument("--on", required=True, help="ISO date")
    sweep.set_defaults(
        handler=lambda store, reg, args: {
            "overdue": overdue_actions_sweep(store, reg, on_date=args.on, actor=args.actor)
        }
    )
    resolve = subparsers.add_parser(
        "resolve-incident", help="resolve an incident with no open actions"
    )
    resolve.add_argument("--incident-id", type=int, required=True)
    resolve.set_defaults(
        handler=lambda store, reg, args: resolve_incident(
            store, reg, args.incident_id, actor=args.actor
        )
    )


def _add_completion_commands(subparsers: SubParsers) -> None:
    inspection = subparsers.add_parser(
        "complete-inspection", help="complete and score a safety inspection"
    )
    inspection.add_argument("--inspection-id", type=int, required=True)
    inspection.add_argument("--completed-on", required=True, help="ISO date")
    inspection.add_argument("--items-total", type=int, required=True)
    inspection.add_argument("--items-passed", type=int, required=True)
    inspection.set_defaults(
        handler=lambda store, reg, args: complete_inspection(
            store,
            reg,
            args.inspection_id,
            completed_on=args.completed_on,
            items_total=args.items_total,
            items_passed=args.items_passed,
            actor=args.actor,
        )
    )
    drill = subparsers.add_parser("conduct-drill", help="conduct a safety drill")
    drill.add_argument("--drill-id", type=int, required=True)
    drill.add_argument("--conducted-on", required=True, help="ISO date")
    drill.add_argument("--participants", type=int, required=True)
    drill.set_defaults(
        handler=lambda store, reg, args: conduct_drill(
            store,
            reg,
            args.drill_id,
            conducted_on=args.conducted_on,
            participants=args.participants,
            actor=args.actor,
        )
    )
    ppe = subparsers.add_parser("issue-ppe", help="issue PPE to an active user")
    ppe.add_argument("--code", required=True)
    ppe.add_argument("--user-id", type=int, required=True)
    ppe.add_argument("--facility-id", type=int, default=None)
    ppe.add_argument("--item", required=True)
    ppe.add_argument("--quantity", type=int, default=1)
    ppe.add_argument("--unit-cost-cents", type=int, default=0)
    ppe.add_argument("--issued-on", required=True, help="ISO date")
    ppe.add_argument("--expires-on", default="")
    ppe.set_defaults(
        handler=lambda store, reg, args: issue_ppe(
            store,
            reg,
            {
                "code": args.code,
                "user_id": args.user_id,
                "facility_id": args.facility_id,
                "item": args.item,
                "quantity": args.quantity,
                "unit_cost_cents": args.unit_cost_cents,
                "issued_on": args.issued_on,
                "expires_on": args.expires_on,
            },
            actor=args.actor,
        )
    )
    training = subparsers.add_parser("complete-training", help="record a safety training result")
    training.add_argument("--training-id", type=int, required=True)
    training.add_argument("--completed-on", required=True, help="ISO date")
    training.add_argument("--expires-on", required=True, help="ISO date")
    training.add_argument("--score-bp", type=int, required=True)
    training.set_defaults(
        handler=lambda store, reg, args: complete_training(
            store,
            reg,
            args.training_id,
            completed_on=args.completed_on,
            expires_on=args.expires_on,
            score_bp=args.score_bp,
            actor=args.actor,
        )
    )


def _add_safety_report(subparsers: SubParsers) -> None:
    cmd = subparsers.add_parser("safety-report", help="safety compliance report")
    cmd.add_argument("--on", required=True, help="ISO date for overdue and expiry checks")
    cmd.set_defaults(
        handler=lambda store, reg, args: {
            "summary": safety_summary(store, on_date=args.on),
            "permit_status": permit_status_totals(store),
            "permits_expiring": permits_expiring(store, on_date=args.on),
            "overdue_actions": overdue_incident_actions(store, on_date=args.on),
            "risk_bands": risk_band_totals(store),
            "hazard_status": hazard_status_totals(store),
            "active_lockouts": active_lockouts(store),
            "inspection_scores": inspection_scores_by_facility(store),
            "drill_compliance": drill_compliance_by_facility(store),
            "ppe_cost": ppe_cost_by_item(store),
            "trainings_expiring": trainings_expiring(store, on_date=args.on),
        }
    )


def add_safety_commands(subparsers: SubParsers) -> None:
    """Register safety domain commands on the parser."""
    _add_permit_commands(subparsers)
    _add_risk_commands(subparsers)
    _add_lockout_commands(subparsers)
    _add_action_commands(subparsers)
    _add_completion_commands(subparsers)
    _add_safety_report(subparsers)
