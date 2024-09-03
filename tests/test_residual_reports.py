"""Residual reports: SQL aggregates with exact values."""

from sortmark.records import row_int
from sortmark.residual import (
    accept_disposal_load,
    dispatch_disposal_load,
    reject_disposal_load,
)
from sortmark.residual_reports import (
    cell_standings,
    disposal_by_contractor,
    disposal_by_stream,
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
