"""Procurement entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_procurement import PROCUREMENT_SPECS, register_procurement
from sortmark.records import create_record, row_int
from sortmark.schema_procurement import PROCUREMENT_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def procurement_registry() -> SpecRegistry:
    """App registry plus procurement, exactly once either way."""
    registry = build_registry()
    if "purchase-requisition" not in registry.names():
        register_procurement(registry)
    return registry


def procurement_store(path: Path) -> Store:
    """Store migrated with app migrations plus 45-47, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in PROCUREMENT_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return procurement_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = procurement_store(tmp_path / "procurement.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility and one supplier party."""
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    supplier = create_record(
        store, registry, "party", {"code": "BELTWORKS", "name": "Beltworks Ltd", "kind": "supplier"}
    )
    return {"facility_id": row_int(facility, "id"), "party_id": row_int(supplier, "id")}


def seed_requisition(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "REQ-101"
) -> dict[str, object]:
    """Urgent belt requisition estimated at 125000 cents."""
    return create_record(
        store,
        registry,
        "purchase-requisition",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "requester": "M. Fitter",
            "title": "Conveyor belt section",
            "priority": "urgent",
            "needed_on": "2027-01-20",
            "estimated_cents": 125000,
        },
    )


def test_migration_versions_are_45_to_47() -> None:
    assert [version for version, _ in PROCUREMENT_MIGRATIONS] == [45, 46, 47]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in PROCUREMENT_SPECS] == [
        "purchase-requisition",
        "requisition-line",
        "purchase-order",
        "purchase-order-line",
        "goods-receipt",
        "receipt-line",
        "supplier-invoice",
        "invoice-match",
    ]
    assert [spec.table for spec in PROCUREMENT_SPECS] == [
        "purchase_requisitions",
        "requisition_lines",
        "purchase_orders",
        "purchase_order_lines",
        "goods_receipts",
        "receipt_lines",
        "supplier_invoices",
        "invoice_matches",
    ]


def test_registry_registers_procurement_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in PROCUREMENT_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in PROCUREMENT_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
