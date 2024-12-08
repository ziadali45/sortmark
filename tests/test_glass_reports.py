"""Glass SQL reports over a seeded operating scenario."""

from glass_seed import seed_base
from sortmark.glass_dispatch import close_glass_target, dispatch_cullet_shipment
from sortmark.glass_ops import (
    feed_furnace_batch,
    receive_cullet_lot,
    record_cullet_check,
    run_colour_sort,
)
from sortmark.glass_reports import bunker_standings, lots_by_source
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_scenario(store: Store, registry: SpecRegistry) -> tuple[int, int, int]:
    facility_id, source_id, bunker_id = seed_base(store, registry)
    lot = receive_cullet_lot(
        store,
        registry,
        code="LOT-1",
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-02-01",
        net_kg=20000,
        clear_bp=7000,
        green_bp=2000,
        amber_bp=800,
        other_bp=200,
        contamination_bp=300,
    )["lot"]
    assert isinstance(lot, dict)
    run_colour_sort(
        store,
        registry,
        code="RUN-1",
        facility_id=facility_id,
        lot_id=row_int(lot, "id"),
        bunker_id=bunker_id,
        run_on="2026-02-02",
        operator="ruth",
        target_colour="clear",
        input_kg=20000,
        accepted_kg=17000,
        reject_kg=2000,
        fines_kg=1000,
        purity_bp=9850,
    )
    for code, ceramic, moisture in (("CHK-1", 5, 100), ("CHK-2", 11, 0), ("CHK-3", 0, 400)):
        record_cullet_check(
            store,
            registry,
            code=code,
            facility_id=facility_id,
            checked_on="2026-02-02",
            checker="amy",
            grade="flint",
            ceramic_bp=ceramic,
            metal_bp=2,
            organic_bp=50,
            moisture_bp=moisture,
            bunker_id=bunker_id,
        )
    feed_furnace_batch(
        store,
        registry,
        code="FEED-1",
        facility_id=facility_id,
        bunker_id=bunker_id,
        fed_on="2026-02-03",
        grade="flint",
        net_kg=6000,
        cullet_share_bp=6000,
    )
    dispatch_cullet_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        bunker_id=bunker_id,
        buyer="Flint Glass Co",
        grade="flint",
        shipped_on="2026-02-04",
        net_kg=10000,
        price_cents_per_tonne=4500,
        contamination_bp=300,
        haul_cents=2000,
    )
    target = create_record(
        store,
        registry,
        "glass-target",
        {
            "code": "GT-1",
            "facility_id": facility_id,
            "period_start": "2026-02-01",
            "target_bp": 8000,
        },
    )
    close_glass_target(store, registry, row_int(target, "id"), inbound_kg=10000, recovered_kg=9000)
    return facility_id, source_id, bunker_id


def test_bunker_and_source_reports(store: Store, registry: SpecRegistry) -> None:
    seed_scenario(store, registry)
    bunkers = bunker_standings(store, registry)
    assert len(bunkers) == 1
    assert bunkers[0]["code"] == "BNK-CLR"
    assert bunkers[0]["stock_kg"] == 1000
    assert bunkers[0]["headroom_kg"] == 99000
    assert bunkers[0]["fill_bp"] == 100
    assert bunkers[0]["standing"] == "filling"
    sources = lots_by_source(store, registry)
    assert len(sources) == 1
    assert sources[0]["lots"] == 1
    assert sources[0]["net_kg"] == 20000
    assert sources[0]["accepted_kg"] == 20000
    assert sources[0]["rejected_kg"] == 0
    assert sources[0]["processed_kg"] == 20000
    assert sources[0]["avg_contamination_bp"] == 300
    assert sources[0]["over_limit_lots"] == 0
