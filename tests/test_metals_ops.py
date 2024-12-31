"""Metals operations: lot gate, separation, trading, targets."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.metals import accept_metal_lot, record_magnet_run
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_lot(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "LOT-1",
    moisture_bp: int = 400,
    contamination_bp: int = 200,
    price_cents_per_kg: int = 20,
) -> dict[str, object]:
    source = create_record(
        store,
        registry,
        "metal-source",
        {
            "code": f"SRC-{code}",
            "facility_id": facility_id,
            "label": "Demolition contractor",
            "kind": "demolition",
            "contracted_kg_per_month": 120000,
            "expected_ferrous_bp": 6200,
        },
    )
    return create_record(
        store,
        registry,
        "metal-lot",
        {
            "code": code,
            "facility_id": facility_id,
            "metal_source_id": row_int(source, "id"),
            "label": "Structural steel",
            "metal_type": "steel",
            "received_on": "2026-03-02",
            "gross_kg": 10000,
            "moisture_bp": moisture_bp,
            "contamination_bp": contamination_bp,
            "ferrous_bp": 6200,
            "price_cents_per_kg": price_cents_per_kg,
        },
    )


def test_accept_metal_lot_prices_and_splits(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    lot = seed_lot(store, registry, facility_id)
    result = accept_metal_lot(store, registry, row_int(lot, "id"))
    assert result["verdict"] == "accept"
    assert result["payable_kg"] == 9400
    assert result["ferrous_kg"] == 6200
    assert result["nonferrous_kg"] == 3800
    assert result["total_cents"] == 188000
    stored = get_record(store, registry, "metal-lot", row_int(lot, "id"))
    assert stored["status"] == "accepted"
    assert row_int(stored, "total_cents") == 188000
    with pytest.raises(ConflictError):
        accept_metal_lot(store, registry, row_int(lot, "id"))


def test_accept_metal_lot_quarantine_reject_and_base_price(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    dirty = seed_lot(store, registry, facility_id, code="LOT-Q", contamination_bp=400)
    result = accept_metal_lot(store, registry, row_int(dirty, "id"))
    assert result["verdict"] == "quarantine"
    assert result["total_cents"] == 184000
    again = accept_metal_lot(store, registry, row_int(dirty, "id"))
    assert again["verdict"] == "quarantine"
    rejected = seed_lot(store, registry, facility_id, code="LOT-R", contamination_bp=900)
    refused = accept_metal_lot(store, registry, row_int(rejected, "id"))
    assert refused["verdict"] == "reject"
    assert refused["payable_kg"] == 8700
    unpriced = seed_lot(store, registry, facility_id, code="LOT-B", price_cents_per_kg=0)
    priced = accept_metal_lot(store, registry, row_int(unpriced, "id"))
    assert priced["total_cents"] == 169200
    stored = get_record(store, registry, "metal-lot", row_int(unpriced, "id"))
    assert row_int(stored, "price_cents_per_kg") == 18


def test_magnet_run_recovers_ferrous_and_separates_lot(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    lot = seed_lot(store, registry, facility_id)
    lot_id = row_int(lot, "id")
    with pytest.raises(ConflictError):
        record_magnet_run(
            store,
            registry,
            lot_id,
            code="MAG-0",
            run_on="2026-03-03",
            operator="Jo",
            input_kg=10000,
            ferrous_kg=5700,
            nonferrous_kg=3800,
        )
    accept_metal_lot(store, registry, lot_id)
    with pytest.raises(ValidationError):
        record_magnet_run(
            store,
            registry,
            lot_id,
            code="MAG-X",
            run_on="2026-03-03",
            operator="Jo",
            input_kg=10000,
            ferrous_kg=7000,
            nonferrous_kg=4000,
        )
    result = record_magnet_run(
        store,
        registry,
        lot_id,
        code="MAG-1",
        run_on="2026-03-03",
        operator="Jo",
        input_kg=10000,
        ferrous_kg=5700,
        nonferrous_kg=3800,
        reject_kg=300,
        magnet_strength_mt=120,
    )
    assert result["expected_ferrous_kg"] == 6200
    assert result["recovery_bp"] == 9193
    assert result["recovery_verdict"] == "excellent"
    assert result["ferrous_share_bp"] == 6000
    assert result["loss_kg"] == 200
    assert get_record(store, registry, "metal-lot", lot_id)["status"] == "separated"
