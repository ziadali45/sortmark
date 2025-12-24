from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.records import create_record, list_all_records
from sortmark.store import Store, atomic, filter_params

MIGRATIONS = [
    (1, ["CREATE TABLE thing (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"]),
    (2, ["ALTER TABLE thing ADD COLUMN kg INTEGER NOT NULL DEFAULT 0"]),
]


def test_migrate_applies_once(tmp_path: Path) -> None:
    store = Store(tmp_path / "plant.db")
    assert store.migrate(MIGRATIONS) == [1, 2]
    assert store.migrate(MIGRATIONS) == []
    assert store.applied_migrations() == [1, 2]
    store.close()


def test_transaction_rolls_back(tmp_path: Path) -> None:
    store = Store(tmp_path / "plant.db")
    store.migrate(MIGRATIONS)
    with pytest.raises(RuntimeError), store.transaction() as conn:
        conn.execute("INSERT INTO thing (name) VALUES ('x')")
        raise RuntimeError("boom")
    assert store.scalar("SELECT COUNT(*) FROM thing") == 0
    store.close()


def test_query_one_and_integrity(tmp_path: Path) -> None:
    store = Store(tmp_path / "plant.db")
    store.migrate(MIGRATIONS)
    with store.transaction() as conn:
        conn.execute("INSERT INTO thing (name, kg) VALUES ('pet', 42)")
    row = store.query_one("SELECT name, kg FROM thing")
    assert row == {"name": "pet", "kg": 42}
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
    assert "thing" in store.table_names()
    store.close()
    store.reopen()
    assert store.scalar("SELECT kg FROM thing") == 42
    assert store.scalar("PRAGMA journal_mode") == "wal"
    assert store.scalar("PRAGMA foreign_keys") == 1
    store.close()


def test_nested_transaction_rolls_back_as_one_unit(tmp_path: Path) -> None:
    store = Store(tmp_path / "plant.db")
    store.migrate(MIGRATIONS)
    with pytest.raises(RuntimeError), store.transaction() as outer:
        outer.execute("INSERT INTO thing (name) VALUES ('outer')")
        with store.transaction() as inner:
            inner.execute("INSERT INTO thing (name) VALUES ('inner')")
        raise RuntimeError("boom")
    assert store.scalar("SELECT COUNT(*) FROM thing") == 0
    with store.transaction() as outer:
        outer.execute("INSERT INTO thing (name) VALUES ('outer')")
        with pytest.raises(RuntimeError), store.transaction() as inner:
            inner.execute("INSERT INTO thing (name) VALUES ('inner')")
            raise RuntimeError("inner boom")
    rows = store.query("SELECT name FROM thing ORDER BY id")
    assert rows == [{"name": "outer"}]
    store.close()


def test_list_all_records_pages_past_one_page(tmp_path: Path) -> None:
    store = Store(tmp_path / "plant.db")
    store.migrate(all_migrations())
    registry = build_registry()
    for index in range(5):
        create_record(
            store,
            registry,
            "facility",
            {"code": f"F{index}", "name": f"Plant {index}", "city": "Leeds"},
        )
    rows = list_all_records(store, registry, "facility", page_size=2)
    assert [row["code"] for row in rows] == ["F0", "F1", "F2", "F3", "F4"]
    active = list_all_records(
        store, registry, "facility", filters={"status": "active"}, page_size=2
    )
    assert len(active) == 5
    closed = list_all_records(store, registry, "facility", filters={"status": "closed"})
    assert closed == []
    store.close()


def test_atomic_operation_commits_and_rolls_back(tmp_path: Path) -> None:
    store = Store(tmp_path / "plant.db")
    store.migrate(MIGRATIONS)

    @atomic
    def add_thing(store: Store, name: str, *, fail: bool = False) -> str:
        store.execute("INSERT INTO thing (name) VALUES (?)", (name,))
        if fail:
            raise RuntimeError("boom")
        return name

    assert add_thing(store, "pet") == "pet"
    with pytest.raises(RuntimeError):
        add_thing(store, "hdpe", fail=True)
    rows = store.query("SELECT name FROM thing ORDER BY id")
    assert rows == [{"name": "pet"}]
    store.close()


def test_atomic_nested_operation_rolls_back_as_one_unit(tmp_path: Path) -> None:
    store = Store(tmp_path / "plant.db")
    store.migrate(MIGRATIONS)

    @atomic
    def add_inner(store: Store) -> None:
        store.execute("INSERT INTO thing (name) VALUES ('inner')")

    @atomic
    def add_both_then_fail(store: Store) -> None:
        store.execute("INSERT INTO thing (name) VALUES ('outer')")
        add_inner(store)
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        add_both_then_fail(store)
    assert store.scalar("SELECT COUNT(*) FROM thing") == 0
    store.close()


def test_filter_params() -> None:
    assert filter_params(None) == ()
    assert filter_params(7) == (7,)
    assert filter_params("2026-12") == ("2026-12",)
    assert filter_params(0) == (0,)
