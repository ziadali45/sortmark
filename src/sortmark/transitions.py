"""State transitions and partial updates on spec-driven records."""

from __future__ import annotations

import sqlite3

from sortmark.audit import record_audit
from sortmark.errors import ConflictError, TransitionError
from sortmark.records import _check_references, _clean_values, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def update_record(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    record_id: int,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    spec = registry.get(entity)
    if spec.status_field is not None and spec.status_field in values:
        raise TransitionError(f"{entity} status changes via transition, not update")
    cleaned = _clean_values(spec, values, partial=True)
    if not cleaned:
        raise ConflictError(f"no fields to update on {entity} {record_id}")
    assignments = ", ".join(f"{name} = ?" for name in cleaned)
    try:
        with store.transaction() as conn:
            # Existence and reference checks run under the write
            # lock, so neither can change before the update lands.
            get_record(store, registry, entity, record_id)
            _check_references(store, registry, spec, cleaned)
            conn.execute(
                f"UPDATE {spec.table} SET {assignments} WHERE id = ?",
                (*cleaned.values(), record_id),
            )
            record_audit(
                conn,
                actor=actor,
                action="update",
                entity=entity,
                record_id=record_id,
                detail=cleaned,
            )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(f"{entity} update conflicts: {exc}") from exc
    return get_record(store, registry, entity, record_id)


def transition_record(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    record_id: int,
    target: str,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    spec = registry.get(entity)
    if spec.status_field is None:
        raise TransitionError(f"{entity} has no status field")
    with store.transaction() as conn:
        # The current status is read under the write lock: two
        # concurrent transitions cannot both pass the same check.
        current_row = get_record(store, registry, entity, record_id)
        current = str(current_row[spec.status_field])
        if target not in spec.allowed_transitions(current):
            allowed = ", ".join(spec.allowed_transitions(current)) or "none"
            raise TransitionError(
                f"{entity} cannot move {current} -> {target} (allowed: {allowed})"
            )
        conn.execute(
            f"UPDATE {spec.table} SET {spec.status_field} = ? WHERE id = ?",
            (target, record_id),
        )
        record_audit(
            conn,
            actor=actor,
            action="transition",
            entity=entity,
            record_id=record_id,
            detail={"from": current, "to": target},
        )
    return get_record(store, registry, entity, record_id)
