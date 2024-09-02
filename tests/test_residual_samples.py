"""Leachate, flare, diversion target and cell capping operations."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record
from sortmark.residual import record_gas_flare_reading, record_leachate_sample
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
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
