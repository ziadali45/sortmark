"""Safety incident actions: overdue sweep and resolution."""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def overdue_actions_sweep(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> list[dict[str, object]]:
    """Move open/in-progress actions past their due date to overdue."""
    require_date("on_date", on_date)
    rows = store.query(
        "SELECT id FROM incident_actions WHERE status IN ('open', 'in_progress') "
        "AND due_on < ? ORDER BY due_on, id",
        (on_date,),
    )
    swept: list[dict[str, object]] = []
    with store.transaction():
        for row in rows:
            swept.append(
                transition_record(
                    store,
                    registry,
                    "incident-action",
                    row_int(row, "id"),
                    "overdue",
                    actor=actor,
                )
            )
    return swept


def open_action_count(store: Store, incident_id: int) -> int:
    """Actions on one incident that are neither done nor cancelled."""
    return int(
        str(
            store.scalar(
                "SELECT COUNT(*) FROM incident_actions WHERE incident_id = ? "
                "AND status IN ('open', 'in_progress', 'overdue')",
                (incident_id,),
            )
        )
    )


def resolve_incident(
    store: Store,
    registry: SpecRegistry,
    incident_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Resolve an incident only once every action is closed out."""
    incident = get_record(store, registry, "incident", incident_id)
    outstanding = open_action_count(store, incident_id)
    if outstanding:
        raise ConflictError(f"incident {incident['code']} still has {outstanding} open action(s)")
    return transition_record(store, registry, "incident", incident_id, "resolved", actor=actor)
