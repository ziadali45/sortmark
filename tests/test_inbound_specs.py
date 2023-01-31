"""Inbound quality entity specs: defaults, references, lifecycles."""

import pytest

from sortmark.app import build_registry
from sortmark.records import create_record
from sortmark.schema_inbound import INBOUND_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def inbound_registry(store: Store) -> SpecRegistry:
    registry = build_registry()
    store.migrate(INBOUND_MIGRATIONS)
    return registry


def seed_plant(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    supplier = create_record(
        store, registry, "party", {"code": "CITYCO", "name": "City Co", "kind": "supplier"}
    )
    buyer = create_record(
        store, registry, "party", {"code": "BUYCO", "name": "Buy Co", "kind": "buyer"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {
            "code": "MIXPAPER",
            "name": "Mixed paper",
            "category": "paper",
            "target_contamination_bp": 500,
            "reject_contamination_bp": 2500,
        },
    )
    return {
        "facility_id": int(str(facility["id"])),
        "supplier_id": int(str(supplier["id"])),
        "buyer_id": int(str(buyer["id"])),
        "material_id": int(str(material["id"])),
    }


def test_inbound_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in INBOUND_MIGRATIONS] == [18]
    assert store.migrate(INBOUND_MIGRATIONS) == []
    tables = store.table_names()
    assert "supplier_scorecards" in tables
    assert "contamination_audits" in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
