"""Plastics operations: flaking, extrusion, pellets, shipments."""

import pytest

from plastics_seed import (
    seed_facility,
    seed_flake_batch,
    seed_pellet_lot,
    seed_resin,
    seed_washed_bale,
)
from sortmark.errors import ConflictError
from sortmark.plastics_ops import (
    dispatch_plastic_shipment,
    plan_plastic_shipment,
    produce_flake_batch,
    produce_pellet_lot,
    record_extrusion_run,
)
from sortmark.records import get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def test_produce_flake_batch_yield_value_and_bale_state(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    bale_id = seed_washed_bale(store, registry, facility_id, resin_id)
    result = produce_flake_batch(
        store,
        registry,
        code="FLAKE1",
        facility_id=facility_id,
        bale_id=bale_id,
        produced_on="2026-03-04",
        input_kg=810,
        flake_kg=700,
        fines_kg=60,
        moisture_bp=200,
    )
    assert result["waste_kg"] == 50
    assert result["yield_bp"] == 8641
    assert result["fines_share_bp"] == 740
    assert result["dry_flake_kg"] == 686
    assert result["price_cents_per_kg"] == 55
    assert result["total_cents"] == 38500
    batch = result["batch"]
    assert isinstance(batch, dict)
    assert batch["status"] == "stored"
    bale = get_record(store, registry, "plastic-bale", bale_id)
    assert bale["status"] == "processed"


def test_flake_refuses_unwashed_bale_and_rolls_back(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    bale_id = seed_washed_bale(store, registry, facility_id, resin_id)
    produce_flake_batch(
        store,
        registry,
        code="FLAKE1",
        facility_id=facility_id,
        bale_id=bale_id,
        produced_on="2026-03-04",
        input_kg=810,
        flake_kg=700,
        fines_kg=60,
        moisture_bp=200,
    )
    with pytest.raises(ConflictError):
        produce_flake_batch(
            store,
            registry,
            code="FLAKE2",
            facility_id=facility_id,
            bale_id=bale_id,
            produced_on="2026-03-04",
            input_kg=100,
            flake_kg=90,
            fines_kg=5,
            moisture_bp=200,
        )
    batches = list_records(store, registry, "flake-batch")
    assert [row["code"] for row in batches] == ["FLAKE1"]


def test_extrusion_run_yield_and_batch_state(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    batch_id = seed_flake_batch(store, registry, facility_id, resin_id)
    result = record_extrusion_run(
        store,
        registry,
        code="EXT1",
        facility_id=facility_id,
        flake_batch_id=batch_id,
        run_on="2026-03-05",
        input_kg=700,
        pellet_kg=630,
        minutes=210,
    )
    assert result["scrap_kg"] == 70
    assert result["yield_bp"] == 9000
    assert result["throughput_kg_per_hour"] == 200
    batch = get_record(store, registry, "flake-batch", batch_id)
    assert batch["status"] == "extruded"
    with pytest.raises(ConflictError):
        record_extrusion_run(
            store,
            registry,
            code="EXT2",
            facility_id=facility_id,
            flake_batch_id=batch_id,
            run_on="2026-03-06",
            input_kg=100,
            pellet_kg=90,
            minutes=30,
        )


def test_extrusion_refuses_input_past_flake_held(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    batch_id = seed_flake_batch(store, registry, facility_id, resin_id)
    with pytest.raises(ConflictError):
        record_extrusion_run(
            store,
            registry,
            code="EXT1",
            facility_id=facility_id,
            flake_batch_id=batch_id,
            run_on="2026-03-05",
            input_kg=701,
            pellet_kg=630,
            minutes=210,
        )
    assert list_records(store, registry, "extrusion-run") == []
    batch = get_record(store, registry, "flake-batch", batch_id)
    assert batch["status"] == "stored"


def test_produce_pellet_lot_pricing_and_state(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    result = produce_pellet_lot(
        store,
        registry,
        code="PELLET1",
        facility_id=facility_id,
        resin_id=resin_id,
        produced_on="2026-03-05",
        weight_kg=630,
        purity_bp=9500,
        melt_flow_tenths=25,
    )
    assert result["price_cents_per_kg"] == 85
    assert result["purity_band_bp"] == 9000
    assert result["effective_price_cents_per_kg"] == 77
    assert result["melt_flow_band"] == "moulding"
    assert result["total_cents"] == 48195
    assert result["value_per_tonne_cents"] == 76500
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "stored"
    assert lot["flake_batch_id"] is None


def test_pellet_lot_refuses_purity_below_resin_floor(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    with pytest.raises(ConflictError):
        produce_pellet_lot(
            store,
            registry,
            code="PELLET1",
            facility_id=facility_id,
            resin_id=resin_id,
            produced_on="2026-03-05",
            weight_kg=630,
            purity_bp=8999,
            melt_flow_tenths=25,
        )
    assert list_records(store, registry, "pellet-lot") == []


def test_plan_and_dispatch_shipment_ships_lot_once(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    lot_id = seed_pellet_lot(store, registry, facility_id, resin_id)
    planned = plan_plastic_shipment(
        store,
        registry,
        code="SHIP1",
        facility_id=facility_id,
        planned_on="2026-03-06",
        weight_kg=630,
        price_cents_per_kg=95,
        pellet_lot_id=lot_id,
    )
    assert planned["total_cents"] == 59850
    assert planned["price_cents_per_tonne"] == 95000
    assert planned["margin_cents"] == 11655
    assert planned["margin_bp"] == 1947
    shipment = planned["shipment"]
    assert isinstance(shipment, dict)
    shipment_id = shipment["id"]
    assert isinstance(shipment_id, int)
    dispatched = dispatch_plastic_shipment(store, registry, shipment_id)
    assert dispatched["weight_kg"] == 630
    assert dispatched["total_cents"] == 59850
    lot = get_record(store, registry, "pellet-lot", lot_id)
    assert lot["status"] == "shipped"
    with pytest.raises(ConflictError):
        dispatch_plastic_shipment(store, registry, shipment_id)


def test_shipment_refuses_weight_past_lot_and_rolls_back(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    lot_id = seed_pellet_lot(store, registry, facility_id, resin_id)
    with pytest.raises(ConflictError):
        plan_plastic_shipment(
            store,
            registry,
            code="SHIP1",
            facility_id=facility_id,
            planned_on="2026-03-06",
            weight_kg=631,
            price_cents_per_kg=95,
            pellet_lot_id=lot_id,
        )
    assert list_records(store, registry, "plastic-shipment") == []
    lot = get_record(store, registry, "pellet-lot", lot_id)
    assert lot["status"] == "stored"
