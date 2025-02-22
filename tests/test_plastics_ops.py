"""Plastics operations: flaking, extrusion, pellets, shipments."""

import pytest

from plastics_seed import seed_facility, seed_flake_batch, seed_resin, seed_washed_bale
from sortmark.errors import ConflictError
from sortmark.plastics_ops import produce_flake_batch, record_extrusion_run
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
