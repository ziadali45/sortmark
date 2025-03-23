"""Paper report aggregates computed in SQL."""

from paper_seed import seed_bale, seed_base, seed_fibre_lot
from sortmark.paper_dispatch import dispatch_paper_shipment
from sortmark.paper_ops import record_moisture_test
from sortmark.paper_reports import (
    bales_by_grade,
    fibre_lot_standings,
    moisture_summary,
    monthly_shipments,
    repulp_yield_by_grade,
)
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_full(store: Store, registry: SpecRegistry) -> tuple[int, int]:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    seed_bale(
        store,
        registry,
        facility_id,
        grade_id,
        code="BALE-WET",
        gross_g=10000000,
        tare_g=0,
        moisture_bp=1500,
    )
    record_moisture_test(
        store,
        registry,
        code="MT-1",
        facility_id=facility_id,
        tested_on="2026-02-02",
        tester="amy",
        sample_wet_g=1000,
        sample_dry_g=900,
        fibre_lot_id=row_int(lot, "id"),
    )
    dispatch_paper_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        fibre_lot_id=row_int(lot, "id"),
        buyer="Board Mill",
        shipped_on="2026-02-04",
        net_g=10000000,
        moisture_bp=1000,
        haul_cents=5000,
    )
    return facility_id, grade_id


def test_bales_by_grade(store: Store, registry: SpecRegistry) -> None:
    facility_id, _ = seed_full(store, registry)
    rows = bales_by_grade(store, registry, facility_id=facility_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["code"] == "OCC"
    assert row["bales"] == 2
    assert row["net_g"] == 30000000
    assert row["dry_g"] == 26500000
    assert row["accepted_g"] == 20000000
    assert row["rejected_g"] == 10000000
    assert row["avg_moisture_bp"] == 1250
    assert row["over_limit_bales"] == 1
    assert bales_by_grade(store, registry, facility_id=9999)[0]["bales"] == 0


def test_fibre_lot_standings_and_moisture(store: Store, registry: SpecRegistry) -> None:
    seed_full(store, registry)
    lots = fibre_lot_standings(store, registry)
    assert len(lots) == 1
    assert lots[0]["code"] == "FIB-1"
    assert lots[0]["stock_g"] == 7000000
    assert lots[0]["dry_g"] == 6300000
    assert lots[0]["fill_bp"] == 140
    assert lots[0]["standing"] == "filling"
    assert lots[0]["headroom_g"] == 493000000
    summary = moisture_summary(store, registry)
    assert summary == {
        "tests": 1,
        "avg_moisture_bp": 1000,
        "max_moisture_bp": 1000,
        "bale_tests": 0,
        "fibre_lot_tests": 1,
    }


def test_repulp_yield_and_monthly_shipments(store: Store, registry: SpecRegistry) -> None:
    seed_full(store, registry)
    yields = repulp_yield_by_grade(store, registry)
    assert len(yields) == 1
    assert yields[0]["grade_code"] == "OCC"
    assert yields[0]["runs"] == 1
    assert yields[0]["input_g"] == 20000000
    assert yields[0]["fibre_g"] == 17000000
    assert yields[0]["yield_bp"] == 8500
    assert yields[0]["loss_bp"] == 1500
    months = monthly_shipments(store, registry)
    assert len(months) == 1
    assert months[0]["month"] == "2026-02"
    assert months[0]["shipments"] == 1
    assert months[0]["billable_g"] == 10000000
    assert months[0]["net_cents"] == 115000
    assert months[0]["net_cents_per_tonne"] == 11500
