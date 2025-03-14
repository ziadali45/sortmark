"""Shared paper seed records for logic, report and CLI tests."""

from typing import cast

from sortmark.paper_ops import charge_pulper_batch, receive_paper_bale, run_repulp
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_grade(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "paper-grade",
        {
            "code": "OCC",
            "facility_id": facility_id,
            "label": "Old corrugated containers",
            "family": "occ",
            "moisture_limit_bp": 1200,
            "target_moisture_bp": 1000,
            "prohibitives_limit_bp": 100,
            "outthrow_limit_bp": 300,
            "base_price_cents_per_tonne": 12000,
        },
    )


def seed_base(store: Store, registry: SpecRegistry) -> tuple[int, int]:
    """Facility and OCC grade ids for logic tests."""
    facility_id = seed_facility(store, registry)
    grade = seed_grade(store, registry, facility_id)
    return facility_id, row_int(grade, "id")


def seed_bale(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    grade_id: int,
    *,
    code: str = "BALE-1",
    gross_g: int = 20500000,
    tare_g: int = 500000,
    moisture_bp: int = 1000,
    prohibitives_bp: int = 50,
    outthrow_bp: int = 100,
) -> dict[str, object]:
    result = receive_paper_bale(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        grade_id=grade_id,
        supplier="City Collections",
        received_on="2026-02-01",
        gross_g=gross_g,
        tare_g=tare_g,
        moisture_bp=moisture_bp,
        prohibitives_bp=prohibitives_bp,
        outthrow_bp=outthrow_bp,
    )
    return cast(dict[str, object], result["bale"])


def seed_fibre_lot(
    store: Store, registry: SpecRegistry, facility_id: int, grade_id: int
) -> dict[str, object]:
    """Bale charged and repulped into a stocked fibre lot."""
    bale = seed_bale(store, registry, facility_id, grade_id)
    charged = charge_pulper_batch(
        store,
        registry,
        code="PULP-1",
        facility_id=facility_id,
        bale_id=row_int(bale, "id"),
        charged_on="2026-02-02",
        operator="ruth",
        water_litres=90000,
    )
    batch = cast(dict[str, object], charged["batch"])
    result = run_repulp(
        store,
        registry,
        code="RUN-1",
        facility_id=facility_id,
        pulper_batch_id=row_int(batch, "id"),
        run_on="2026-02-03",
        operator="ruth",
        fibre_lot_code="FIB-1",
        reject_code="REJ-1",
        destination="Energy Recovery",
        fibre_g=17000000,
        reject_g=2000000,
        loss_g=1000000,
        moisture_bp=1000,
        brightness_bp=4500,
        disposal_cents_per_tonne=8000,
    )
    return cast(dict[str, object], result["fibre_lot"])
