"""Disposal load operations: dispatch, accept, reject, void."""

import pytest

from sortmark.errors import ConflictError
from sortmark.records import get_record, list_records, row_int
from sortmark.residual import (
    accept_disposal_load,
    dispatch_disposal_load,
    reject_disposal_load,
    void_disposal_load,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_residual_specs import seed_base


def dispatch(
    store: Store,
    registry: SpecRegistry,
    base: tuple[int, int, int, int],
    code: str = "LOAD-1",
    net_kg: int = 12500,
    contamination_bp: int = 1600,
) -> dict[str, object]:
    facility_id, stream_id, contractor_id, cell_id = base
    return dispatch_disposal_load(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        stream_id=stream_id,
        contractor_id=contractor_id,
        dispatched_on="2026-02-03",
        net_kg=net_kg,
        contamination_bp=contamination_bp,
        cell_id=cell_id,
    )


def test_dispatch_prices_load_exactly(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    result = dispatch(store, registry, base)
    assert result["price"] == {
        "gate_fee_cents": 52500,
        "haul_cents": 22500,
        "tax_cents": 120000,
        "surcharge_cents": 3150,
        "total_cents": 198150,
    }
    load = result["load"]
    assert isinstance(load, dict)
    assert load["status"] == "dispatched"
    assert load["total_cents"] == 198150
    cell = get_record(store, registry, "landfill-cell", base[3])
    assert cell["filled_kg"] == 0
    assert cell["status"] == "open"


def test_accept_fills_cell_and_moves_to_filling(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    load = dispatch(store, registry, base)["load"]
    assert isinstance(load, dict)
    result = accept_disposal_load(store, registry, row_int(load, "id"))
    accepted = result["load"]
    cell = result["cell"]
    assert isinstance(accepted, dict)
    assert isinstance(cell, dict)
    assert accepted["status"] == "accepted"
    assert cell["filled_kg"] == 12500
    assert cell["status"] == "filling"
    with pytest.raises(ConflictError):
        accept_disposal_load(store, registry, row_int(load, "id"))


def test_reject_never_fills_cell(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    load = dispatch(store, registry, base)["load"]
    assert isinstance(load, dict)
    result = reject_disposal_load(store, registry, row_int(load, "id"))
    rejected = result["load"]
    assert isinstance(rejected, dict)
    assert rejected["status"] == "rejected"
    cell = get_record(store, registry, "landfill-cell", base[3])
    assert cell["filled_kg"] == 0
    with pytest.raises(ConflictError):
        reject_disposal_load(store, registry, row_int(load, "id"))


def test_void_accepted_load_returns_cell_weight(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    load = dispatch(store, registry, base)["load"]
    assert isinstance(load, dict)
    load_id = row_int(load, "id")
    accept_disposal_load(store, registry, load_id)
    result = void_disposal_load(store, registry, load_id)
    voided = result["load"]
    cell = result["cell"]
    assert isinstance(voided, dict)
    assert isinstance(cell, dict)
    assert voided["status"] == "void"
    assert cell["filled_kg"] == 0
    with pytest.raises(ConflictError):
        void_disposal_load(store, registry, load_id)


def test_dispatch_refused_for_paused_stream_and_suspended_contractor(
    store: Store, registry: SpecRegistry
) -> None:
    base = seed_base(store, registry)
    transition_record(store, registry, "residual-stream", base[1], "paused")
    with pytest.raises(ConflictError):
        dispatch(store, registry, base)
    transition_record(store, registry, "residual-stream", base[1], "active")
    transition_record(store, registry, "disposal-contractor", base[2], "suspended")
    with pytest.raises(ConflictError):
        dispatch(store, registry, base)
    assert list_records(store, registry, "disposal-load") == []


def test_dispatch_over_cell_capacity_rolls_back(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    with pytest.raises(ConflictError):
        dispatch(store, registry, base, net_kg=100001)
    assert list_records(store, registry, "disposal-load") == []
    cell = get_record(store, registry, "landfill-cell", base[3])
    assert cell["filled_kg"] == 0
    assert cell["status"] == "open"


def test_accept_over_capacity_rolls_back_whole_operation(
    store: Store, registry: SpecRegistry
) -> None:
    base = seed_base(store, registry)
    first = dispatch(store, registry, base, code="LOAD-1", net_kg=60000)["load"]
    second = dispatch(store, registry, base, code="LOAD-2", net_kg=50000)["load"]
    assert isinstance(first, dict)
    assert isinstance(second, dict)
    accept_disposal_load(store, registry, row_int(first, "id"))
    with pytest.raises(ConflictError):
        accept_disposal_load(store, registry, row_int(second, "id"))
    load = get_record(store, registry, "disposal-load", row_int(second, "id"))
    assert load["status"] == "dispatched"
    cell = get_record(store, registry, "landfill-cell", base[3])
    assert cell["filled_kg"] == 60000
    assert cell["status"] == "filling"


def test_dispatch_to_capping_cell_refused(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    transition_record(store, registry, "landfill-cell", base[3], "capping")
    with pytest.raises(ConflictError):
        dispatch(store, registry, base)
    assert list_records(store, registry, "disposal-load") == []
