"""JSON export/import and SQLite backup/restore.

Export dumps every spec table in registry order. Import replaces
table contents inside one transaction after validating the payload
shape with JSON Schema; the audit log is preserved (never imported).
Backup uses the SQLite online backup API via ``VACUUM INTO``.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import jsonschema

from sortmark.errors import IntegrityError, ValidationError
from sortmark.specs import SpecRegistry
from sortmark.store import Store

EXPORT_SCHEMA: dict[str, object] = {
    "type": "object",
    "required": ["format", "tables"],
    "properties": {
        "format": {"const": "sortmark-export-1"},
        "tables": {
            "type": "object",
            "additionalProperties": {
                "type": "array",
                "items": {"type": "object"},
            },
        },
    },
    "additionalProperties": False,
}


def export_data(store: Store, registry: SpecRegistry) -> dict[str, object]:
    tables: dict[str, object] = {}
    for spec in registry.all():
        tables[spec.table] = store.query(f"SELECT * FROM {spec.table} ORDER BY id")
    return {"format": "sortmark-export-1", "tables": tables}


def import_data(store: Store, registry: SpecRegistry, payload: dict[str, object]) -> dict[str, int]:
    try:
        jsonschema.validate(payload, EXPORT_SCHEMA)
    except jsonschema.ValidationError as exc:
        raise ValidationError(f"invalid export payload: {exc.message}") from exc
    tables = payload["tables"]
    if not isinstance(tables, dict):
        raise ValidationError("tables must be an object")
    known = {spec.table: spec for spec in registry.all()}
    unknown = set(tables) - set(known)
    if unknown:
        raise ValidationError(f"unknown table(s): {', '.join(sorted(unknown))}")
    counts: dict[str, int] = {}
    with store.transaction() as conn:
        conn.execute("PRAGMA defer_foreign_keys = ON")
        for table, rows in tables.items():
            if not isinstance(rows, list):
                raise ValidationError(f"{table} must be a list")
            conn.execute(f"DELETE FROM {table}")
            spec = known[table]
            allowed = {"id", "created_at", *spec.field_names()}
            for row in rows:
                if not isinstance(row, dict) or not row:
                    raise ValidationError(f"{table} rows must be non-empty objects")
                unknown_columns = set(row) - allowed
                if unknown_columns:
                    raise ValidationError(
                        f"{table} has unknown column(s): {', '.join(sorted(unknown_columns))}"
                    )
                missing = [
                    field_spec.name
                    for field_spec in spec.fields
                    if field_spec.required
                    and field_spec.default is None
                    and field_spec.name not in row
                ]
                if missing:
                    raise ValidationError(
                        f"{table} row is missing required column(s): {', '.join(missing)}"
                    )
                cleaned: dict[str, object] = {}
                for name, value in row.items():
                    if name == "id":
                        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                            raise ValidationError(f"{table}.id must be a positive integer")
                        cleaned[name] = value
                    elif name == "created_at":
                        if not isinstance(value, str):
                            raise ValidationError(f"{table}.created_at must be text")
                        try:
                            datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
                        except ValueError:
                            raise ValidationError(
                                f"{table}.created_at must be 'YYYY-MM-DD HH:MM:SS'"
                            ) from None
                        cleaned[name] = value
                    elif value is None:
                        field_spec = spec.field(name)
                        if field_spec.required or field_spec.default is not None:
                            raise ValidationError(f"{table}.{name} must not be null")
                        cleaned[name] = None
                    else:
                        cleaned[name] = spec.field(name).validator(name, value)
                columns = ", ".join(cleaned)
                marks = ", ".join("?" for _ in cleaned)
                try:
                    conn.execute(
                        f"INSERT INTO {table} ({columns}) VALUES ({marks})",
                        tuple(cleaned.values()),
                    )
                except sqlite3.IntegrityError as exc:
                    raise IntegrityError(f"import into {table} failed: {exc}") from exc
            counts[table] = len(rows)
        # Check inside the transaction: raising here rolls the whole
        # import back instead of leaving violating rows committed.
        violations = store.foreign_key_violations()
        if violations:
            raise IntegrityError(f"import left {len(violations)} foreign key violations")
    return counts


def write_export(store: Store, registry: SpecRegistry, path: str | Path) -> int:
    payload = export_data(store, registry)
    text = json.dumps(payload, indent=2, sort_keys=True)
    Path(path).write_text(text, encoding="utf-8")
    return len(text)


def read_import(store: Store, registry: SpecRegistry, path: str | Path) -> dict[str, int]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"cannot read import file {path}: {exc.strerror or exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"import file {path} is not valid JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ValidationError("export file must contain a JSON object")
    return import_data(store, registry, payload)


def backup_database(store: Store, path: str | Path) -> int:
    target = Path(path)
    if target.exists():
        raise ValidationError(f"backup target already exists: {target}")
    store.execute("VACUUM INTO ?", (str(target),))
    return target.stat().st_size
