"""Glass lot receiving and colour sorting operations."""

import pytest

from glass_seed import seed_base
from sortmark.errors import ConflictError, ValidationError
from sortmark.glass_ops import receive_cullet_lot
from sortmark.records import create_record, row_int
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
