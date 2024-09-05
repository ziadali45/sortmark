"""Residual reports: SQL aggregates with exact values."""

from sortmark.records import create_record, row_int
from sortmark.residual import (
    accept_disposal_load,
    dispatch_disposal_load,
    issue_diversion_credit,
    redeem_diversion_credit,
    reject_disposal_load,
)
from sortmark.residual_reports import (
    cell_standings,
    credit_summary,
    disposal_by_contractor,
    disposal_by_stream,
    flare_summary,
    leachate_summary,
    load_status_counts,
    monthly_disposal,
    outstanding_credits,
    residual_report,
    target_standings,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_residual_specs import seed_base


def seed_loads(store: Store, registry: SpecRegistry, base: tuple[int, int, int, int]) -> None:
    """Two accepted loads and one rejected, across two months."""
    facility_id, stream_id, contractor_id, cell_id = base
    first = dispatch_disposal_load(
        store,
        registry,
        code="LOAD-1",
        facility_id=facility_id,
        stream_id=stream_id,
        contractor_id=contractor_id,
        dispatched_on="2026-02-03",
        net_kg=12500,
        contamination_bp=1600,
        cell_id=cell_id,
    )["load"]
    second = dispatch_disposal_load(
        store,
        registry,
        code="LOAD-2",
        facility_id=facility_id,
        stream_id=stream_id,
        contractor_id=contractor_id,
        dispatched_on="2026-03-02",
        net_kg=10000,
        contamination_bp=500,
        cell_id=cell_id,
    )["load"]
    third = dispatch_disposal_load(
        store,
        registry,
        code="LOAD-3",
        facility_id=facility_id,
        stream_id=stream_id,
        contractor_id=contractor_id,
        dispatched_on="2026-03-09",
        net_kg=4000,
        contamination_bp=500,
        cell_id=cell_id,
    )["load"]
    for load in (first, second):
        assert isinstance(load, dict)
        accept_disposal_load(store, registry, row_int(load, "id"))
    assert isinstance(third, dict)
    reject_disposal_load(store, registry, row_int(third, "id"))


def test_cell_standings_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_loads(store, registry, base)
    rows = cell_standings(store, registry)
    assert len(rows) == 1
    assert rows[0]["code"] == "CELL-1"
    assert rows[0]["filled_kg"] == 22500
    assert rows[0]["remaining_kg"] == 77500
    assert rows[0]["fill_bp"] == 2250
    assert rows[0]["standing"] == "filling"
    assert rows[0]["status"] == "filling"


def test_disposal_by_contractor_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_loads(store, registry, base)
    rows = disposal_by_contractor(store, registry)
    assert len(rows) == 1
    assert rows[0]["code"] == "CON-1"
    assert rows[0]["loads"] == 2
    assert rows[0]["net_kg"] == 22500
    assert rows[0]["gate_fee_cents"] == 94500
    assert rows[0]["haul_cents"] == 40500
    assert rows[0]["tax_cents"] == 216000
    assert rows[0]["surcharge_cents"] == 3150
    assert rows[0]["total_cents"] == 354150
    assert rows[0]["avg_contamination_bp"] == 1050
    filtered = disposal_by_contractor(store, registry, facility_id=9999)
    assert filtered[0]["loads"] == 0
    assert filtered[0]["total_cents"] == 0


def test_disposal_by_stream_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_loads(store, registry, base)
    rows = disposal_by_stream(store, registry)
    assert len(rows) == 1
    assert rows[0]["code"] == "STR-1"
    assert rows[0]["kind"] == "rejects"
    assert rows[0]["loads"] == 2
    assert rows[0]["net_kg"] == 22500
    assert rows[0]["tax_cents"] == 216000
    assert rows[0]["surcharge_cents"] == 3150
    assert rows[0]["total_cents"] == 354150
    assert rows[0]["avg_contamination_bp"] == 1050
    assert rows[0]["over_limit_loads"] == 1


def test_monthly_disposal_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_loads(store, registry, base)
    rows = monthly_disposal(store, registry)
    assert [row["month"] for row in rows] == ["2026-02", "2026-03"]
    assert rows[0]["loads"] == 1
    assert rows[0]["net_kg"] == 12500
    assert rows[0]["tax_cents"] == 120000
    assert rows[0]["total_cents"] == 198150
    assert rows[0]["cost_cents_per_tonne"] == 15852
    assert rows[1]["net_kg"] == 10000
    assert rows[1]["total_cents"] == 156000
    assert rows[1]["cost_cents_per_tonne"] == 15600
    assert monthly_disposal(store, registry, facility_id=9999) == []


def test_load_status_counts_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_loads(store, registry, base)
    rows = load_status_counts(store, registry)
    assert [(row["status"], row["loads"], row["net_kg"]) for row in rows] == [
        ("accepted", 2, 22500),
        ("rejected", 1, 4000),
    ]
    assert rows[0]["total_cents"] == 354150
    assert rows[1]["total_cents"] == 62400


def seed_credits(store: Store, registry: SpecRegistry, base: tuple[int, int, int, int]) -> None:
    first = issue_diversion_credit(
        store,
        registry,
        code="CR-1",
        facility_id=base[0],
        scheme="diversion-plus",
        credited_on="2026-02-01",
        diverted_kg=25000,
        rate_cents_per_tonne=3200,
        bonus_bp=500,
        expires_on="2026-12-31",
        stream_id=base[1],
    )["credit"]
    issue_diversion_credit(
        store,
        registry,
        code="CR-2",
        facility_id=base[0],
        scheme="diversion-plus",
        credited_on="2026-02-15",
        diverted_kg=10000,
        rate_cents_per_tonne=3200,
        expires_on="2026-06-30",
        stream_id=base[1],
    )
    assert isinstance(first, dict)
    redeem_diversion_credit(store, registry, row_int(first, "id"), redeemed_on="2026-03-01")


def test_credit_summary_and_outstanding_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_credits(store, registry, base)
    rows = credit_summary(store, registry)
    assert [(row["status"], row["credits"], row["value_cents"]) for row in rows] == [
        ("issued", 1, 32000),
        ("redeemed", 1, 84000),
    ]
    assert rows[0]["diverted_kg"] == 10000
    assert rows[0]["earliest_expiry"] == "2026-06-30"
    outstanding = outstanding_credits(store, registry, on_date="2026-07-01")
    assert len(outstanding) == 1
    assert outstanding[0]["code"] == "CR-2"
    assert outstanding[0]["value_cents"] == 32000
    assert outstanding[0]["standing"] == "overdue"
    live = outstanding_credits(store, registry, on_date="2026-06-01")
    assert live[0]["standing"] == "live"


def seed_samples(store: Store, registry: SpecRegistry, base: tuple[int, int, int, int]) -> None:
    """One pass, one marginal and one fail of each verdict kind."""
    leachate = ((72, 100, 500), (72, 450, 500), (72, 501, 500))
    for index, (ph_x10, ammonia, cod) in enumerate(leachate, start=1):
        create_record(
            store,
            registry,
            "leachate-sample",
            {
                "code": f"LEA-{index}",
                "facility_id": base[0],
                "cell_id": base[3],
                "sampled_on": "2026-02-10",
                "sampler": "Ruth",
                "ph_x10": ph_x10,
                "ammonia_mg_l_x10": ammonia,
                "cod_mg_l": cod,
            },
        )
    flare = ((5000, 1000, 1400), (5000, 900, 1400), (5000, 800, 1400))
    for index, (methane_bp, temp_c, uptime) in enumerate(flare, start=1):
        create_record(
            store,
            registry,
            "gas-flare-reading",
            {
                "code": f"FLR-{index}",
                "facility_id": base[0],
                "cell_id": base[3],
                "read_on": "2026-02-10",
                "operator": "Sam",
                "methane_bp": methane_bp,
                "flow_m3_per_hour": 240,
                "flare_temp_c": temp_c,
                "uptime_minutes": uptime,
            },
        )


def test_leachate_and_flare_summaries_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_samples(store, registry, base)
    assert leachate_summary(store, registry) == {
        "samples": 3,
        "pass": 1,
        "marginal": 1,
        "fail": 1,
    }
    assert flare_summary(store, registry) == {
        "readings": 3,
        "pass": 1,
        "marginal": 1,
        "fail": 1,
        "avg_methane_bp": 5000,
        "avg_uptime_minutes": 1400,
    }


def test_target_standings_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    create_record(
        store,
        registry,
        "diversion-target",
        {
            "code": "TGT-1",
            "facility_id": base[0],
            "period_start": "2026-02-01",
            "period_days": 28,
            "target_bp": 7000,
            "inbound_kg": 100000,
            "diverted_kg": 65000,
        },
    )
    rows = target_standings(store, registry)
    assert len(rows) == 1
    assert rows[0]["diversion_bp"] == 6500
    assert rows[0]["gap_bp"] == -500
    assert rows[0]["status"] == "active"


def test_combined_residual_report_exact(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    seed_loads(store, registry, base)
    seed_credits(store, registry, base)
    seed_samples(store, registry, base)
    report = residual_report(store, registry, on_date="2026-03-15")
    assert report["on_date"] == "2026-03-15"
    assert report["accepted_kg"] == 22500
    assert report["accepted_total_cents"] == 354150
    assert report["accepted_tax_cents"] == 216000
    assert report["outstanding_credit_cents"] == 32000
    assert report["remaining_capacity_kg"] == 77500
    leachate = report["leachate"]
    assert isinstance(leachate, dict)
    assert leachate["fail"] == 1
    cells = report["cells"]
    assert isinstance(cells, list)
    assert len(cells) == 1
