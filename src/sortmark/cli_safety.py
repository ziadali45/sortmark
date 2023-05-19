"""Safety CLI commands: permits, risk, lockout, actions, reports.

Entity groups (``cli_common``) cover record CRUD for the nine
safety entities; the commands here run the gated domain operations
on top, so nothing in :mod:`sortmark.safety` or
:mod:`sortmark.safety_reports` is library-only. Every handler
returns JSON-serialisable data and records ``--actor`` in the audit
log through the domain functions.
"""

from __future__ import annotations

from sortmark.cli_common import SubParsers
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


def _add_permit_commands(subparsers: SubParsers) -> None:
    issue = subparsers.add_parser("issue-permit", help="issue an active safety permit")
    issue.add_argument("--code", required=True)
    issue.add_argument("--facility-id", type=int, required=True)
    issue.add_argument("--equipment-id", type=int, default=None)
    issue.add_argument("--holder-user-id", type=int, default=None)
    issue.add_argument("--party-id", type=int, default=None)
    issue.add_argument("--permit-type", default="general")
    issue.add_argument("--title", required=True)
    issue.add_argument("--valid-from", required=True, help="ISO date")
    issue.add_argument("--valid-to", required=True, help="ISO date")
    issue.set_defaults(
        handler=lambda store, reg, args: issue_permit(
            store,
            reg,
            {
                "code": args.code,
                "facility_id": args.facility_id,
                "equipment_id": args.equipment_id,
                "holder_user_id": args.holder_user_id,
                "party_id": args.party_id,
                "permit_type": args.permit_type,
                "title": args.title,
                "valid_from": args.valid_from,
                "valid_to": args.valid_to,
            },
            actor=args.actor,
        )
    )
    close = subparsers.add_parser("close-permit", help="close an active safety permit")
    close.add_argument("--permit-id", type=int, required=True)
    close.add_argument("--closed-on", required=True, help="ISO date")
    close.set_defaults(
        handler=lambda store, reg, args: close_permit(
            store, reg, args.permit_id, closed_on=args.closed_on, actor=args.actor
        )
    )
    expire = subparsers.add_parser("expire-permits", help="expire permits past their window")
    expire.add_argument("--on", required=True, help="ISO date")
    expire.set_defaults(
        handler=lambda store, reg, args: {
            "expired": expire_permits(store, reg, on_date=args.on, actor=args.actor)
        }
    )


def _add_risk_commands(subparsers: SubParsers) -> None:
    score = subparsers.add_parser("risk-score", help="score a five-by-five risk")
    score.add_argument("--likelihood", type=int, required=True)
    score.add_argument("--consequence", type=int, required=True)
    score.set_defaults(
        handler=lambda store, reg, args: {
            "risk_score": risk_score(args.likelihood, args.consequence),
            "band": risk_band(risk_score(args.likelihood, args.consequence)),
        }
    )
    assess = subparsers.add_parser("assess-risk", help="record a scored risk assessment")
    assess.add_argument("--code", required=True)
    assess.add_argument("--facility-id", type=int, required=True)
    assess.add_argument("--equipment-id", type=int, default=None)
    assess.add_argument("--assessor-user-id", type=int, required=True)
    assess.add_argument("--title", required=True)
    assess.add_argument("--likelihood", type=int, required=True)
    assess.add_argument("--consequence", type=int, required=True)
    assess.add_argument("--assessed-on", required=True, help="ISO date")
    assess.add_argument("--review-on", required=True, help="ISO date")
    assess.set_defaults(
        handler=lambda store, reg, args: assess_risk(
            store,
            reg,
            {
                "code": args.code,
                "facility_id": args.facility_id,
                "equipment_id": args.equipment_id,
                "assessor_user_id": args.assessor_user_id,
                "title": args.title,
                "likelihood": args.likelihood,
                "consequence": args.consequence,
                "assessed_on": args.assessed_on,
                "review_on": args.review_on,
            },
            actor=args.actor,
        )
    )
    approve = subparsers.add_parser("approve-risk", help="approve a risk assessment")
    approve.add_argument("--assessment-id", type=int, required=True)
    approve.add_argument("--on", required=True, help="ISO date")
    approve.set_defaults(
        handler=lambda store, reg, args: approve_risk_assessment(
            store, reg, args.assessment_id, on_date=args.on, actor=args.actor
        )
    )
    severity = subparsers.add_parser("severity-score", help="score incident severity")
    severity.add_argument("--severity", required=True)
    severity.add_argument("--injuries", type=int, default=0)
    severity.add_argument("--lost-days", type=int, default=0)
    severity.add_argument("--near-miss", action="store_true")
    severity.set_defaults(
        handler=lambda store, reg, args: {
            "severity_score": incident_severity_score(
                args.severity,
                injuries=args.injuries,
                lost_days=args.lost_days,
                near_miss=args.near_miss,
            ),
            "band": severity_band(
                incident_severity_score(
                    args.severity,
                    injuries=args.injuries,
                    lost_days=args.lost_days,
                    near_miss=args.near_miss,
                )
            ),
        }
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
