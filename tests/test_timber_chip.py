"""Chip batch start, void and screening run operations."""

from typing import cast

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber_ops import run_chip, start_chip_batch, void_chip_batch
from timber_seed import seed_base, seed_lot, seed_stock_lots


def test_start_and_run_chip_exact_yields(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    chip_lot, mulch_lot = seed_stock_lots(store, registry, facility_id, source_id)
    assert chip_lot["status"] == "available"
    assert chip_lot["stock_g"] == 14000000
    assert chip_lot["dry_g"] == 11200000
    assert chip_lot["ash_bp"] == 200
    assert mulch_lot["stock_g"] == 4000000
    assert mulch_lot["dry_g"] == 3200000
    assert mulch_lot["colour"] == "natural"
    batch = get_record(store, registry, "chip-batch", 1)
    assert batch["status"] == "completed"
    assert batch["input_g"] == 20000000
    assert batch["input_dry_g"] == 16000000
    lot = get_record(store, registry, "timber-lot", 1)
    assert lot["status"] == "chipped"


def test_run_chip_reports_yields(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    lot = seed_lot(store, registry, facility_id, source_id)
    started = start_chip_batch(
        store,
        registry,
        code="CHIP-1",
        facility_id=facility_id,
        lot_id=row_int(lot, "id"),
        chipped_on="2026-02-02",
        operator="ruth",
        screen_mm=50,
    )
    batch = cast(dict[str, object], started["batch"])
    assert cast(dict[str, object], started["lot"])["status"] == "chipped"
    result = run_chip(
        store,
        registry,
        facility_id=facility_id,
        chip_batch_id=row_int(batch, "id"),
        run_on="2026-02-03",
        chip_lot_code="CHIPLOT-1",
        mulch_lot_code="MULCH-1",
        chip_g=14000000,
        mulch_g=4000000,
        fines_g=1000000,
        loss_g=1000000,
        moisture_bp=2000,
        ash_bp=200,
        colour="brown",
    )
    assert result["chip_yield_bp"] == 7000
    assert result["mulch_yield_bp"] == 2000
    assert result["loss_bp"] == 1000
    assert cast(dict[str, object], result["mulch_lot"])["colour"] == "brown"
    with pytest.raises(ConflictError):
        run_chip(
            store,
            registry,
            facility_id=facility_id,
            chip_batch_id=row_int(batch, "id"),
            run_on="2026-02-04",
            chip_lot_code="CHIPLOT-2",
            mulch_lot_code="MULCH-2",
            chip_g=14000000,
            mulch_g=4000000,
            fines_g=1000000,
            loss_g=1000000,
        )


def test_void_chip_batch_returns_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    lot = seed_lot(store, registry, facility_id, source_id)
    started = start_chip_batch(
        store,
        registry,
        code="CHIP-1",
        facility_id=facility_id,
        lot_id=row_int(lot, "id"),
        chipped_on="2026-02-02",
        operator="ruth",
    )
    batch = cast(dict[str, object], started["batch"])
    voided = void_chip_batch(store, registry, row_int(batch, "id"))
    assert cast(dict[str, object], voided["batch"])["status"] == "void"
    assert cast(dict[str, object], voided["lot"])["status"] == "accepted"
    with pytest.raises(ConflictError):
        void_chip_batch(store, registry, row_int(batch, "id"))
    restarted = start_chip_batch(
        store,
        registry,
        code="CHIP-2",
        facility_id=facility_id,
        lot_id=row_int(lot, "id"),
        chipped_on="2026-02-03",
        operator="ruth",
    )
    assert cast(dict[str, object], restarted["batch"])["status"] == "chipping"
