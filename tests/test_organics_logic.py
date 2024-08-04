"""Organics exact rules and transactional operations."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.errors import ValidationError
from sortmark.organics import (
    blend_cn_x100,
    blend_moisture_bp,
    cn_ratio_x100,
    cn_verdict,
    dry_matter_kg,
    feedstock_verdict,
    moisture_verdict,
    water_kg,
    woodchip_needed_kg,
)
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "organics-logic.db")
    opened.migrate(all_migrations())
    yield opened
    opened.close()


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_party(store: Store, registry: SpecRegistry) -> int:
    party = create_record(
        store, registry, "party", {"code": "FARM1", "name": "Hill Farm", "kind": "buyer"}
    )
    return row_int(party, "id")


def seed_batch(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    code: str,
    *,
    wet_kg: int = 12000,
    moisture_bp: int = 7200,
    carbon_bp: int = 4200,
    nitrogen_bp: int = 210,
    contamination_bp: int = 120,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "feedstock-batch",
        {
            "code": code,
            "facility_id": facility_id,
            "label": f"Batch {code}",
            "kind": "food_waste",
            "received_on": "2026-03-02",
            "wet_kg": wet_kg,
            "moisture_bp": moisture_bp,
            "carbon_bp": carbon_bp,
            "nitrogen_bp": nitrogen_bp,
            "contamination_bp": contamination_bp,
        },
    )


def test_dry_matter_and_water_exact() -> None:
    assert dry_matter_kg(12000, 7200) == 3360
    assert water_kg(12000, 7200) == 8640
    assert dry_matter_kg(10001, 3333) == 6668
    assert dry_matter_kg(0, 9000) == 0
    assert dry_matter_kg(5000, 0) == 5000
    with pytest.raises(ValidationError):
        dry_matter_kg(5000, 10001)


def test_moisture_verdict_bands() -> None:
    assert moisture_verdict(3499) == "dry"
    assert moisture_verdict(3500) == "lean"
    assert moisture_verdict(4499) == "lean"
    assert moisture_verdict(4500) == "ideal"
    assert moisture_verdict(6000) == "ideal"
    assert moisture_verdict(6001) == "wet"
    assert moisture_verdict(7000) == "wet"
    assert moisture_verdict(7001) == "saturated"


def test_cn_ratio_and_verdict_bands() -> None:
    assert cn_ratio_x100(4200, 210) == 2000
    assert cn_ratio_x100(4500, 150) == 3000
    assert cn_ratio_x100(4800, 80) == 6000
    assert cn_verdict(1999) == "nitrogen_rich"
    assert cn_verdict(2000) == "lean"
    assert cn_verdict(2500) == "ideal"
    assert cn_verdict(3500) == "ideal"
    assert cn_verdict(3501) == "carbon_heavy"
    assert cn_verdict(4500) == "carbon_heavy"
    assert cn_verdict(4501) == "stalled"
    with pytest.raises(ValidationError):
        cn_ratio_x100(4200, 0)


def test_blend_moisture_and_cn_exact() -> None:
    assert blend_moisture_bp(((12000, 7200), (8000, 3200))) == 5600
    assert blend_moisture_bp(((10000, 8000), (5000, 3000))) == 6333
    assert blend_cn_x100(((12000, 4200, 210), (8000, 4800, 80))) == 2810
    assert blend_cn_x100(((10000, 4500, 150),)) == 3000
    with pytest.raises(ValidationError):
        blend_moisture_bp(())
    with pytest.raises(ValidationError):
        blend_cn_x100(((10000, 4500, 0),))


def test_feedstock_verdict_and_woodchip() -> None:
    assert feedstock_verdict(120, 7200) == "accept"
    assert feedstock_verdict(200, 7200) == "accept"
    assert feedstock_verdict(201, 7200) == "quarantine"
    assert feedstock_verdict(500, 5500) == "quarantine"
    assert feedstock_verdict(501, 5500) == "reject"
    assert feedstock_verdict(100, 8500) == "quarantine"
    assert feedstock_verdict(100, 8501) == "reject"
    assert feedstock_verdict(100, 1999) == "quarantine"
    assert woodchip_needed_kg(10000, 8000) == 10000
    assert woodchip_needed_kg(12000, 7200) == 8160
    assert woodchip_needed_kg(12000, 5500) == 0
    assert woodchip_needed_kg(12000, 4000) == 0
