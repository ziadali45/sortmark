"""Application assembly: registry, migrations, store opening."""

from __future__ import annotations

from pathlib import Path

from sortmark.audit import AUDIT_MIGRATION
from sortmark.domain_core import register_core
from sortmark.domain_ops import register_ops
from sortmark.domain_quality import register_quality
from sortmark.domain_stock import register_stock
from sortmark.schema_core import CORE_MIGRATIONS
from sortmark.schema_ops import OPS_MIGRATIONS
from sortmark.schema_quality import QUALITY_MIGRATIONS
from sortmark.schema_stock import STOCK_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Migration, Store


def build_registry() -> SpecRegistry:
    registry = SpecRegistry()
    register_core(registry)
    register_ops(registry)
    register_quality(registry)
    register_stock(registry)
    return registry


def all_migrations() -> tuple[Migration, ...]:
    return (
        AUDIT_MIGRATION,
        *CORE_MIGRATIONS,
        *OPS_MIGRATIONS,
        *QUALITY_MIGRATIONS,
        *STOCK_MIGRATIONS,
    )


def open_store(path: str | Path) -> Store:
    store = Store(path)
    store.migrate(all_migrations())
    return store
