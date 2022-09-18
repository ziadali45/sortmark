"""Append-only audit log written inside the caller's transaction.

Every mutation records actor, action, entity, record id and a JSON
detail payload, so a change and its audit row commit or roll back
together. The table is never updated or deleted by application code.
"""

from __future__ import annotations

import json
import sqlite3

from sortmark.store import Migration, Store

AUDIT_MIGRATION: Migration = (
    1,
    [
        "CREATE TABLE audit_log ("
        "id INTEGER PRIMARY KEY, "
        "actor TEXT NOT NULL, "
        "action TEXT NOT NULL, "
        "entity TEXT NOT NULL, "
        "record_id INTEGER, "
        "detail TEXT NOT NULL DEFAULT '{}', "
        "created_at TEXT NOT NULL DEFAULT (datetime('now')))",
        "CREATE INDEX audit_log_entity_idx ON audit_log (entity, record_id)",
    ],
)


def record_audit(
    conn: sqlite3.Connection,
    *,
    actor: str,
    action: str,
    entity: str,
    record_id: int | None,
    detail: dict[str, object] | None = None,
) -> None:
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, record_id, detail) VALUES (?, ?, ?, ?, ?)",
        (actor, action, entity, record_id, json.dumps(detail or {}, sort_keys=True)),
    )


def audit_trail(
    store: Store, *, entity: str | None = None, limit: int = 100
) -> list[dict[str, object]]:
    if entity is None:
        rows = store.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
    else:
        rows = store.query(
            "SELECT * FROM audit_log WHERE entity = ? ORDER BY id DESC LIMIT ?",
            (entity, limit),
        )
    for row in rows:
        row["detail"] = json.loads(str(row["detail"]))
    return rows


def audit_counts(store: Store) -> list[dict[str, object]]:
    return store.query(
        "SELECT entity, action, COUNT(*) AS events FROM audit_log "
        "GROUP BY entity, action ORDER BY entity, action"
    )
