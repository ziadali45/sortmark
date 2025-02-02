"""Metals operations: lot gate, separation, trading, targets."""

import pytest

from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.metals import accept_metal_lot, record_eddy_run, record_magnet_run
from sortmark.metals_trading import (
    activate_metal_grade,
    advance_metal_bale,
    bale_metal,
    close_metal_target,
    complete_shear_order,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_lot(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "LOT-1",
    moisture_bp: int = 400,
    contamination_bp: int = 200,
    price_cents_per_kg: int = 20,
) -> dict[str, object]:
    source = create_record(
        store,
        registry,
        "metal-source",
        {
            "code": f"SRC-{code}",
            "facility_id": facility_id,
            "label": "Demolition contractor",
            "kind": "demolition",
            "contracted_kg_per_month": 120000,
            "expected_ferrous_bp": 6200,
        },
    )
    return create_record(
        store,
        registry,
        "metal-lot",
        {
            "code": code,
            "facility_id": facility_id,
            "metal_source_id": row_int(source, "id"),
            "label": "Structural steel",
            "metal_type": "steel",
            "received_on": "2026-03-02",
            "gross_kg": 10000,
            "moisture_bp": moisture_bp,
            "contamination_bp": contamination_bp,
            "ferrous_bp": 6200,
            "price_cents_per_kg": price_cents_per_kg,
        },
    )


def test_accept_metal_lot_prices_and_splits(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    lot = seed_lot(store, registry, facility_id)
    result = accept_metal_lot(store, registry, row_int(lot, "id"))
    assert result["verdict"] == "accept"
    assert result["payable_kg"] == 9400
    assert result["ferrous_kg"] == 6200
    assert result["nonferrous_kg"] == 3800
    assert result["total_cents"] == 188000
    stored = get_record(store, registry, "metal-lot", row_int(lot, "id"))
    assert stored["status"] == "accepted"
    assert row_int(stored, "total_cents") == 188000
    with pytest.raises(ConflictError):
        accept_metal_lot(store, registry, row_int(lot, "id"))


def test_accept_metal_lot_quarantine_reject_and_base_price(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    dirty = seed_lot(store, registry, facility_id, code="LOT-Q", contamination_bp=400)
    result = accept_metal_lot(store, registry, row_int(dirty, "id"))
    assert result["verdict"] == "quarantine"
    assert result["total_cents"] == 184000
    again = accept_metal_lot(store, registry, row_int(dirty, "id"))
    assert again["verdict"] == "quarantine"
    rejected = seed_lot(store, registry, facility_id, code="LOT-R", contamination_bp=900)
    refused = accept_metal_lot(store, registry, row_int(rejected, "id"))
    assert refused["verdict"] == "reject"
    assert refused["payable_kg"] == 8700
    unpriced = seed_lot(store, registry, facility_id, code="LOT-B", price_cents_per_kg=0)
    priced = accept_metal_lot(store, registry, row_int(unpriced, "id"))
    assert priced["total_cents"] == 169200
    stored = get_record(store, registry, "metal-lot", row_int(unpriced, "id"))
    assert row_int(stored, "price_cents_per_kg") == 18


def test_magnet_run_recovers_ferrous_and_separates_lot(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    lot = seed_lot(store, registry, facility_id)
    lot_id = row_int(lot, "id")
    with pytest.raises(ConflictError):
        record_magnet_run(
            store,
            registry,
            lot_id,
            code="MAG-0",
            run_on="2026-03-03",
            operator="Jo",
            input_kg=10000,
            ferrous_kg=5700,
            nonferrous_kg=3800,
        )
    accept_metal_lot(store, registry, lot_id)
    with pytest.raises(ValidationError):
        record_magnet_run(
            store,
            registry,
            lot_id,
            code="MAG-X",
            run_on="2026-03-03",
            operator="Jo",
            input_kg=10000,
            ferrous_kg=7000,
            nonferrous_kg=4000,
        )
    result = record_magnet_run(
        store,
        registry,
        lot_id,
        code="MAG-1",
        run_on="2026-03-03",
        operator="Jo",
        input_kg=10000,
        ferrous_kg=5700,
        nonferrous_kg=3800,
        reject_kg=300,
        magnet_strength_mt=120,
    )
    assert result["expected_ferrous_kg"] == 6200
    assert result["recovery_bp"] == 9193
    assert result["recovery_verdict"] == "excellent"
    assert result["ferrous_share_bp"] == 6000
    assert result["loss_kg"] == 200
    assert get_record(store, registry, "metal-lot", lot_id)["status"] == "separated"


def test_eddy_run_recovers_nonferrous_and_processes_lot(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    lot_id = row_int(seed_lot(store, registry, facility_id), "id")
    accept_metal_lot(store, registry, lot_id)
    record_magnet_run(
        store,
        registry,
        lot_id,
        code="MAG-1",
        run_on="2026-03-03",
        operator="Jo",
        input_kg=10000,
        ferrous_kg=5700,
        nonferrous_kg=3800,
        reject_kg=300,
    )
    result = record_eddy_run(
        store,
        registry,
        lot_id,
        code="EDDY-1",
        run_on="2026-03-03",
        operator="Jo",
        input_kg=3800,
        recovered_kg=3200,
        residue_kg=400,
        reject_kg=100,
        rotor_hz=50,
    )
    assert result["recovery_bp"] == 8421
    assert result["recovery_verdict"] == "good"
    assert result["residue_bp"] == 1052
    assert result["loss_kg"] == 100
    assert get_record(store, registry, "metal-lot", lot_id)["status"] == "processed"
    with pytest.raises(ConflictError):
        record_eddy_run(
            store,
            registry,
            lot_id,
            code="EDDY-2",
            run_on="2026-03-04",
            operator="Jo",
            input_kg=100,
            recovered_kg=90,
            residue_kg=10,
        )


def seed_grade(
    store: Store, registry: SpecRegistry, facility_id: int, *, price: int = 0
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "metal-grade",
        {
            "code": "GR-CU-WIRE",
            "facility_id": facility_id,
            "label": "Copper wire",
            "metal_type": "copper",
            "grade": "wire",
            "price_cents_per_kg": price,
            "max_contamination_bp": 200,
            "max_moisture_bp": 500,
        },
    )


def test_activate_metal_grade_prices_from_band(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    grade = seed_grade(store, registry, facility_id)
    result = activate_metal_grade(store, registry, row_int(grade, "id"))
    assert result["price_cents_per_kg"] == 775
    stored = get_record(store, registry, "metal-grade", row_int(grade, "id"))
    assert stored["status"] == "active"
    assert row_int(stored, "price_cents_per_kg") == 775
    with pytest.raises(ConflictError):
        activate_metal_grade(store, registry, row_int(grade, "id"))


def test_complete_shear_order_reports_yield(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    order = create_record(
        store,
        registry,
        "shear-order",
        {
            "code": "SH-1",
            "facility_id": facility_id,
            "label": "Shear beams",
            "ordered_on": "2026-03-04",
            "due_on": "2026-03-06",
            "input_kg": 10000,
            "target_length_mm": 1500,
        },
    )
    with pytest.raises(ValidationError):
        complete_shear_order(store, registry, row_int(order, "id"), output_kg=9000, scrap_kg=2000)
    result = complete_shear_order(
        store, registry, row_int(order, "id"), output_kg=8500, scrap_kg=1200
    )
    assert result["yield_bp"] == 8500
    assert result["scrap_bp"] == 1200
    assert result["loss_kg"] == 300
    stored = get_record(store, registry, "shear-order", row_int(order, "id"))
    assert stored["status"] == "completed"
    assert row_int(stored, "output_kg") == 8500
    with pytest.raises(ConflictError):
        complete_shear_order(store, registry, row_int(order, "id"), output_kg=1)


def test_bale_metal_prices_density_and_advances(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    grade = seed_grade(store, registry, facility_id)
    with pytest.raises(ConflictError):
        bale_metal(
            store,
            registry,
            code="MB-DRAFT",
            facility_id=facility_id,
            label="Draft grade bale",
            metal_type="copper",
            baled_on="2026-03-05",
            kg=800,
            length_mm=1200,
            width_mm=800,
            height_mm=800,
            metal_grade_id=row_int(grade, "id"),
        )
    activate_metal_grade(store, registry, row_int(grade, "id"))
    result = bale_metal(
        store,
        registry,
        code="MB-1",
        facility_id=facility_id,
        label="Copper bale",
        metal_type="copper",
        baled_on="2026-03-05",
        kg=800,
        length_mm=1200,
        width_mm=800,
        height_mm=800,
        metal_grade_id=row_int(grade, "id"),
    )
    assert result["density_kg_per_m3"] == 1042
    assert result["density_verdict"] == "dense"
    bale = result["bale"]
    assert isinstance(bale, dict)
    assert row_int(bale, "total_cents") == 620000
    assert row_int(bale, "price_cents_per_kg") == 775
    bale_id = row_int(bale, "id")
    reserved = advance_metal_bale(store, registry, bale_id, to_status="reserved")
    assert reserved["from_status"] == "stored"
    shipped = advance_metal_bale(store, registry, bale_id, to_status="shipped")
    assert shipped["to_status"] == "shipped"
    with pytest.raises(TransitionError):
        advance_metal_bale(store, registry, bale_id, to_status="stored")
    with pytest.raises(ValidationError):
        bale_metal(
            store,
            registry,
            code="MB-LIGHT",
            facility_id=facility_id,
            label="Feather bale",
            metal_type="aluminium",
            baled_on="2026-03-05",
            kg=100,
            length_mm=1200,
            width_mm=800,
            height_mm=800,
        )


def seed_target(
    store: Store, registry: SpecRegistry, facility_id: int, *, code: str, actual_kg: int = 0
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "metal-target",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "March steel",
            "metal_type": "steel",
            "period_start": "2026-03-01",
            "period_end": "2026-03-31",
            "target_kg": 10000,
            "actual_kg": actual_kg,
            "target_recovery_bp": 8500,
        },
    )


def test_close_metal_target_met_and_missed(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    missed = seed_target(store, registry, facility_id, code="MT-MISS")
    result = close_metal_target(store, registry, row_int(missed, "id"), actual_kg=8500)
    assert result["verdict"] == "missed"
    assert result["attainment_bp"] == 8500
    assert result["shortfall_kg"] == 1500
    stored = get_record(store, registry, "metal-target", row_int(missed, "id"))
    assert stored["status"] == "missed"
    assert row_int(stored, "actual_kg") == 8500
    with pytest.raises(ConflictError):
        close_metal_target(store, registry, row_int(missed, "id"))
    met = seed_target(store, registry, facility_id, code="MT-MET", actual_kg=12000)
    closed = close_metal_target(store, registry, row_int(met, "id"))
    assert closed["verdict"] == "met"
    assert closed["attainment_bp"] == 12000
    assert closed["shortfall_kg"] == 0
