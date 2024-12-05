"""Glass contamination checks and furnace feed operations."""

import pytest

from glass_seed import seed_base
from sortmark.errors import ValidationError
from sortmark.glass_ops import feed_furnace_batch, receive_cullet_lot, record_cullet_check
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record


def accepted_lot(
    store: Store, registry: SpecRegistry, facility_id: int, source_id: int
) -> dict[str, object]:
    result = receive_cullet_lot(
        store,
        registry,
        code="LOT-1",
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-02-01",
        net_kg=20000,
        clear_bp=7000,
        green_bp=2000,
        amber_bp=800,
        other_bp=200,
        contamination_bp=300,
    )
    lot = result["lot"]
    assert isinstance(lot, dict)
    return lot


def test_check_pass_keeps_lot_accepted(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, _ = seed_base(store, registry)
    lot = accepted_lot(store, registry, facility_id, source_id)
    result = record_cullet_check(
        store,
        registry,
        code="CHK-1",
        facility_id=facility_id,
        checked_on="2026-02-02",
        checker="amy",
        grade="flint",
        ceramic_bp=5,
        metal_bp=2,
        organic_bp=50,
        moisture_bp=100,
        lot_id=row_int(lot, "id"),
    )
    assert result["verdict"] == "pass"
    assert result["total_bp"] == 57
    assert result["lot_status"] == "accepted"
    check = result["check"]
    assert isinstance(check, dict)
    assert check["status"] == "recorded"


def test_failing_check_rejects_accepted_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, _ = seed_base(store, registry)
    lot = accepted_lot(store, registry, facility_id, source_id)
    result = record_cullet_check(
        store,
        registry,
        code="CHK-1",
        facility_id=facility_id,
        checked_on="2026-02-02",
        checker="amy",
        grade="flint",
        ceramic_bp=11,
        metal_bp=2,
        organic_bp=50,
        lot_id=row_int(lot, "id"),
    )
    assert result["verdict"] == "fail"
    assert result["total_bp"] == 63
    assert result["lot_status"] == "rejected"
    stored = get_record(store, registry, "cullet-lot", row_int(lot, "id"))
    assert stored["status"] == "rejected"


def test_check_needs_lot_or_bunker(store: Store, registry: SpecRegistry) -> None:
    facility_id, _, bunker_id = seed_base(store, registry)
    with pytest.raises(ValidationError):
        record_cullet_check(
            store,
            registry,
            code="CHK-X",
            facility_id=facility_id,
            checked_on="2026-02-02",
            checker="amy",
            grade="flint",
            ceramic_bp=5,
            metal_bp=2,
            organic_bp=50,
        )
    result = record_cullet_check(
        store,
        registry,
        code="CHK-B",
        facility_id=facility_id,
        checked_on="2026-02-02",
        checker="amy",
        grade="mixed_melt",
        ceramic_bp=50,
        metal_bp=10,
        organic_bp=100,
        bunker_id=bunker_id,
    )
    assert result["verdict"] == "pass"
    assert result["total_bp"] == 160
    assert result["lot_status"] == ""


def test_feed_draws_stock_and_reports_displacement(store: Store, registry: SpecRegistry) -> None:
    facility_id, _, bunker_id = seed_base(store, registry)
    update_record(store, registry, "cullet-bunker", bunker_id, {"stock_kg": 17000})
    result = feed_furnace_batch(
        store,
        registry,
        code="FEED-1",
        facility_id=facility_id,
        bunker_id=bunker_id,
        fed_on="2026-02-03",
        grade="flint",
        net_kg=6000,
        cullet_share_bp=6000,
    )
    assert result["batch_total_kg"] == 10000
    assert result["virgin_displaced_kg"] == 3600
    batch = result["batch"]
    assert isinstance(batch, dict)
    assert batch["status"] == "fed"
    bunker = result["bunker"]
    assert isinstance(bunker, dict)
    assert bunker["stock_kg"] == 11000
