"""Shared timber seed records for logic, report and CLI tests."""

from typing import cast

from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber_ops import receive_timber_lot, run_chip, start_chip_batch


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_source(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "timber-source",
        {
            "code": "DEMO",
            "facility_id": facility_id,
            "label": "Demolition softwood",
            "source_kind": "demolition",
            "max_grade_band": "painted",
            "moisture_limit_bp": 3500,
            "target_moisture_bp": 2000,
            "contamination_limit_bp": 500,
            "base_price_cents_per_tonne": 9000,
            "mulch_price_cents_per_tonne": 16000,
            "energy_cents_per_gj": 600,
        },
    )


def seed_base(store: Store, registry: SpecRegistry) -> tuple[int, int]:
    """Facility and demolition source ids for logic tests."""
    facility_id = seed_facility(store, registry)
    source = seed_source(store, registry, facility_id)
    return facility_id, row_int(source, "id")


def seed_lot(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    source_id: int,
    *,
    code: str = "LOT-1",
    gross_g: int = 20500000,
    tare_g: int = 500000,
    moisture_bp: int = 2000,
    contamination_bp: int = 100,
    paint_bp: int = 0,
    treatment_bp: int = 0,
) -> dict[str, object]:
    result = receive_timber_lot(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        source_id=source_id,
        supplier="City Demolition",
        received_on="2026-02-01",
        gross_g=gross_g,
        tare_g=tare_g,
        moisture_bp=moisture_bp,
        contamination_bp=contamination_bp,
        paint_bp=paint_bp,
        treatment_bp=treatment_bp,
    )
    return cast(dict[str, object], result["lot"])


def seed_stock_lots(
    store: Store, registry: SpecRegistry, facility_id: int, source_id: int
) -> tuple[dict[str, object], dict[str, object]]:
    """Lot chipped and screened into stocked chip and mulch lots."""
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
    )
    chip_lot = cast(dict[str, object], result["chip_lot"])
    mulch_lot = cast(dict[str, object], result["mulch_lot"])
    return chip_lot, mulch_lot
