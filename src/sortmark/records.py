"""Spec-driven record engine: create, read, list, update, transition.

All writes run in one transaction together with their audit row.
Identifiers (table/column names) come only from specs defined in
code, never from caller input; values are always bound parameters.
"""

from __future__ import annotations

import sqlite3

from sortmark.audit import record_audit
from sortmark.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from sortmark.observability import RECORDS_CREATED
from sortmark.specs import EntitySpec, SpecRegistry
from sortmark.store import Store


def row_int(row: dict[str, object], field: str) -> int:
    """Integer column from a record row, in one place.

    Rows come back as ``dict[str, object]``; every domain module
    used to spell the cast ``int(str(row[field]))`` inline. The
    helper keeps that conversion (and its failure mode on a
    non-integer column) identical everywhere it is used.
    """
    return int(str(row[field]))


def drop_none(values: dict[str, object]) -> dict[str, object]:
    """Copy of ``values`` without ``None`` entries.

    Domain operations accept optional overrides where ``None``
    means "keep the stored value"; the update payload is the
    mapping with those entries removed, spelled once here
    instead of as an inline comprehension in every operation.
    """
    return {key: value for key, value in values.items() if value is not None}


def _clean_values(
    spec: EntitySpec, values: dict[str, object], *, partial: bool
) -> dict[str, object]:
    cleaned: dict[str, object] = {}
    unknown = set(values) - set(spec.field_names())
    if unknown:
        raise ValidationError(f"{spec.name} has no field(s): {', '.join(sorted(unknown))}")
    for field_spec in spec.fields:
        if field_spec.name in values:
            cleaned[field_spec.name] = field_spec.validator(
                field_spec.name, values[field_spec.name]
            )
        elif not partial:
            if field_spec.default is not None:
                cleaned[field_spec.name] = field_spec.default
            elif field_spec.required:
                raise ValidationError(f"{field_spec.name} is required")
    return cleaned


def _check_references(
    store: Store, registry: SpecRegistry, spec: EntitySpec, values: dict[str, object]
) -> None:
    # One query per referenced table, not one per reference field:
    # collect the ids wanted from each table, fetch those present,
    # then report the first missing reference in field order.
    wanted: dict[str, list[object]] = {}
    for field_spec in spec.fields:
        if field_spec.reference is None or field_spec.name not in values:
            continue
        target = registry.get(field_spec.reference)
        wanted.setdefault(target.table, []).append(values[field_spec.name])
    present: dict[str, set[object]] = {}
    for table, ids in wanted.items():
        marks = ", ".join("?" for _ in ids)
        rows = store.query(f"SELECT id FROM {table} WHERE id IN ({marks})", tuple(ids))
        present[table] = {row["id"] for row in rows}
    for field_spec in spec.fields:
        if field_spec.reference is None or field_spec.name not in values:
            continue
        target = registry.get(field_spec.reference)
        if values[field_spec.name] not in present[target.table]:
            raise ValidationError(
                f"{field_spec.name} references missing {field_spec.reference} "
                f"{values[field_spec.name]}"
            )


def create_record(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    spec = registry.get(entity)
    cleaned = _clean_values(spec, values, partial=False)
    if spec.status_field is not None and spec.status_field in values:
        initial = spec.field(spec.status_field).default
        if cleaned[spec.status_field] != initial:
            raise TransitionError(
                f"{entity} starts as {initial}; status moves via transition, not create"
            )
    columns = ", ".join(cleaned)
    marks = ", ".join("?" for _ in cleaned)
    try:
        with store.transaction() as conn:
            # Reference checks run under the write lock, so a target
            # cannot vanish between the check and the insert.
            _check_references(store, registry, spec, cleaned)
            cursor = conn.execute(
                f"INSERT INTO {spec.table} ({columns}) VALUES ({marks})",
                tuple(cleaned.values()),
            )
            record_id = int(cursor.lastrowid or 0)
            record_audit(
                conn,
                actor=actor,
                action="create",
                entity=entity,
                record_id=record_id,
                detail=cleaned,
            )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(f"{entity} conflicts with existing record: {exc}") from exc
    RECORDS_CREATED.labels(entity=entity).inc()
    return get_record(store, registry, entity, record_id)


def get_record(
    store: Store, registry: SpecRegistry, entity: str, record_id: int
) -> dict[str, object]:
    spec = registry.get(entity)
    row = store.query_one(f"SELECT * FROM {spec.table} WHERE id = ?", (record_id,))
    if row is None:
        raise NotFoundError(f"{entity} {record_id} not found")
    return row


def record_in_status(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    record_id: int,
    allowed: tuple[str, ...],
    noun: str,
) -> dict[str, object]:
    """Fetch a record, refusing when its status forbids the operation."""
    record = get_record(store, registry, entity, record_id)
    if str(record["status"]) not in allowed:
        raise ConflictError(f"{noun} {record['code']} is {record['status']}")
    return record


def require_at_facility(row: dict[str, object], facility_id: int, noun: str) -> None:
    """Refuse a record that belongs to another facility."""
    if row_int(row, "facility_id") != facility_id:
        raise ConflictError(f"{noun} {row['code']} is at another facility")


def facility_clause(facility_id: int | None, column: str) -> tuple[str, tuple[object, ...]]:
    """Optional facility filter clause with its bound parameter.

    ``column`` is always a literal from report code, never input.
    """
    if facility_id is None:
        return "", ()
    return f"AND {column} = ?", (facility_id,)


def summary_int(row: dict[str, object] | None, field: str) -> int:
    """One aggregate column as an int; missing row or NULL reads zero."""
    if row is None or row[field] is None:
        return 0
    return row_int(row, field)


def get_by_code(store: Store, registry: SpecRegistry, entity: str, code: str) -> dict[str, object]:
    spec = registry.get(entity)
    if spec.code_field is None:
        raise ValidationError(f"{entity} has no code field")
    row = store.query_one(
        f"SELECT * FROM {spec.table} WHERE {spec.code_field} = ?", (code.upper(),)
    )
    if row is None:
        raise NotFoundError(f"{entity} {code} not found")
    return row


def list_records(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    *,
    filters: dict[str, object] | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, object]]:
    spec = registry.get(entity)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ValidationError("limit must be a non-negative integer")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValidationError("offset must be a non-negative integer")
    clauses: list[str] = []
    params: list[object] = []
    for name, value in (filters or {}).items():
        spec.field(name)  # raises ValidationError for unknown filter fields
        clauses.append(f"{name} = ?")
        params.append(value)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return store.query(
        f"SELECT * FROM {spec.table}{where} ORDER BY {spec.order_by} LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )


def list_all_records(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    *,
    filters: dict[str, object] | None = None,
    page_size: int = 1000,
) -> list[dict[str, object]]:
    """Every matching record, paged so no table size truncates silently.

    Domain code that filters or aggregates in Python must use this
    instead of ``list_records(..., limit=1000)``, which would drop
    rows past the cap without any signal.
    """
    rows: list[dict[str, object]] = []
    offset = 0
    while True:
        page = list_records(
            store, registry, entity, filters=filters, limit=page_size, offset=offset
        )
        rows.extend(page)
        if len(page) < page_size:
            return rows
        offset += page_size


def rows_by_status(
    store: Store, registry: SpecRegistry, entity: str, statuses: tuple[str, ...]
) -> list[dict[str, object]]:
    """Every record of an entity in any of ``statuses``, status by status.

    The status filter is pushed into SQL per status, so a report
    over open states never reads closed rows into Python. Order
    is grouped by the given status order, then the spec order.
    """
    rows: list[dict[str, object]] = []
    for status in statuses:
        rows.extend(list_all_records(store, registry, entity, filters={"status": status}))
    return rows


def count_records(store: Store, registry: SpecRegistry, entity: str) -> int:
    spec = registry.get(entity)
    return int(str(store.scalar(f"SELECT COUNT(*) FROM {spec.table}")))
