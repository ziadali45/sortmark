"""Timber SQL reports and target assessment."""

from typing import cast

import pytest

from sortmark.errors import ConflictError
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber_dispatch import (
    assess_timber_target,
    close_timber_target,
    dispatch_biomass_shipment,
)
from sortmark.timber_ops import record_contamination_check
from sortmark.timber_reports import (
    chip_lot_standings,
    contamination_summary,
    lots_by_source,
    monthly_shipments,
    mulch_lot_standings,
    target_standings,
    timber_report,
)
from timber_seed import seed_base, seed_lot, seed_stock_lots


def seed_shipped(store: Store, registry: SpecRegistry) -> tuple[int, int]:
    facility_id, source_id = seed_base(store, registry)
    chip_lot, mulch_lot = seed_stock_lots(store, registry, facility_id, source_id)
    dispatch_biomass_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        product="chip",
        stock_lot_id=row_int(chip_lot, "id"),
        buyer="Energy Plant",
        shipped_on="2026-02-04",
        net_g=10000000,
        moisture_bp=2000,
        haul_cents=5000,
    )
    dispatch_biomass_shipment(
        store,
        registry,
        code="SHP-M",
        facility_id=facility_id,
        product="mulch",
        stock_lot_id=row_int(mulch_lot, "id"),
        buyer="Garden Centre",
        shipped_on="2026-02-05",
        net_g=2000000,
        moisture_bp=2000,
    )
    return facility_id, source_id


def test_stock_lot_standings(store: Store, registry: SpecRegistry) -> None:
    seed_shipped(store, registry)
    chip_rows = chip_lot_standings(store, registry)
    assert len(chip_rows) == 1
    assert chip_rows[0]["code"] == "CHIPLOT-1"
    assert chip_rows[0]["stock_g"] == 4000000
    assert chip_rows[0]["headroom_g"] == 496000000
    assert chip_rows[0]["fill_bp"] == 80
    assert chip_rows[0]["standing"] == "filling"
    assert chip_rows[0]["energy_mj"] == 56448
    mulch_rows = mulch_lot_standings(store, registry)
    assert mulch_rows[0]["code"] == "MULCH-1"
    assert mulch_rows[0]["stock_g"] == 2000000
    assert mulch_rows[0]["fill_bp"] == 40


def test_lots_by_source_and_contamination(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_shipped(store, registry)
    seed_lot(store, registry, facility_id, source_id, code="LOT-W", moisture_bp=3600)
    record_contamination_check(
        store,
        registry,
        code="CHK-1",
        facility_id=facility_id,
        checked_on="2026-02-06",
        tester="amy",
        sample_wet_g=1000,
        sample_dry_g=750,
        contaminant_g=30,
        chip_lot_id=1,
    )
    rows = lots_by_source(store, registry, facility_id=facility_id)
    assert len(rows) == 1
    assert rows[0]["code"] == "DEMO"
    assert rows[0]["lots"] == 2
    assert rows[0]["net_g"] == 40000000
    assert rows[0]["accepted_g"] == 20000000
    assert rows[0]["rejected_g"] == 20000000
    assert rows[0]["over_limit_lots"] == 1
    assert rows[0]["clean_lots"] == 2
    summary = contamination_summary(store, registry)
    assert summary["checks"] == 1
    assert summary["avg_moisture_bp"] == 2500
    assert summary["avg_contamination_bp"] == 300
    assert summary["chip_lot_checks"] == 1
    assert summary["lot_checks"] == 0


def test_monthly_shipments_and_combined_report(store: Store, registry: SpecRegistry) -> None:
    seed_shipped(store, registry)
    monthly = monthly_shipments(store, registry)
    assert [row["product"] for row in monthly] == ["chip", "mulch"]
    assert monthly[0]["month"] == "2026-02"
    assert monthly[0]["net_g"] == 10000000
    assert monthly[0]["energy_mj"] == 141120
    assert monthly[0]["net_cents"] == 85000
    assert monthly[0]["net_cents_per_tonne"] == 8500
    assert monthly[1]["net_cents"] == 32000
    assert monthly[1]["net_cents_per_tonne"] == 16000
    report = timber_report(store, registry, on_date="2026-02-28")
    assert report["on_date"] == "2026-02-28"
    assert report["chip_stock_g"] == 4000000
    assert report["chip_dry_g"] == 3200000
    assert report["mulch_stock_g"] == 2000000
    assert report["accepted_g"] == 20000000
    assert report["shipped_g"] == 12000000
    assert report["shipped_energy_mj"] == 141120
    assert report["shipped_net_cents"] == 117000
    assert len(cast(list[object], report["by_source"])) == 1
    assert len(cast(list[object], report["monthly_shipments"])) == 2


def test_target_assessment_and_standings(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    seed_lot(store, registry, facility_id, source_id)
    seed_lot(store, registry, facility_id, source_id, code="LOT-W", moisture_bp=3600)
    target = create_record(
        store,
        registry,
        "timber-target",
        {
            "code": "TGT-1",
            "facility_id": facility_id,
            "label": "February intake",
            "starts_on": "2026-02-01",
            "ends_on": "2026-02-28",
            "target_g": 25000000,
        },
    )
    result = assess_timber_target(store, registry, row_int(target, "id"))
    assert result["achieved_g"] == 20000000
    assert result["attainment_bp"] == 8000
    assert result["standing"] == "on_track"
    stored = cast(dict[str, object], result["target"])
    assert stored["achieved_g"] == 20000000
    assert stored["attainment_bp"] == 8000
    rows = target_standings(store, registry, facility_id=facility_id)
    assert len(rows) == 1
    assert rows[0]["achieved_g"] == 20000000
    assert rows[0]["attainment_bp"] == 8000
    assert rows[0]["standing"] == "on_track"
    closed = close_timber_target(store, registry, row_int(target, "id"))
    assert cast(dict[str, object], closed["target"])["status"] == "closed"
    assert closed["attainment_bp"] == 8000
    with pytest.raises(ConflictError):
        assess_timber_target(store, registry, row_int(target, "id"))
    with pytest.raises(ConflictError):
        close_timber_target(store, registry, row_int(target, "id"))
