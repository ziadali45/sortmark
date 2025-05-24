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


def _shred(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    lot_id: int,
    *,
    input_grams: int = 600000,
    crumb_purity_bp: int = 9600,
) -> dict[str, object]:
    return shred_tyre_lot(
        store,
        registry,
        code="SHRED1",
        crumb_code="CRUMB1",
        steel_code="STEEL1",
        fluff_code="FLUFF1",
        facility_id=facility_id,
        tyre_lot_id=lot_id,
        shredded_on="2026-03-03",
        input_grams=input_grams,
        crumb_grams=360000,
        steel_grams=90000,
        fluff_grams=60000,
        minutes=120,
        mesh_size=40,
        crumb_purity_bp=crumb_purity_bp,
        steel_purity_bp=9600,
        fluff_moisture_bp=1000,
    )


def test_shred_refuses_input_past_usable_and_low_purity(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    with pytest.raises(ConflictError):
        _shred(store, registry, facility_id, lot_id, input_grams=600001)
    with pytest.raises(ConflictError):
        _shred(store, registry, facility_id, lot_id, crumb_purity_bp=9199)
    assert list_records(store, registry, "shred-batch") == []
    assert list_records(store, registry, "crumb-lot") == []
    lot = get_record(store, registry, "tyre-lot", lot_id)
    assert lot["status"] == "graded"


def test_shred_refuses_wrong_facility_and_second_shred(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    source_id = seed_source(store, registry)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    with pytest.raises(ConflictError):
        _shred(store, registry, other_id, lot_id)
    result = _shred(store, registry, facility_id, lot_id)
    assert result["recovery_bp"] == 8500
    with pytest.raises(ConflictError):
        _shred(store, registry, facility_id, lot_id)
    assert len(list_records(store, registry, "shred-batch")) == 1


def test_produce_crumb_lot_prices_by_mesh_and_purity(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    result = produce_crumb_lot(
        store,
        registry,
        code="CRUMB9",
        facility_id=facility_id,
        source_id=source_id,
        produced_on="2026-03-05",
        weight_grams=360000,
        mesh_size=40,
        purity_bp=9600,
    )
    assert result["price_cents_per_kg"] == 45
    assert result["mesh_band"] == "fine"
    assert result["mesh_share_bp"] == 11500
    assert result["purity_band_bp"] == 9200
    assert result["effective_price_cents_per_kg"] == 48
    assert result["total_cents"] == 17140
    assert result["value_per_tonne_cents"] == 47611
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "stored"
    assert lot["shred_batch_id"] is None


def test_produce_crumb_lot_gates(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    with pytest.raises(ConflictError):
        produce_crumb_lot(
            store,
            registry,
            code="CRUMB8",
            facility_id=facility_id,
            source_id=source_id,
            produced_on="2026-03-05",
            weight_grams=360000,
            mesh_size=40,
            purity_bp=9199,
        )
    shredded = seed_shredded(store, registry, facility_id, source_id)
    batch = shredded["batch"]
    assert isinstance(batch, dict)
    batch_id = batch["id"]
    assert isinstance(batch_id, int)
    with pytest.raises(ConflictError):
        produce_crumb_lot(
            store,
            registry,
            code="CRUMB7",
            facility_id=facility_id,
            source_id=source_id,
            produced_on="2026-03-05",
            weight_grams=360001,
            mesh_size=40,
            purity_bp=9600,
            shred_batch_id=batch_id,
        )
    assert len(list_records(store, registry, "crumb-lot")) == 1


def test_plan_and_dispatch_shipment_ships_crumb_once(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    crumb_id = seed_crumb_lot(store, registry, facility_id, source_id)
    planned = plan_rubber_shipment(
        store,
        registry,
        code="SHIP1",
        facility_id=facility_id,
        planned_on="2026-03-04",
        weight_grams=360000,
        price_cents_per_kg=55,
        crumb_lot_id=crumb_id,
    )
    assert planned["total_cents"] == 19800
    assert planned["price_cents_per_tonne"] == 55000
    assert planned["margin_cents"] == 2660
    assert planned["margin_bp"] == 1343
    shipment = planned["shipment"]
    assert isinstance(shipment, dict)
    shipment_id = shipment["id"]
    assert isinstance(shipment_id, int)
    dispatched = dispatch_rubber_shipment(store, registry, shipment_id)
    assert dispatched["weight_grams"] == 360000
    assert dispatched["total_cents"] == 19800
    lot = dispatched["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "shipped"
    with pytest.raises(ConflictError):
        dispatch_rubber_shipment(store, registry, shipment_id)


def test_plan_shipment_refuses_overweight_and_wrong_facility(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    source_id = seed_source(store, registry)
    crumb_id = seed_crumb_lot(store, registry, facility_id, source_id)
    with pytest.raises(ConflictError):
        plan_rubber_shipment(
            store,
            registry,
            code="SHIP8",
            facility_id=facility_id,
            planned_on="2026-03-04",
            weight_grams=360001,
            price_cents_per_kg=55,
            crumb_lot_id=crumb_id,
        )
    with pytest.raises(ConflictError):
        plan_rubber_shipment(
            store,
            registry,
            code="SHIP9",
            facility_id=other_id,
            planned_on="2026-03-04",
            weight_grams=360000,
            price_cents_per_kg=55,
            crumb_lot_id=crumb_id,
        )
    assert list_records(store, registry, "rubber-shipment") == []


def test_set_and_assess_target_met(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    seed_lot(store, registry, facility_id, source_id)
    target_id = seed_target(store, registry, facility_id)
    result = assess_tyre_target(store, registry, target_id)
    assert result["outcome"] == "met"
    assert result["lots"] == 1
    assert result["achieved_grams"] == 600000
    assert result["target_grams"] == 500000
    assert result["attainment_bp"] == 12000
    assert result["shortfall_grams"] == 0
    assert result["surplus_grams"] == 100000
    assert result["standing"] == "met"
    target = result["target"]
    assert isinstance(target, dict)
    assert target["status"] == "met"
    assert target["achieved_grams"] == 600000
    assert target["attainment_bp"] == 12000
    with pytest.raises(ConflictError):
        assess_tyre_target(store, registry, target_id)


def test_assess_target_missed_excludes_rejected_and_outside_period(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    receive_tyre_lot(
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
    set_result = set_tyre_target(
        store,
        registry,
        code="TARGET9",
        facility_id=facility_id,
        label="April recovery",
        period_start="2026-04-01",
        period_days=30,
        target_grams=500000,
    )
    assert set_result["daily_rate_grams"] == 16667
    target = set_result["target"]
    assert isinstance(target, dict)
    target_id = target["id"]
    assert isinstance(target_id, int)
    result = assess_tyre_target(store, registry, target_id)
    assert result["outcome"] == "missed"
    assert result["lots"] == 0
    assert result["achieved_grams"] == 0
    assert result["attainment_bp"] == 0
    assert result["shortfall_grams"] == 500000
    assert result["standing"] == "behind"
    transition_record(store, registry, "tyre-target", target_id, "closed")
    closed = get_record(store, registry, "tyre-target", target_id)
    assert closed["status"] == "closed"
