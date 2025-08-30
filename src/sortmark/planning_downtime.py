"""Planning downtime windows: approval against line capacity."""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.planning import effective_capacity_kg, refresh_line_capacity
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def approve_downtime_window(
    store: Store, registry: SpecRegistry, window_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Approve a downtime window: minutes join the capacity
    row, exact kg impact stored, utilisation refreshed, all
    atomically; downtime past available minutes is refused."""
    window = get_record(store, registry, "downtime-window-plan", window_id)
    if str(window["status"]) != "proposed":
        raise ConflictError(f"downtime window {window['code']} is {window['status']}")
    planned_minutes = row_int(window, "planned_minutes")
    if planned_minutes <= 0:
        raise ValidationError("planned_minutes must be positive to approve")
    capacity = None
    impact_kg = 0
    if window["capacity_id"] is not None:
        capacity = get_record(store, registry, "line-capacity", row_int(window, "capacity_id"))
        if row_int(capacity, "line_id") != row_int(window, "line_id"):
            raise ConflictError(f"capacity {capacity['code']} is for another line")
        available = row_int(capacity, "available_minutes")
        new_downtime = row_int(capacity, "downtime_minutes") + planned_minutes
        if new_downtime > available:
            raise ConflictError(
                f"downtime {new_downtime} minutes exceeds available {available} minutes"
            )
        before = effective_capacity_kg(
            row_int(capacity, "capacity_kg"), available, row_int(capacity, "downtime_minutes")
        )
        after = effective_capacity_kg(row_int(capacity, "capacity_kg"), available, new_downtime)
        impact_kg = before - after
    with store.transaction():
        update_record(
            store,
            registry,
            "downtime-window-plan",
            window_id,
            {"capacity_impact_kg": impact_kg},
            actor=actor,
        )
        approved = transition_record(
            store, registry, "downtime-window-plan", window_id, "approved", actor=actor
        )
        if capacity is not None:
            update_record(
                store,
                registry,
                "line-capacity",
                row_int(capacity, "id"),
                {"downtime_minutes": row_int(capacity, "downtime_minutes") + planned_minutes},
                actor=actor,
            )
            refresh_line_capacity(store, registry, row_int(capacity, "id"), actor=actor)
    return approved
