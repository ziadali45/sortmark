"""RDF entity specs, schema migrations and record wiring."""

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_rdf import RDF_SPECS
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_rdf import RDF_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_feedstock(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "rdf-feedstock",
        {
            "code": "FS-1",
            "facility_id": facility_id,
            "label": "Plastic rejects",
            "category": "plastic_reject",
            "received_on": "2026-03-02",
            "gross_grams": 2_000_000,
            "moisture_bp": 1000,
            "chlorine_bp": 40,
            "inert_bp": 500,
        },
    )


def test_rdf_specs_registered_with_migrations(store: Store) -> None:
    registry = build_registry()
    assert [spec.name for spec in RDF_SPECS] == [
        "rdf-feedstock",
        "rdf-batch",
        "rdf-bale",
        "aggregate-lot",
        "fines-lot",
        "calorific-test",
        "rdf-shipment",
        "rdf-target",
    ]
    for spec in RDF_SPECS:
        assert registry.get(spec.name).table == spec.table
    assert [version for version, _ in RDF_MIGRATIONS] == [102, 103, 104]
    versions = [version for version, _ in all_migrations()]
    assert versions == sorted(set(versions))
    assert store.applied_migrations()[-3:] == [102, 103, 104]
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_feedstock_and_batch_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    feedstock = seed_feedstock(store, registry, facility_id)
    assert feedstock["status"] == "received"
    assert feedstock["party_id"] is None
    assert row_int(feedstock, "expected_rdf_grams") == 0
    assert get_by_code(store, registry, "rdf-feedstock", "FS-1")["label"] == "Plastic rejects"
    for target in ("accepted", "processed", "closed"):
        moved = transition_record(
            store, registry, "rdf-feedstock", row_int(feedstock, "id"), target
        )
        assert moved["status"] == target
    with pytest.raises(TransitionError):
        transition_record(store, registry, "rdf-feedstock", row_int(feedstock, "id"), "accepted")
    batch = create_record(
        store,
        registry,
        "rdf-batch",
        {
            "code": "RB-1",
            "facility_id": facility_id,
            "rdf_feedstock_id": row_int(feedstock, "id"),
            "label": "March shred",
            "started_on": "2026-03-03",
            "operator": "Jo",
            "input_grams": 2_000_000,
        },
    )
    assert batch["status"] == "planned"
    assert row_int(batch, "rdf_grams") == 0
    updated = update_record(
        store, registry, "rdf-batch", row_int(batch, "id"), {"rdf_grams": 1_500_000}
    )
    assert row_int(updated, "rdf_grams") == 1_500_000
    assert len(list_records(store, registry, "rdf-batch")) == 1


def test_bale_lot_and_test_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    bale = create_record(
        store,
        registry,
        "rdf-bale",
        {
            "code": "BALE-1",
            "facility_id": facility_id,
            "label": "Kiln bale",
            "grams": 1_000_000,
            "volume_litres": 1800,
        },
    )
    assert bale["grade"] == "standard"
    assert bale["status"] == "stored"
    assert bale["rdf_batch_id"] is None
    for target in ("reserved", "shipped"):
        moved = transition_record(store, registry, "rdf-bale", row_int(bale, "id"), target)
        assert moved["status"] == target
    aggregate = create_record(
        store,
        registry,
        "aggregate-lot",
        {"code": "AGG-1", "facility_id": facility_id, "label": "Crushed", "grams": 500_000},
    )
    assert aggregate["aggregate_type"] == "mixed_rubble"
    assert aggregate["grading"] == "medium"
    fines = create_record(
        store,
        registry,
        "fines-lot",
        {"code": "FIN-1", "facility_id": facility_id, "label": "Screen fines", "grams": 100_000},
    )
    assert fines["status"] == "stored"
    moved_fines = transition_record(
        store, registry, "fines-lot", row_int(fines, "id"), "manifested"
    )
    assert moved_fines["status"] == "manifested"
    test = create_record(
        store,
        registry,
        "calorific-test",
        {
            "code": "CT-1",
            "facility_id": facility_id,
            "rdf_bale_id": row_int(bale, "id"),
            "label": "March sample",
            "tested_on": "2026-03-04",
        },
    )
    assert test["method"] == "bomb"
    assert test["status"] == "draft"


def test_shipment_target_specs_and_validation(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    shipment = create_record(
        store,
        registry,
        "rdf-shipment",
        {
            "code": "SHIP-1",
            "facility_id": facility_id,
            "label": "Kiln load",
            "destination": "Cement works",
            "shipped_on": "2026-03-05",
            "grams": 20_000_000,
            "bales": 40,
        },
    )
    assert shipment["status"] == "planned"
    target = create_record(
        store,
        registry,
        "rdf-target",
        {
            "code": "TGT-1",
            "facility_id": facility_id,
            "label": "March target",
            "starts_on": "2026-03-01",
            "ends_on": "2026-03-31",
            "target_grams": 1_000_000,
        },
    )
    assert target["status"] == "draft"
    assert row_int(target, "attainment_bp") == 0
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "rdf-bale",
            {
                "code": "BALE-2",
                "facility_id": facility_id,
                "label": "Bad grade",
                "grade": "gold",
                "grams": 1000,
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "rdf-feedstock",
            {
                "code": "FS-2",
                "facility_id": facility_id,
                "label": "Wet",
                "received_on": "2026-03-02",
                "moisture_bp": 10001,
            },
        )
