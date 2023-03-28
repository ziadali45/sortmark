"""Contamination audits and their findings.

An audit raises findings that move through their own lifecycle; an
audit cannot complete while a critical finding is still open.
Status only ever changes through the transition engine, and every
multi-step operation runs in one transaction, so a failure part-way
leaves no half-completed audit behind.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.inbound_quality import check_date_order
from sortmark.records import get_record
from sortmark.records import row_int as _int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def start_audit(
    store: Store, registry: SpecRegistry, audit_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Start a scheduled audit, stamping the start date atomically."""
    require_date("on_date", on_date)
    with store.transaction():
        transition_record(
            store, registry, "contamination-audit", audit_id, "in_progress", actor=actor
        )
        return update_record(
            store, registry, "contamination-audit", audit_id, {"started_on": on_date}, actor=actor
        )


def complete_audit(
    store: Store, registry: SpecRegistry, audit_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Complete an audit once no critical finding is still open.

    Finding and distinct-sample counts are stamped from the findings
    themselves in the same transaction as the status change, so the
    completed audit always agrees with its findings.
    """
    audit = get_record(store, registry, "contamination-audit", audit_id)
    started_on = str(audit["started_on"])
    if started_on:
        check_date_order("started_on", started_on, "on_date", on_date)
    else:
        require_date("on_date", on_date)
    with store.transaction():
        open_critical = int(
            str(
                store.scalar(
                    "SELECT COUNT(*) FROM audit_findings WHERE audit_id = ? "
                    "AND severity = 'critical' AND status NOT IN ('verified', 'closed')",
                    (audit_id,),
                )
            )
        )
        if open_critical:
            raise ConflictError(
                f"audit {audit['code']} has {open_critical} open critical finding(s)"
            )
        counts = store.query_one(
            "SELECT COUNT(*) AS findings, COUNT(DISTINCT sample_id) AS samples "
            "FROM audit_findings WHERE audit_id = ?",
            (audit_id,),
        )
        transition_record(
            store, registry, "contamination-audit", audit_id, "completed", actor=actor
        )
        return update_record(
            store,
            registry,
            "contamination-audit",
            audit_id,
            {
                "completed_on": on_date,
                "finding_count": _int(counts or {}, "findings"),
                "sample_count": _int(counts or {}, "samples"),
            },
            actor=actor,
        )


def cancel_audit(
    store: Store, registry: SpecRegistry, audit_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Cancel a scheduled or in-progress audit."""
    return transition_record(
        store, registry, "contamination-audit", audit_id, "cancelled", actor=actor
    )
