"""Procurement entity specs, schema migrations and record wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_procurement import PROCUREMENT_SPECS, register_procurement
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_procurement import PROCUREMENT_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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


def test_requisition_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    requisition = create_record(
        store,
        registry,
        "purchase-requisition",
        {
            "code": "req-102",
            "facility_id": ids["facility_id"],
            "requester": "J. Picker",
            "title": "Hi-vis vests",
            "needed_on": "2027-02-01",
        },
    )
    assert requisition["code"] == "REQ-102"
    assert requisition["priority"] == "normal"
    assert requisition["party_id"] is None
    assert requisition["estimated_cents"] == 0
    assert requisition["justification"] == ""
    assert requisition["status"] == "draft"
    found = get_by_code(store, registry, "purchase-requisition", "REQ-102")
    assert found["id"] == requisition["id"]


def test_requisition_rejects_bad_priority_and_estimate(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    base = {
        "code": "REQ-BAD",
        "facility_id": ids["facility_id"],
        "requester": "J. Picker",
        "title": "Gloves",
        "needed_on": "2027-02-01",
    }
    with pytest.raises(ValidationError):
        create_record(store, registry, "purchase-requisition", {**base, "priority": "whenever"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "purchase-requisition", {**base, "estimated_cents": -1})
    with pytest.raises(ValidationError):
        create_record(store, registry, "purchase-requisition", {**base, "facility_id": 9999})
    assert list_records(store, registry, "purchase-requisition") == []


def test_requisition_lifecycle_and_status_guard(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    requisition = seed_requisition(store, registry, ids)
    requisition_id = row_int(requisition, "id")
    with pytest.raises(TransitionError):
        update_record(
            store, registry, "purchase-requisition", requisition_id, {"status": "approved"}
        )
    submitted = transition_record(
        store, registry, "purchase-requisition", requisition_id, "submitted"
    )
    assert submitted["status"] == "submitted"
    rejected = transition_record(
        store, registry, "purchase-requisition", requisition_id, "rejected"
    )
    assert rejected["status"] == "rejected"
    draft = transition_record(store, registry, "purchase-requisition", requisition_id, "draft")
    assert draft["status"] == "draft"
    transition_record(store, registry, "purchase-requisition", requisition_id, "submitted")
    approved = transition_record(
        store, registry, "purchase-requisition", requisition_id, "approved"
    )
    assert approved["status"] == "approved"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "purchase-requisition", requisition_id, "submitted")


def seed_order(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "PO-501"
) -> dict[str, object]:
    """Draft order promised 2027-01-25, no totals priced yet."""
    return create_record(
        store,
        registry,
        "purchase-order",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "ordered_on": "2027-01-12",
            "promised_on": "2027-01-25",
            "tax_bp": 2000,
        },
    )


def test_order_and_line_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    order = seed_order(store, registry, ids)
    assert order["status"] == "draft"
    assert order["requisition_id"] is None
    assert order["subtotal_cents"] == 0
    assert order["total_cents"] == 0
    line = create_record(
        store,
        registry,
        "purchase-order-line",
        {
            "code": "PO-501-1",
            "order_id": row_int(order, "id"),
            "description": "Belt section 10m",
            "quantity_ordered": 4,
            "unit_cost_cents": 31250,
        },
    )
    assert line["quantity_received"] == 0
    assert line["material_id"] is None
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "purchase-order-line",
            {
                "code": "PO-501-2",
                "order_id": row_int(order, "id"),
                "description": "Nothing",
                "quantity_ordered": 0,
            },
        )
    with pytest.raises(ConflictError):
        seed_order(store, registry, ids)
