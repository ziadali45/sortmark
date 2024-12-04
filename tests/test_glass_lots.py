"""Glass lot receiving and colour sorting operations."""

import pytest

from glass_seed import seed_base, seed_bunker
from sortmark.errors import ConflictError, ValidationError
from sortmark.glass_ops import receive_cullet_lot, run_colour_sort
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def receive(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    source_id: int,
    *,
    code: str = "LOT-1",
    contamination_bp: int = 300,
) -> dict[str, object]:
    return receive_cullet_lot(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-02-01",
        net_kg=20000,
        clear_bp=7000,
        green_bp=2000,
        amber_bp=800,
        other_bp=200,
        contamination_bp=contamination_bp,
        moisture_bp=250,
    )


def test_receive_accepted_lot_exact_values(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, _ = seed_base(store, registry)
    result = receive(store, registry, facility_id, source_id)
    lot = result["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "accepted"
    assert lot["net_kg"] == 20000
    assert lot["processed_kg"] == 0
    assert result["verdict"] == "accepted"
    assert result["dominant_colour"] == "clear"
    assert result["purchase_cents"] == 24000


def test_receive_marginal_and_rejected_lots(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, _ = seed_base(store, registry)
    marginal = receive(store, registry, facility_id, source_id, code="LOT-M", contamination_bp=450)
    assert marginal["verdict"] == "marginal"
    lot = marginal["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "accepted"
    rejected = receive(store, registry, facility_id, source_id, code="LOT-R", contamination_bp=501)
    assert rejected["verdict"] == "rejected"
    lot = rejected["lot"]
    assert isinstance(lot, dict)
    assert lot["status"] == "rejected"


def test_receive_refuses_bad_mix_and_paused_source(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, _ = seed_base(store, registry)
    with pytest.raises(ValidationError):
        receive_cullet_lot(
            store,
            registry,
            code="LOT-X",
            facility_id=facility_id,
            source_id=source_id,
            received_on="2026-02-01",
            net_kg=20000,
            clear_bp=7000,
            green_bp=2000,
            amber_bp=800,
            other_bp=199,
        )
    transition_record(store, registry, "cullet-source", source_id, "paused")
    with pytest.raises(ConflictError):
        receive(store, registry, facility_id, source_id, code="LOT-Y")


def test_receive_refuses_source_at_another_facility(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, _ = seed_base(store, registry)
    other = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South Plant", "city": "Hull"}
    )
    assert row_int(other, "id") != facility_id
    with pytest.raises(ConflictError):
        receive(store, registry, row_int(other, "id"), source_id)


def sort_run(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    lot_id: int,
    bunker_id: int,
    *,
    code: str = "RUN-1",
    target_colour: str = "clear",
    input_kg: int = 20000,
    accepted_kg: int = 17000,
) -> dict[str, object]:
    return run_colour_sort(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        lot_id=lot_id,
        bunker_id=bunker_id,
        run_on="2026-02-02",
        operator="ruth",
        target_colour=target_colour,
        input_kg=input_kg,
        accepted_kg=accepted_kg,
        reject_kg=input_kg - accepted_kg - 1000,
        fines_kg=1000,
        purity_bp=9850,
    )


def test_sort_full_lot_fills_bunker_and_processes(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, bunker_id = seed_base(store, registry)
    lot = receive(store, registry, facility_id, source_id)["lot"]
    assert isinstance(lot, dict)
    result = sort_run(store, registry, facility_id, row_int(lot, "id"), bunker_id)
    assert result["yield_bp"] == 8500
    assert result["reject_bp"] == 1500
    assert result["purity_standing"] == "furnace_ready"
    run = result["run"]
    assert isinstance(run, dict)
    assert run["status"] == "completed"
    assert run["accepted_kg"] == 17000
    bunker = result["bunker"]
    assert isinstance(bunker, dict)
    assert bunker["stock_kg"] == 17000
    sorted_lot = result["lot"]
    assert isinstance(sorted_lot, dict)
    assert sorted_lot["status"] == "processed"
    assert sorted_lot["processed_kg"] == 20000


def test_sort_partial_lot_stays_accepted(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, bunker_id = seed_base(store, registry)
    lot = receive(store, registry, facility_id, source_id)["lot"]
    assert isinstance(lot, dict)
    result = sort_run(
        store,
        registry,
        facility_id,
        row_int(lot, "id"),
        bunker_id,
        input_kg=8000,
        accepted_kg=6800,
    )
    assert result["yield_bp"] == 8500
    sorted_lot = result["lot"]
    assert isinstance(sorted_lot, dict)
    assert sorted_lot["status"] == "accepted"
    assert sorted_lot["processed_kg"] == 8000
    bunker = get_record(store, registry, "cullet-bunker", bunker_id)
    assert bunker["stock_kg"] == 6800
    with pytest.raises(ConflictError):
        sort_run(
            store,
            registry,
            facility_id,
            row_int(lot, "id"),
            bunker_id,
            code="RUN-2",
            input_kg=12001,
            accepted_kg=10000,
        )


def test_sort_refuses_colour_mismatch_and_overfill(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, bunker_id = seed_base(store, registry)
    lot = receive(store, registry, facility_id, source_id)["lot"]
    assert isinstance(lot, dict)
    lot_id = row_int(lot, "id")
    with pytest.raises(ConflictError):
        sort_run(store, registry, facility_id, lot_id, bunker_id, target_colour="green")
    small = seed_bunker(
        store, registry, facility_id, code="BNK-SM", colour="clear", capacity_kg=10000
    )
    with pytest.raises(ConflictError):
        sort_run(store, registry, facility_id, lot_id, row_int(small, "id"))
    mixed = seed_bunker(store, registry, facility_id, code="BNK-MIX", colour="mixed")
    result = sort_run(
        store, registry, facility_id, lot_id, row_int(mixed, "id"), target_colour="amber"
    )
    bunker = result["bunker"]
    assert isinstance(bunker, dict)
    assert bunker["stock_kg"] == 17000


def test_sort_refuses_rejected_lot_and_bad_balance(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, bunker_id = seed_base(store, registry)
    lot = receive(store, registry, facility_id, source_id, contamination_bp=900)["lot"]
    assert isinstance(lot, dict)
    with pytest.raises(ConflictError):
        sort_run(store, registry, facility_id, row_int(lot, "id"), bunker_id)
    good = receive(store, registry, facility_id, source_id, code="LOT-2")["lot"]
    assert isinstance(good, dict)
    with pytest.raises(ValidationError):
        run_colour_sort(
            store,
            registry,
            code="RUN-X",
            facility_id=facility_id,
            lot_id=row_int(good, "id"),
            bunker_id=bunker_id,
            run_on="2026-02-02",
            operator="ruth",
            target_colour="clear",
            input_kg=20000,
            accepted_kg=17000,
            reject_kg=2000,
            fines_kg=999,
            purity_bp=9850,
        )
