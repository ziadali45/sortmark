"""Tyre operations: gate, shredding, products, shipments, targets."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.tyres import receive_tyre_lot
from sortmark.tyres_ops import (
    assess_tyre_target,
    dispatch_rubber_shipment,
    plan_rubber_shipment,
    produce_crumb_lot,
    set_tyre_target,
    shred_tyre_lot,
)
from tyres_seed import (
    seed_crumb_lot,
    seed_facility,
    seed_lot,
    seed_shipment,
    seed_shredded,
    seed_source,
    seed_target,
)


def test_receive_lot_snapshots_grade_and_value(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    result = receive_tyre_lot(
        store,
        registry,
        code="LOT1",
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-03-02",
        tyre_count=100,
        gross_grams=1000000,
        wear_bp=4000,
    )
    assert result["wear_grade"] == "standard"
    assert result["usable_grams"] == 600000
    assert result["worn_grams"] == 400000
    assert result["average_tyre_grams"] == 10000
    assert result["price_cents_per_kg"] == 12
    assert result["effective_price_cents_per_kg"] == 10
    assert result["total_cents"] == 6120
    assert result["rejected"] is False
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "graded"


def test_receive_over_wear_limit_rejects_in_same_transaction(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    result = receive_tyre_lot(
        store,
        registry,
        code="LOT9",
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-03-02",
        tyre_count=10,
        gross_grams=100000,
        wear_bp=9000,
    )
    assert result["wear_grade"] == "reject"
    assert result["usable_grams"] == 10000
    assert result["total_cents"] == 0
    assert result["rejected"] is True
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "rejected"


def test_receive_requires_active_source(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, activate=False)
    with pytest.raises(ConflictError):
        seed_lot(store, registry, facility_id, source_id)
    assert list_records(store, registry, "tyre-lot") == []
    with pytest.raises(ValidationError):
        receive_tyre_lot(
            store,
            registry,
            code="LOT0",
            facility_id=facility_id,
            source_id=source_id,
            received_on="2026-03-02",
            tyre_count=0,
            gross_grams=1000000,
            wear_bp=4000,
        )


def test_shred_creates_stored_products_and_shreds_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    result = seed_shredded(store, registry, facility_id, source_id)
    assert result["waste_grams"] == 90000
    assert result["recovered_grams"] == 510000
    assert result["crumb_share_bp"] == 6000
    assert result["steel_share_bp"] == 1500
    assert result["fluff_share_bp"] == 1000
    assert result["recovery_bp"] == 8500
    assert result["waste_bp"] == 1500
    assert result["throughput_grams_per_hour"] == 300000
    assert result["mesh_band"] == "fine"
    assert result["crumb_total_cents"] == 17140
    assert result["steel_total_cents"] == 2700
    assert result["fluff_total_cents"] == 432
    assert result["recovered_value_cents"] == 20272
    for key in ("crumb_lot", "steel_lot", "fluff_lot"):
        lot = result[key]
        assert isinstance(lot, dict)
        assert lot["status"] == "stored"
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "shredded"
    batch = result["batch"]
    assert isinstance(batch, dict)
    assert batch["status"] == "recorded"
    assert batch["waste_grams"] == 90000
