"""Textile lot receipt and sorting run operations."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.textiles import receive_textile_lot, record_sorting_run, void_sorting_run
from textiles_seed import seed_facility, seed_lot, seed_sorted_lot, seed_source


def receive(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    source_id: int,
    **overrides: object,
) -> dict[str, object]:
    values: dict[str, object] = {
        "code": "LOT9",
        "facility_id": facility_id,
        "source_id": source_id,
        "received_on": "2026-03-02",
        "gross_kg": 2000,
        "contamination_bp": 1000,
        "cotton_bp": 6000,
        "polyester_bp": 2500,
        "wool_bp": 1000,
        "other_bp": 500,
    }
    values.update(overrides)
    return receive_textile_lot(store, registry, **values)  # type: ignore[arg-type]


def test_receive_lot_derives_net_and_fibre(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    result = receive(store, registry, facility_id, source_id)
    assert result["net_kg"] == 1800
    assert result["contamination_kg"] == 200
    assert result["dominant_fibre"] == "cotton"
    assert result["cotton_kg"] == 1080
    assert result["rejected"] is False
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "received"
    assert lot["net_kg"] == 1800


def test_receive_over_limit_lot_is_rejected(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id, contamination_limit_bp=1500)
    result = receive(store, registry, facility_id, source_id, contamination_bp=2000)
    assert result["net_kg"] == 1600
    assert result["rejected"] is True
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "rejected"
    at_limit = receive(store, registry, facility_id, source_id, code="LOT10", contamination_bp=1500)
    assert at_limit["rejected"] is False
    assert at_limit["net_kg"] == 1700


def test_receive_refuses_bad_composition_and_paused_source(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    with pytest.raises(ValidationError):
        receive(store, registry, facility_id, source_id, other_bp=499)
    assert list_records(store, registry, "textile-lot") == []
    paused_id = seed_source(store, registry, facility_id, code="BANK2", pause=True)
    with pytest.raises(ConflictError):
        receive(store, registry, facility_id, paused_id, code="LOT11")
    assert list_records(store, registry, "textile-lot") == []


def test_receive_refuses_source_at_another_facility(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    source_id = seed_source(store, registry, other_id)
    with pytest.raises(ConflictError):
        receive(store, registry, facility_id, source_id)


def test_sorting_run_derives_yield_and_sorts_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    result = record_sorting_run(
        store,
        registry,
        code="RUN1",
        facility_id=facility_id,
        lot_id=lot_id,
        run_on="2026-03-03",
        input_kg=1700,
        reuse_kg=600,
        rag_kg=500,
        fibre_kg=400,
        minutes=240,
    )
    assert result["recovered_kg"] == 1500
    assert result["residue_kg"] == 200
    assert result["yield_bp"] == 8823
    assert result["reuse_share_bp"] == 3529
    assert result["throughput_kg_per_hour"] == 425
    lot = get_record(store, registry, "textile-lot", lot_id)
    assert lot["status"] == "sorted"
    with pytest.raises(ConflictError):
        record_sorting_run(
            store,
            registry,
            code="RUN2",
            facility_id=facility_id,
            lot_id=lot_id,
            run_on="2026-03-04",
            input_kg=100,
            reuse_kg=50,
            rag_kg=25,
            fibre_kg=25,
            minutes=30,
        )


def test_sorting_run_refuses_input_past_net(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    with pytest.raises(ConflictError):
        record_sorting_run(
            store,
            registry,
            code="RUN1",
            facility_id=facility_id,
            lot_id=lot_id,
            run_on="2026-03-03",
            input_kg=1801,
            reuse_kg=600,
            rag_kg=500,
            fibre_kg=400,
            minutes=240,
        )
    assert list_records(store, registry, "sorting-line-run") == []
    lot = get_record(store, registry, "textile-lot", lot_id)
    assert lot["status"] == "received"


def test_void_sorting_run_reopens_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_sorted_lot(store, registry, facility_id, source_id)
    runs = list_records(store, registry, "sorting-line-run")
    assert len(runs) == 1
    run_id = runs[0]["id"]
    assert isinstance(run_id, int)
    result = void_sorting_run(store, registry, run_id)
    assert result["input_kg"] == 1700
    run = get_record(store, registry, "sorting-line-run", run_id)
    assert run["status"] == "void"
    lot = get_record(store, registry, "textile-lot", lot_id)
    assert lot["status"] == "received"
    with pytest.raises(ConflictError):
        void_sorting_run(store, registry, run_id)
