"""Textile entity specs, migrations and record-engine behaviour."""

import pytest

from sortmark.domain_textiles import TEXTILES_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, get_record, list_records
from sortmark.schema_textiles import TEXTILES_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from textiles_seed import seed_facility, seed_grade, seed_lot, seed_source


def test_textiles_specs_registered_with_migrations(store: Store, registry: SpecRegistry) -> None:
    assert [spec.name for spec in TEXTILES_SPECS] == [
        "textile-source",
        "textile-lot",
        "fibre-grade",
        "sorting-line-run",
        "garment-reuse-batch",
        "rag-cutting-order",
        "fibre-bale",
        "textile-target",
    ]
    for spec in TEXTILES_SPECS:
        assert registry.get(spec.name) is spec
        assert spec.table in store.table_names()
    assert [version for version, _ in TEXTILES_MIGRATIONS] == [78, 79, 80]
    assert store.applied_migrations()[-9:] == [78, 79, 80, 81, 82, 83, 84, 85, 86]
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_source_lot_and_grade_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    source = get_record(store, registry, "textile-source", source_id)
    assert source["kind"] == "charity_bank"
    assert source["expected_kg_per_week"] == 4000
    assert source["contamination_limit_bp"] == 1500
    assert source["party_id"] is None
    assert source["status"] == "active"
    lot_id = seed_lot(store, registry, facility_id, source_id)
    lot = get_by_code(store, registry, "textile-lot", "LOT1")
    assert lot["id"] == lot_id
    assert lot["gross_kg"] == 2000
    assert lot["net_kg"] == 1800
    assert lot["cotton_bp"] == 6000
    assert lot["status"] == "received"
    grade_id = seed_grade(store, registry, activate=False)
    grade = get_record(store, registry, "fibre-grade", grade_id)
    assert grade["fibre"] == "cotton"
    assert grade["min_purity_bp"] == 8000
    assert grade["price_cents_per_kg"] == 41
    assert grade["status"] == "draft"


def test_run_batch_order_bale_and_target_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    grade_id = seed_grade(store, registry)
    run = create_record(
        store,
        registry,
        "sorting-line-run",
        {
            "code": "RUN1",
            "facility_id": facility_id,
            "lot_id": lot_id,
            "run_on": "2026-03-03",
            "input_kg": 1700,
            "reuse_kg": 600,
            "rag_kg": 500,
            "fibre_kg": 400,
            "residue_kg": 200,
        },
    )
    assert run["status"] == "recorded"
    assert run["yield_bp"] == 0
    batch = create_record(
        store,
        registry,
        "garment-reuse-batch",
        {
            "code": "REUSE1",
            "facility_id": facility_id,
            "lot_id": lot_id,
            "graded_on": "2026-03-04",
            "item_count": 1200,
            "weight_kg": 480,
        },
    )
    assert batch["reuse_grade"] == "standard"
    assert batch["status"] == "graded"
    order = create_record(
        store,
        registry,
        "rag-cutting-order",
        {
            "code": "RAG1",
            "facility_id": facility_id,
            "lot_id": lot_id,
            "ordered_on": "2026-03-04",
            "input_kg": 500,
            "price_cents_per_kg": 18,
        },
    )
    assert order["status"] == "planned"
    bale = create_record(
        store,
        registry,
        "fibre-bale",
        {
            "code": "BALE1",
            "facility_id": facility_id,
            "grade_id": grade_id,
            "produced_on": "2026-03-05",
            "weight_kg": 400,
            "purity_bp": 9600,
        },
    )
    assert bale["lot_id"] is None
    assert bale["status"] == "pressed"
    target = create_record(
        store,
        registry,
        "textile-target",
        {
            "code": "TGT2026",
            "facility_id": facility_id,
            "label": "2026 recovery",
            "period_start": "2026-01-01",
            "target_kg": 500000,
        },
    )
    assert target["period_days"] == 365
    assert target["current_kg"] == 0
    assert target["status"] == "active"
    listed = list_records(store, registry, "textile-target", filters={"status": "active"})
    assert [row["code"] for row in listed] == ["TGT2026"]


def test_status_moves_only_via_transition(store: Store, registry: SpecRegistry) -> None:
    grade_id = seed_grade(store, registry, activate=False)
    with pytest.raises(TransitionError):
        update_record(store, registry, "fibre-grade", grade_id, {"status": "active"})
    active = transition_record(store, registry, "fibre-grade", grade_id, "active")
    assert active["status"] == "active"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "fibre-grade", grade_id, "draft")
    retired = transition_record(store, registry, "fibre-grade", grade_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "fibre-grade", grade_id, "active")


def test_create_cannot_skip_initial_status(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "textile-lot",
            {
                "code": "LOTX",
                "facility_id": facility_id,
                "source_id": source_id,
                "received_on": "2026-03-02",
                "status": "sorted",
            },
        )
    assert list_records(store, registry, "textile-lot") == []


def test_lot_and_bale_transition_paths(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, facility_id)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "textile-lot", lot_id, "processed")
    sorted_lot = transition_record(store, registry, "textile-lot", lot_id, "sorted")
    assert sorted_lot["status"] == "sorted"
    processed = transition_record(store, registry, "textile-lot", lot_id, "processed")
    assert processed["status"] == "processed"
    grade_id = seed_grade(store, registry)
    bale = create_record(
        store,
        registry,
        "fibre-bale",
        {
            "code": "BALE1",
            "facility_id": facility_id,
            "grade_id": grade_id,
            "produced_on": "2026-03-05",
            "weight_kg": 400,
        },
    )
    bale_id = bale["id"]
    assert isinstance(bale_id, int)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "fibre-bale", bale_id, "sold")
    stored = transition_record(store, registry, "fibre-bale", bale_id, "stored")
    assert stored["status"] == "stored"
    sold = transition_record(store, registry, "fibre-bale", bale_id, "sold")
    assert sold["status"] == "sold"


def test_field_validation_is_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        seed_source(store, registry, facility_id, code="BAD1", kind="skip")
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "fibre-grade",
            {"code": "BAD2", "label": "Too pure", "min_purity_bp": 10001},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "textile-lot",
            {
                "code": "BAD3",
                "facility_id": facility_id,
                "source_id": 9999,
                "received_on": "2026-03-02",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "textile-target",
            {
                "code": "BAD4",
                "facility_id": facility_id,
                "label": "Negative",
                "period_start": "2026-01-01",
                "target_kg": -5,
            },
        )


def test_duplicate_code_conflicts(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    seed_source(store, registry, facility_id)
    with pytest.raises(ConflictError):
        seed_source(store, registry, facility_id)
    sources = list_records(store, registry, "textile-source")
    assert [row["code"] for row in sources] == ["BANK1"]
