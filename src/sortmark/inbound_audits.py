"""Contamination audits and their findings.

An audit raises findings that move through their own lifecycle; an
audit cannot complete while a critical finding is still open.
Status only ever changes through the transition engine, and every
multi-step operation runs in one transaction, so a failure part-way
leaves no half-completed audit behind.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.inbound_quality import check_date_order
from sortmark.records import create_record, get_record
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


def raise_finding(
    store: Store, registry: SpecRegistry, values: dict[str, object], *, actor: str = "cli"
) -> dict[str, object]:
    """Raise a finding on an in-progress audit.

    A referenced load or sample must belong to the audited facility,
    so a finding cannot point at another site's material. The
    audit's finding count is refreshed in the same transaction.
    """
    audit = get_record(store, registry, "contamination-audit", int(str(values.get("audit_id", 0))))
    if audit["status"] != "in_progress":
        raise ConflictError(f"audit {audit['code']} is {audit['status']}, not in_progress")
    for key, entity in (("load_id", "load"), ("sample_id", "sample")):
        if values.get(key) is not None:
            record = get_record(store, registry, entity, int(str(values[key])))
            if record["facility_id"] != audit["facility_id"]:
                raise ValidationError(f"{key} belongs to a different facility than the audit")
    with store.transaction():
        finding = create_record(store, registry, "audit-finding", values, actor=actor)
        total = int(
            str(
                store.scalar(
                    "SELECT COUNT(*) FROM audit_findings WHERE audit_id = ?", (audit["id"],)
                )
            )
        )
        update_record(
            store,
            registry,
            "contamination-audit",
            int(str(audit["id"])),
            {"finding_count": total},
            actor=actor,
        )
        return finding


def acknowledge_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Acknowledge an open or escalated finding."""
    return transition_record(
        store, registry, "audit-finding", finding_id, "acknowledged", actor=actor
    )


def escalate_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Escalate an open or acknowledged finding."""
    return transition_record(store, registry, "audit-finding", finding_id, "escalated", actor=actor)


def correct_finding(
    store: Store,
    registry: SpecRegistry,
    finding_id: int,
    *,
    corrective_action: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Record the corrective action and mark the finding corrected."""
    if not corrective_action.strip():
        raise ValidationError("corrective_action must be a non-empty string")
    with store.transaction():
        transition_record(store, registry, "audit-finding", finding_id, "corrected", actor=actor)
        return update_record(
            store,
            registry,
            "audit-finding",
            finding_id,
            {"corrective_action": corrective_action},
            actor=actor,
        )


def verify_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a corrected finding; it can then be closed."""
    return transition_record(store, registry, "audit-finding", finding_id, "verified", actor=actor)


def close_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Close a verified finding, stamping the closure date."""
    require_date("on_date", on_date)
    with store.transaction():
        transition_record(store, registry, "audit-finding", finding_id, "closed", actor=actor)
        return update_record(
            store, registry, "audit-finding", finding_id, {"closed_on": on_date}, actor=actor
        )


def overdue_findings(store: Store, on_date: str) -> list[dict[str, object]]:
    """Unverified findings past their due date, oldest first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT f.*, a.code AS audit_code FROM audit_findings f "
        "JOIN contamination_audits a ON a.id = f.audit_id "
        "WHERE f.due_on < ? AND f.status NOT IN ('verified', 'closed') "
        "ORDER BY f.due_on, f.id",
        (on_date,),
    )
