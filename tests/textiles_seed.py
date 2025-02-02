"""Shared seeding for textile tests: facility, source, lot, grade.

Each helper writes through the record engine or a domain
operation and moves status through transitions, exactly as
the CLI would, so tests start from states the system can
reach.
"""

from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.textiles import receive_textile_lot, record_sorting_run
from sortmark.transitions import transition_record


def seed_facility(store: Store, registry: SpecRegistry, code: str = "MRF1") -> int:
    facility = create_record(
        store, registry, "facility", {"code": code, "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_source(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "BANK1",
    kind: str = "charity_bank",
    expected_kg_per_week: int = 4000,
    contamination_limit_bp: int = 1500,
    pause: bool = False,
) -> int:
    source = create_record(
        store,
        registry,
        "textile-source",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "Charity banks",
            "kind": kind,
            "expected_kg_per_week": expected_kg_per_week,
            "contamination_limit_bp": contamination_limit_bp,
        },
    )
    source_id = row_int(source, "id")
    if pause:
        transition_record(store, registry, "textile-source", source_id, "paused")
    return source_id


def seed_lot(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    source_id: int,
    *,
    code: str = "LOT1",
    gross_kg: int = 2000,
    contamination_bp: int = 1000,
) -> int:
    result = receive_textile_lot(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        source_id=source_id,
        received_on="2026-03-02",
        gross_kg=gross_kg,
        contamination_bp=contamination_bp,
        cotton_bp=6000,
        polyester_bp=2500,
        wool_bp=1000,
        other_bp=500,
    )
    lot = result["lot"]
    if not isinstance(lot, dict):
        raise TypeError("lot result must be a record")
    return row_int(lot, "id")


def seed_sorted_lot(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    source_id: int,
    *,
    code: str = "LOT1",
    run_code: str = "RUN1",
) -> int:
    """A 2000 kg lot at 1000 bp contamination, sorted once.

    Net is 1800 kg; the run sorts 1700 kg into 600 reuse,
    500 rag and 400 fibre, leaving 200 kg residue.
    """
    lot_id = seed_lot(store, registry, facility_id, source_id, code=code)
    record_sorting_run(
        store,
        registry,
        code=run_code,
        facility_id=facility_id,
        lot_id=lot_id,
        run_on="2026-03-03",
        input_kg=1700,
        reuse_kg=600,
        rag_kg=500,
        fibre_kg=400,
        minutes=240,
    )
    return lot_id


def seed_grade(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str = "COTTON-A",
    fibre: str = "cotton",
    min_purity_bp: int = 8000,
    price_cents_per_kg: int = 41,
    activate: bool = True,
) -> int:
    grade = create_record(
        store,
        registry,
        "fibre-grade",
        {
            "code": code,
            "label": "Cotton A",
            "fibre": fibre,
            "min_purity_bp": min_purity_bp,
            "price_cents_per_kg": price_cents_per_kg,
        },
    )
    grade_id = row_int(grade, "id")
    if activate:
        transition_record(store, registry, "fibre-grade", grade_id, "active")
    return grade_id
