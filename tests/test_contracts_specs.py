from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_contracts import CONTRACT_SPECS, register_contracts
from sortmark.records import create_record
from sortmark.schema_contracts import CONTRACT_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    register_contracts(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "contracts.db")
    opened.migrate((*all_migrations(), *CONTRACT_MIGRATIONS))
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Facility, material, buyer and supplier parties."""
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    buyer = create_record(
        store,
        registry,
        "party",
        {"code": "BUYER1", "name": "Repro Ltd", "kind": "buyer"},
    )
    rival = create_record(
        store,
        registry,
        "party",
        {"code": "BUYER2", "name": "CycleWorks", "kind": "buyer"},
    )
    return {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "buyer_id": int(str(buyer["id"])),
        "rival_id": int(str(rival["id"])),
    }


def seed_contract(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "CON1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "contract",
        {
            "code": code,
            "party_id": ids["buyer_id"],
            "material_id": ids["material_id"],
            "price_cents_per_tonne": 13200,
            "min_kg_per_month": 40000,
            "starts_on": "2027-01-01",
            "ends_on": "2027-12-31",
        },
    )


def seed_tender(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "TEN1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "tender",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "title": "PET offtake 2027",
            "estimated_kg": 480000,
            "opens_on": "2026-11-01",
            "closes_on": "2026-11-30",
        },
    )


def test_contract_specs_register_without_duplicates(registry: SpecRegistry) -> None:
    names = [spec.name for spec in CONTRACT_SPECS]
    assert names == [
        "tender",
        "tender-bid",
        "contract-line",
        "contract-amendment",
        "contract-milestone",
        "price-review",
        "service-credit",
    ]
    # The stock-domain contract is referenced, never re-registered.
    assert registry.names().count("contract") == 1
    with pytest.raises(ValueError, match="duplicate entity spec tender"):
        register_contracts(registry)


def test_contract_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in CONTRACT_MIGRATIONS] == [30, 31, 32]
    applied = store.applied_migrations()
    assert applied[-3:] == [30, 31, 32]
    assert store.migrate(CONTRACT_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "tenders",
        "tender_bids",
        "contract_lines",
        "contract_amendments",
        "contract_milestones",
        "price_reviews",
        "service_credits",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
