"""Leachate, flare, diversion target and cell capping operations."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.residual import (
    cap_landfill_cell,
    close_diversion_target,
    record_gas_flare_reading,
    record_leachate_sample,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from test_residual_specs import seed_base


def sample(
    store: Store,
    registry: SpecRegistry,
    base: tuple[int, int, int, int],
    code: str,
    ph_x10: int,
    ammonia_mg_l_x10: int,
    cod_mg_l: int,
) -> dict[str, object]:
    return record_leachate_sample(
        store,
        registry,
        code=code,
        facility_id=base[0],
        cell_id=base[3],
        sampled_on="2026-02-10",
        sampler="Ruth",
        ph_x10=ph_x10,
        ammonia_mg_l_x10=ammonia_mg_l_x10,
        cod_mg_l=cod_mg_l,
    )


def test_passing_leachate_leaves_cell_open(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    result = sample(store, registry, base, "LEA-1", 72, 100, 500)
    assert result["verdict"] == "pass"
    assert result["cell_status"] == "open"
    stored = result["sample"]
    assert isinstance(stored, dict)
    assert stored["status"] == "recorded"
    assert stored["ammonia_mg_l_x10"] == 100


def test_failing_leachate_caps_cell_in_same_transaction(
    store: Store, registry: SpecRegistry
) -> None:
    base = seed_base(store, registry)
    transition_record(store, registry, "landfill-cell", base[3], "filling")
    result = sample(store, registry, base, "LEA-2", 72, 501, 500)
    assert result["verdict"] == "fail"
    assert result["cell_status"] == "capping"
    cell = get_record(store, registry, "landfill-cell", base[3])
    assert cell["status"] == "capping"
    marginal = sample(store, registry, base, "LEA-3", 72, 450, 500)
    assert marginal["verdict"] == "marginal"
    assert marginal["cell_status"] == "capping"


def test_flare_reading_records_verdict(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    result = record_gas_flare_reading(
        store,
        registry,
        code="FLR-1",
        facility_id=base[0],
        cell_id=base[3],
        read_on="2026-02-10",
        operator="Sam",
        methane_bp=5000,
        flow_m3_per_hour=240,
        flare_temp_c=1000,
        uptime_minutes=1400,
    )
    assert result["verdict"] == "pass"
    reading = result["reading"]
    assert isinstance(reading, dict)
    assert reading["methane_bp"] == 5000
    assert reading["status"] == "recorded"
    with pytest.raises(ValidationError):
        record_gas_flare_reading(
            store,
            registry,
            code="FLR-2",
            facility_id=base[0],
            cell_id=base[3],
            read_on="2026-02-10",
            operator="Sam",
            methane_bp=5000,
            flow_m3_per_hour=240,
            flare_temp_c=1000,
            uptime_minutes=1441,
        )


def test_flare_reading_on_closed_cell_refused(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    transition_record(store, registry, "landfill-cell", base[3], "closed")
    with pytest.raises(ConflictError):
        record_gas_flare_reading(
            store,
            registry,
            code="FLR-9",
            facility_id=base[0],
            cell_id=base[3],
            read_on="2026-02-10",
            operator="Sam",
            methane_bp=5000,
            flow_m3_per_hour=240,
            flare_temp_c=1000,
            uptime_minutes=1400,
        )


def seed_target(store: Store, registry: SpecRegistry, facility_id: int, code: str) -> int:
    target = create_record(
        store,
        registry,
        "diversion-target",
        {
            "code": code,
            "facility_id": facility_id,
            "period_start": "2026-02-01",
            "period_days": 28,
            "target_bp": 7000,
        },
    )
    return row_int(target, "id")


def test_close_target_met_at_exact_rate(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    target_id = seed_target(store, registry, base[0], "TGT-1")
    result = close_diversion_target(
        store, registry, target_id, inbound_kg=100000, diverted_kg=70000
    )
    assert result["outcome"] == "met"
    assert result["diversion_bp"] == 7000
    assert result["shortfall_kg"] == 0
    target = result["target"]
    assert isinstance(target, dict)
    assert target["status"] == "met"
    assert target["inbound_kg"] == 100000
    with pytest.raises(ConflictError):
        close_diversion_target(store, registry, target_id, inbound_kg=100000, diverted_kg=70000)


def test_close_target_missed_reports_shortfall(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    target_id = seed_target(store, registry, base[0], "TGT-2")
    result = close_diversion_target(
        store, registry, target_id, inbound_kg=100000, diverted_kg=65000
    )
    assert result["outcome"] == "missed"
    assert result["diversion_bp"] == 6500
    assert result["shortfall_kg"] == 5000
    target = get_record(store, registry, "diversion-target", target_id)
    assert target["status"] == "missed"
    assert target["diverted_kg"] == 65000


def test_cap_cell_reports_final_fill(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    update_record(store, registry, "landfill-cell", base[3], {"filled_kg": 92500})
    result = cap_landfill_cell(store, registry, base[3])
    assert result["fill_bp"] == 9250
    assert result["remaining_kg"] == 7500
    assert result["standing"] == "near_full"
    cell = result["cell"]
    assert isinstance(cell, dict)
    assert cell["status"] == "capping"
    with pytest.raises(ConflictError):
        cap_landfill_cell(store, registry, base[3])
