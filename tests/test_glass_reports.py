"""Glass SQL reports over a seeded operating scenario."""

from glass_seed import seed_base
from sortmark.glass_dispatch import close_glass_target, dispatch_cullet_shipment
from sortmark.glass_ops import (
    feed_furnace_batch,
    receive_cullet_lot,
    record_cullet_check,
    run_colour_sort,
)
from sortmark.glass_reports import (
    bunker_standings,
    check_summary,
    colour_mix_totals,
    feed_by_grade,
    glass_report,
    lot_status_totals,
    lots_by_source,
    monthly_shipments,
    shipment_status_totals,
    sort_yield_by_colour,
    target_standings,
)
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


def test_colour_mix_and_sort_yield_reports(store: Store, registry: SpecRegistry) -> None:
    seed_scenario(store, registry)
    assert colour_mix_totals(store, registry) == {
        "lots": 1,
        "net_kg": 20000,
        "clear_kg": 14000,
        "green_kg": 4000,
        "amber_kg": 1600,
        "other_kg": 400,
    }
    yields = sort_yield_by_colour(store, registry)
    assert len(yields) == 1
    assert yields[0]["target_colour"] == "clear"
    assert yields[0]["runs"] == 1
    assert yields[0]["input_kg"] == 20000
    assert yields[0]["accepted_kg"] == 17000
    assert yields[0]["reject_kg"] == 2000
    assert yields[0]["fines_kg"] == 1000
    assert yields[0]["yield_bp"] == 8500
    assert yields[0]["avg_purity_bp"] == 9850
    assert lot_status_totals(store) == [
        {"status": "processed", "lots": 1, "net_kg": 20000, "processed_kg": 20000}
    ]
    assert shipment_status_totals(store) == [
        {"status": "dispatched", "shipments": 1, "net_kg": 10000, "net_cents": 42100}
    ]


def test_monthly_feed_check_and_target_reports(store: Store, registry: SpecRegistry) -> None:
    seed_scenario(store, registry)
    monthly = monthly_shipments(store, registry)
    assert len(monthly) == 1
    assert monthly[0]["month"] == "2026-02"
    assert monthly[0]["shipments"] == 1
    assert monthly[0]["net_kg"] == 10000
    assert monthly[0]["gross_cents"] == 45000
    assert monthly[0]["deduction_cents"] == 900
    assert monthly[0]["haul_cents"] == 2000
    assert monthly[0]["net_cents"] == 42100
    assert monthly[0]["net_cents_per_tonne"] == 4210
    feed = feed_by_grade(store, registry)
    assert len(feed) == 1
    assert feed[0]["grade"] == "flint"
    assert feed[0]["batches"] == 1
    assert feed[0]["net_kg"] == 6000
    assert feed[0]["virgin_displaced_kg"] == 3600
    assert feed[0]["avg_cullet_share_bp"] == 6000
    assert check_summary(store, registry) == {
        "checks": 3,
        "pass": 1,
        "marginal": 1,
        "fail": 1,
    }
    targets = target_standings(store, registry)
    assert len(targets) == 1
    assert targets[0]["status"] == "met"
    assert targets[0]["recovery_bp"] == 9000
    assert targets[0]["gap_bp"] == 1000


def test_combined_glass_report_totals(store: Store, registry: SpecRegistry) -> None:
    seed_scenario(store, registry)
    report = glass_report(store, registry, on_date="2026-02-28")
    assert report["on_date"] == "2026-02-28"
    assert report["bunker_stock_kg"] == 1000
    assert report["bunker_headroom_kg"] == 99000
    assert report["accepted_kg"] == 20000
    assert report["sorted_kg"] == 17000
    assert report["fed_kg"] == 6000
    assert report["shipped_kg"] == 10000
    assert report["shipped_net_cents"] == 42100
    assert report["deduction_cents"] == 900
    checks = report["checks"]
    assert isinstance(checks, dict)
    assert checks["fail"] == 1


def test_empty_glass_report_is_zero(store: Store, registry: SpecRegistry) -> None:
    report = glass_report(store, registry, on_date="2026-02-28")
    assert report["bunker_stock_kg"] == 0
    assert report["accepted_kg"] == 0
    assert report["shipped_net_cents"] == 0
    assert report["bunkers"] == []
    assert report["checks"] == {"checks": 0, "pass": 0, "marginal": 0, "fail": 0}
    assert colour_mix_totals(store, registry)["net_kg"] == 0
