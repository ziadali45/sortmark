from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_lab import LAB_SPECS, register_lab
from sortmark.records import create_record
from sortmark.schema_lab import LAB_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    with suppress(ValueError):  # already wired into build_registry
        register_lab(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "plant.db")
    opened.migrate(all_migrations() + LAB_MIGRATIONS)
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Facility, material, buyer, shipment and bale for lab tests."""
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
    shipment = create_record(
        store,
        registry,
        "shipment",
        {
            "code": "SHIP1",
            "facility_id": int(str(facility["id"])),
            "party_id": int(str(buyer["id"])),
            "material_id": int(str(material["id"])),
            "bale_count": 2,
            "total_kg": 24000,
            "price_cents_per_tonne": 13200,
        },
    )
    bale = create_record(
        store,
        registry,
        "bale",
        {
            "code": "BALE1",
            "facility_id": int(str(facility["id"])),
            "material_id": int(str(material["id"])),
            "weight_kg": 12000,
            "produced_on": "2026-12-20",
        },
    )
    return {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "buyer_id": int(str(buyer["id"])),
        "shipment_id": int(str(shipment["id"])),
        "bale_id": int(str(bale["id"])),
    }


def test_migration_versions_are_27_28_29(store: Store) -> None:
    assert [version for version, _ in LAB_MIGRATIONS] == [27, 28, 29]
    assert store.migrate(LAB_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "spec_limits",
        "lab_samples",
        "lab_tests",
        "test_results",
        "quality_certificates",
        "calibration_checks",
        "buyer_claims",
        "claim_evidence",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_lab_adds_eight_entities(registry: SpecRegistry) -> None:
    names = registry.names()
    for name in (
        "spec-limit",
        "lab-sample",
        "lab-test",
        "test-result",
        "quality-certificate",
        "calibration-check",
        "buyer-claim",
        "claim-evidence",
    ):
        assert name in names
    assert [spec.name for spec in LAB_SPECS] == [
        "spec-limit",
        "lab-sample",
        "lab-test",
        "test-result",
        "quality-certificate",
        "calibration-check",
        "buyer-claim",
        "claim-evidence",
    ]
    with pytest.raises(ValueError):
        register_lab(registry)
