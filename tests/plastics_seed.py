"""Shared seeding for plastics tests: facility, resin, bale, flake.

Helpers write through the record engine or a domain operation
and move status through transitions, as the CLI would."""

from sortmark.plastics import receive_plastic_bale
from sortmark.plastics_ops import (
    produce_flake_batch,
    produce_pellet_lot,
    record_extrusion_run,
    record_wash_run,
)
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def _record_id(result: dict[str, object], key: str) -> int:
    record = result[key]
    if not isinstance(record, dict):
        raise TypeError(f"{key} result must be a record")
    return row_int(record, "id")


def seed_facility(store: Store, registry: SpecRegistry, code: str = "MRF1") -> int:
    facility = create_record(
        store, registry, "facility", {"code": code, "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_resin(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str = "PET-A",
    resin_code: str = "pet",
    contamination_limit_bp: int = 800,
    activate: bool = True,
) -> int:
    """PET resin: limit 800 bp, purity floor 9000, prices 35/55/85."""
    resin = create_record(
        store,
        registry,
        "resin-type",
        {
            "code": code,
            "label": "PET clear",
            "resin_code": resin_code,
            "contamination_limit_bp": contamination_limit_bp,
            "min_purity_bp": 9000,
            "bale_price_cents_per_kg": 35,
            "flake_price_cents_per_kg": 55,
            "pellet_price_cents_per_kg": 85,
        },
    )
    resin_id = row_int(resin, "id")
    if activate:
        transition_record(store, registry, "resin-type", resin_id, "active")
    return resin_id


def seed_bale(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    resin_id: int,
    *,
    code: str = "BALE1",
    gross_kg: int = 1000,
    contamination_bp: int = 800,
) -> int:
    """A 1000 kg bale at 800 bp: net 920 kg, standard grade."""
    result = receive_plastic_bale(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        resin_id=resin_id,
        received_on="2026-03-02",
        gross_kg=gross_kg,
        contamination_bp=contamination_bp,
    )
    return _record_id(result, "bale")


def seed_washed_bale(store: Store, registry: SpecRegistry, facility_id: int, resin_id: int) -> int:
    """The seeded bale washed: 900 kg in, 810 kg washed, 90 kg loss."""
    bale_id = seed_bale(store, registry, facility_id, resin_id)
    record_wash_run(
        store,
        registry,
        code="WASH1",
        facility_id=facility_id,
        bale_id=bale_id,
        run_on="2026-03-03",
        input_kg=900,
        washed_kg=810,
        minutes=180,
    )
    return bale_id


def seed_flake_batch(store: Store, registry: SpecRegistry, facility_id: int, resin_id: int) -> int:
    """Stored flake from the washed bale: 810 in, 700 flake, 60 fines."""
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
    return _record_id(result, "batch")


def seed_pellet_lot(store: Store, registry: SpecRegistry, facility_id: int, resin_id: int) -> int:
    """Stored pellets: flake extruded 700 to 630, lot at 9500 bp."""
    batch_id = seed_flake_batch(store, registry, facility_id, resin_id)
    record_extrusion_run(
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
        flake_batch_id=batch_id,
    )
    return _record_id(result, "lot")
