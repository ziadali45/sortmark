"""Inbound quality entity specs: defaults, references, lifecycles."""

import pytest

from sortmark.app import build_registry
from sortmark.schema_inbound import INBOUND_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def inbound_registry(store: Store) -> SpecRegistry:
    registry = build_registry()
    store.migrate(INBOUND_MIGRATIONS)
    return registry


def test_inbound_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in INBOUND_MIGRATIONS] == [18]
    assert store.migrate(INBOUND_MIGRATIONS) == [18]
    assert store.migrate(INBOUND_MIGRATIONS) == []
    tables = store.table_names()
    assert "supplier_scorecards" in tables
    assert "contamination_audits" in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
