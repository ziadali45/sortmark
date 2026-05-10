"""SQLite store: connection handling, transactions, migrations.

Migrations are an ordered tuple of ``(version, statements)`` pairs
registered by domain modules. Each migration runs in its own
transaction and is recorded in ``schema_migrations``; re-running is a
no-op. Foreign keys are always on and rows come back as dicts.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import TYPE_CHECKING, Concatenate, ParamSpec, TypeVar, cast

from sortmark.validation import IntegrityError, ValidationError

if TYPE_CHECKING:
    from sortmark.specs import EntitySpec

Migration = tuple[int, Sequence[str]]

# One stored entity row, as every operation and report returns it.
# Spelling the mapping once keeps signatures readable and gives the
# row shape a name domain code can annotate against.
Record = dict[str, object]
Records = list[Record]

# Shared column fragments for CREATE TABLE statements, spelled once
# so every schema module declares the same keys the same way.
ID_COLUMN = "id INTEGER PRIMARY KEY, "
CODE_COLUMN = "code TEXT NOT NULL UNIQUE, "
FACILITY_ID_COLUMN = "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
MATERIAL_ID_COLUMN = "material_id INTEGER NOT NULL REFERENCES materials(id), "
PARTY_ID_COLUMN = "party_id INTEGER NOT NULL REFERENCES parties(id), "
OPTIONAL_PARTY_ID_COLUMN = "party_id INTEGER REFERENCES parties(id), "
OPTIONAL_MATERIAL_ID_COLUMN = "material_id INTEGER REFERENCES materials(id), "
# Plain columns several tables share verbatim: a title, a name, a
# period or a money total is spelled once, not per schema module.
TITLE_COLUMN = "title TEXT NOT NULL, "
NAME_COLUMN = "name TEXT NOT NULL, "
PERIOD_START_COLUMN = "period_start TEXT NOT NULL, "
PERIOD_END_COLUMN = "period_end TEXT NOT NULL, "
STARTS_ON_COLUMN = "starts_on TEXT NOT NULL, "
ENDS_ON_COLUMN = "ends_on TEXT NOT NULL, "
ISSUED_ON_COLUMN = "issued_on TEXT NOT NULL, "
DUE_ON_COLUMN = "due_on TEXT NOT NULL, "
AMOUNT_CENTS_COLUMN = "amount_cents INTEGER NOT NULL DEFAULT 0, "
TOTAL_CENTS_COLUMN = "total_cents INTEGER NOT NULL DEFAULT 0, "
UNIT_COST_CENTS_COLUMN = "unit_cost_cents INTEGER NOT NULL DEFAULT 0, "
LABEL_COLUMN = "label TEXT NOT NULL, "
OPERATOR_COLUMN = "operator TEXT NOT NULL, "
MOISTURE_BP_COLUMN = "moisture_bp INTEGER NOT NULL DEFAULT 0, "
CONTAMINATION_BP_COLUMN = "contamination_bp INTEGER NOT NULL DEFAULT 0, "
PRICE_PER_KG_COLUMN = "price_cents_per_kg INTEGER NOT NULL DEFAULT 0, "
PRICE_PER_TONNE_COLUMN = "price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
INPUT_KG_COLUMN = "input_kg INTEGER NOT NULL DEFAULT 0, "
NET_KG_COLUMN = "net_kg INTEGER NOT NULL DEFAULT 0, "
NET_G_COLUMN = "net_g INTEGER NOT NULL DEFAULT 0, "
GRAMS_COLUMN = "grams INTEGER NOT NULL DEFAULT 0, "
RECEIVED_ON_COLUMN = "received_on TEXT NOT NULL, "
PRODUCED_ON_COLUMN = "produced_on TEXT NOT NULL, "
RUN_ON_COLUMN = "run_on TEXT NOT NULL, "
# Closing status fragments: the last column of a table, spelled
# once so a default status reads the same in every schema.
DRAFT_STATUS = "status TEXT NOT NULL DEFAULT 'draft')"
ACTIVE_STATUS = "status TEXT NOT NULL DEFAULT 'active')"
RECORDED_STATUS = "status TEXT NOT NULL DEFAULT 'recorded')"
SCHEDULED_STATUS = "status TEXT NOT NULL DEFAULT 'scheduled')"
PLANNED_STATUS = "status TEXT NOT NULL DEFAULT 'planned')"
OPEN_STATUS = "status TEXT NOT NULL DEFAULT 'open')"
PENDING_STATUS = "status TEXT NOT NULL DEFAULT 'pending')"
RECEIVED_STATUS = "status TEXT NOT NULL DEFAULT 'received')"
PROPOSED_STATUS = "status TEXT NOT NULL DEFAULT 'proposed')"
ISSUED_STATUS = "status TEXT NOT NULL DEFAULT 'issued')"


def filter_params(value: object | None) -> tuple[object, ...]:
    """Bound parameters for an optional single-value report filter.

    Report queries append ``AND facility_id = ?`` only when the
    filter is set; the parameter tuple is ``(value,)`` then and
    empty otherwise, spelled once here instead of inline in
    every report.
    """
    return (value,) if value is not None else ()


class Store:
    """A thin, explicit wrapper over one SQLite database file."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._conn = self._connect()
        self._closed = False
        self._txn_depth = 0

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def close(self) -> None:
        if not self._closed:
            self._conn.close()
            self._closed = True

    def reopen(self) -> None:
        if self._closed:
            self._conn = self._connect()
            self._closed = False
            self._txn_depth = 0

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run statements atomically; roll back on any exception.

        Reentrant: a nested transaction runs under a savepoint, so a
        multi-step operation can wrap record-engine calls (each of
        which opens its own transaction) and still commit or roll
        back as one unit. Only the outermost exit commits. The outer
        transaction begins IMMEDIATE so check-then-write sequences
        inside it cannot race another CLI process between the check
        and the write.
        """
        if self._txn_depth == 0:
            self._txn_depth = 1
            if not self._conn.in_transaction:
                # Explicit BEGIN IMMEDIATE so a nested savepoint
                # RELEASE can never commit the outer unit early and
                # the write lock is held from the first check.
                self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.rollback()
                raise
            else:
                self._conn.commit()
            finally:
                self._txn_depth = 0
            return
        savepoint = f"sortmark_sp_{self._txn_depth}"
        self._conn.execute(f"SAVEPOINT {savepoint}")
        self._txn_depth += 1
        try:
            yield self._conn
        except BaseException:
            self._conn.execute(f"ROLLBACK TO {savepoint}")
            self._conn.execute(f"RELEASE {savepoint}")
            raise
        else:
            self._conn.execute(f"RELEASE {savepoint}")
        finally:
            self._txn_depth -= 1

    def execute(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        return self._conn.execute(sql, params)

    def query(self, sql: str, params: Sequence[object] = ()) -> Records:
        rows = self._conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def query_one(self, sql: str, params: Sequence[object] = ()) -> Record | None:
        row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def scalar(self, sql: str, params: Sequence[object] = ()) -> object:
        row = self._conn.execute(sql, params).fetchone()
        if row is None:
            raise IntegrityError(f"scalar query returned no rows: {sql}")
        return row[0]

    def applied_migrations(self) -> list[int]:
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL "
            "DEFAULT (datetime('now')))"
        )
        rows = self.query("SELECT version FROM schema_migrations ORDER BY version")
        return [int(str(row["version"])) for row in rows]

    def migrate(self, migrations: Sequence[Migration]) -> list[int]:
        """Apply pending migrations in version order; return applied."""
        applied = set(self.applied_migrations())
        newly: list[int] = []
        for version, statements in sorted(migrations):
            if version in applied:
                continue
            with self.transaction() as conn:
                for statement in statements:
                    conn.execute(statement)
                conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
            newly.append(version)
        return newly

    def table_names(self) -> list[str]:
        rows = self.query(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        return [str(row["name"]) for row in rows]

    def integrity_check(self) -> str:
        return str(self.scalar("PRAGMA integrity_check"))

    def foreign_key_violations(self) -> Records:
        return self.query("PRAGMA foreign_key_check")


class Registry:
    """All entity specs, keyed by singular name, in insert order.

    The registry travels with the store through every operation
    signature, so it lives beside it; entity specs themselves are
    declared in :mod:`sortmark.specs`.
    """

    def __init__(self) -> None:
        self._specs: dict[str, EntitySpec] = {}

    def register(self, spec: EntitySpec) -> EntitySpec:
        if spec.name in self._specs:
            raise ValidationError(f"duplicate entity spec {spec.name}")
        self._specs[spec.name] = spec
        return spec

    def register_all(self, specs: Iterable[EntitySpec]) -> None:
        """Register one domain module's whole spec tuple."""
        for spec in specs:
            self.register(spec)

    def get(self, name: str) -> EntitySpec:
        try:
            return self._specs[name]
        except KeyError:
            raise ValidationError(f"unknown entity {name}") from None

    def names(self) -> tuple[str, ...]:
        return tuple(self._specs)

    def all(self) -> tuple[EntitySpec, ...]:
        return tuple(self._specs.values())


P = ParamSpec("P")
R = TypeVar("R")


def atomic(
    operation: Callable[Concatenate[Store, P], R],
) -> Callable[Concatenate[Store, P], R]:
    """Run an operation inside one store transaction.

    Domain operations declare their transaction boundary once with
    this decorator instead of wrapping their body in a ``with``
    block: checks and writes commit or roll back as one unit, and
    nested atomic operations run under savepoints through the
    reentrant transaction. The store is the first argument, as in
    every operation signature.
    """

    @wraps(operation)
    def wrapper(store: Store, *args: P.args, **kwargs: P.kwargs) -> R:
        with store.transaction():
            return operation(store, *args, **kwargs)

    return cast("Callable[Concatenate[Store, P], R]", wrapper)
