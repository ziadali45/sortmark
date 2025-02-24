"""Plastics reports: SQL aggregates over the full recycling chain."""

from plastics_seed import seed_facility, seed_pellet_lot, seed_resin
from sortmark.plastics import receive_plastic_bale, record_contamination_sample
from sortmark.plastics_ops import dispatch_plastic_shipment, plan_plastic_shipment
from sortmark.plastics_reports import (
    bale_status_totals,
    bales_by_grade,
    bales_by_resin,
    extrusion_totals,
    flake_summary,
    samples_by_verdict,
    wash_totals,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def _seed_chain(store: Store, registry: SpecRegistry) -> tuple[int, int]:
    """One full chain plus a rejected bale, a sample and a shipment.

    Chain: 1000 gross / 920 net bale, 900 washed to 810,
    700 flake, 630 pellets shipped at 95 cents. Plus a sampled
    100 kg bale (net 92) and a rejected 500 kg bale (net 400).
    """
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    lot_id = seed_pellet_lot(store, registry, facility_id, resin_id)
    sampled = receive_plastic_bale(
        store,
        registry,
        code="BALE2",
        facility_id=facility_id,
        resin_id=resin_id,
        received_on="2026-03-02",
        gross_kg=100,
        contamination_bp=800,
    )
    sampled_bale = sampled["bale"]
    assert isinstance(sampled_bale, dict)
    bale_id = sampled_bale["id"]
    assert isinstance(bale_id, int)
    record_contamination_sample(
        store,
        registry,
        code="SMP1",
        facility_id=facility_id,
        bale_id=bale_id,
        sampled_on="2026-03-03",
        sample_grams=1000,
        contaminant_grams=80,
    )
    receive_plastic_bale(
        store,
        registry,
        code="BALE9",
        facility_id=facility_id,
        resin_id=resin_id,
        received_on="2026-03-02",
        gross_kg=500,
        contamination_bp=2000,
    )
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
    shipment = planned["shipment"]
    assert isinstance(shipment, dict)
    shipment_id = shipment["id"]
    assert isinstance(shipment_id, int)
    dispatch_plastic_shipment(store, registry, shipment_id)
    return facility_id, resin_id


def test_bale_reports_by_resin_grade_and_status(store: Store, registry: SpecRegistry) -> None:
    facility_id, _resin_id = _seed_chain(store, registry)
    by_resin = bales_by_resin(store, registry, facility_id=facility_id)
    assert len(by_resin) == 1
    row = by_resin[0]
    assert row["code"] == "PET-A"
    assert row["resin_code"] == "pet"
    assert row["bales"] == 3
    assert row["gross_kg"] == 1600
    assert row["net_kg"] == 1412
    assert row["total_cents"] == 31878
    assert row["rejected_bales"] == 1
    assert row["rejected_kg"] == 500
    assert row["net_share_bp"] == 8825
    by_grade = {str(item["bale_grade"]): item for item in bales_by_grade(store, registry)}
    assert by_grade["standard"]["bales"] == 2
    assert by_grade["standard"]["net_kg"] == 1012
    assert by_grade["reject"]["bales"] == 1
    assert by_grade["reject"]["net_kg"] == 400
    by_status = {str(item["status"]): item for item in bale_status_totals(store)}
    assert by_status["processed"]["bales"] == 1
    assert by_status["processed"]["gross_kg"] == 1000
    assert by_status["graded"]["bales"] == 1
    assert by_status["graded"]["net_kg"] == 92
    assert by_status["rejected"]["bales"] == 1
    assert by_status["rejected"]["net_kg"] == 400


def test_sample_wash_flake_and_extrusion_reports(store: Store, registry: SpecRegistry) -> None:
    facility_id, _resin_id = _seed_chain(store, registry)
    verdicts = samples_by_verdict(store, registry)
    assert len(verdicts) == 1
    assert verdicts[0]["verdict"] == "pass"
    assert verdicts[0]["samples"] == 1
    assert verdicts[0]["sample_grams"] == 1000
    assert verdicts[0]["contaminant_grams"] == 80
    assert verdicts[0]["contamination_bp"] == 800
    wash = wash_totals(store, registry, facility_id=facility_id)
    assert wash["runs"] == 1
    assert wash["input_kg"] == 900
    assert wash["washed_kg"] == 810
    assert wash["loss_kg"] == 90
    assert wash["loss_bp"] == 1000
    assert wash["yield_bp"] == 9000
    assert wash["throughput_kg_per_hour"] == 300
    flake = flake_summary(store, registry)
    assert flake["live_batches"] == 1
    assert flake["live_flake_kg"] == 700
    assert flake["live_yield_bp"] == 8641
    assert flake["live_total_cents"] == 38500
    extrusion = extrusion_totals(store, registry, facility_id=facility_id)
    assert extrusion["runs"] == 1
    assert extrusion["input_kg"] == 700
    assert extrusion["pellet_kg"] == 630
    assert extrusion["scrap_kg"] == 70
    assert extrusion["yield_bp"] == 9000
    assert extrusion["throughput_kg_per_hour"] == 200
