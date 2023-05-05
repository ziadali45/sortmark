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
    approve_risk_assessment,
    assess_risk,
    close_permit,
    expire_permits,
    incident_severity_score,
    issue_permit,
    risk_band,
    risk_score,
    severity_band,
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
