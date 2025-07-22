"""Tyre entity specs, migrations and record-engine behaviour."""

import pytest

from sortmark.domain_tyres import TYRES_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, get_record, list_records
from sortmark.schema_tyres import TYRES_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from tyres_seed import seed_facility, seed_lot, seed_source


def test_tyres_specs_registered_with_migrations(store: Store, registry: SpecRegistry) -> None:
    assert [spec.name for spec in TYRES_SPECS] == [
        "tyre-source",
        "tyre-lot",
        "shred-batch",
        "crumb-lot",
        "steel-wire-lot",
        "textile-fluff-lot",
        "rubber-shipment",
        "tyre-target",
    ]
    for spec in TYRES_SPECS:
        assert registry.get(spec.name) is spec
        assert spec.table in store.table_names()
    assert [version for version, _ in TYRES_MIGRATIONS] == [96, 97, 98]
    assert store.applied_migrations()[-1] == 104
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_source_and_lot_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry, activate=False)
    source = get_record(store, registry, "tyre-source", source_id)
    assert source["source_kind"] == "garage"
    assert source["wear_limit_bp"] == 8500
    assert source["min_crumb_purity_bp"] == 9200
    assert source["lot_price_cents_per_kg"] == 12
    assert source["crumb_price_cents_per_kg"] == 45
    assert source["steel_price_cents_per_kg"] == 30
    assert source["fluff_price_cents_per_kg"] == 8
    assert source["status"] == "draft"
    transition_record(store, registry, "tyre-source", source_id, "active")
    lot_id = seed_lot(store, registry, facility_id, source_id)
    lot = get_by_code(store, registry, "tyre-lot", "LOT1")
    assert lot["id"] == lot_id
    assert lot["tyre_count"] == 100
    assert lot["gross_grams"] == 1000000
    assert lot["usable_grams"] == 600000
    assert lot["wear_grade"] == "standard"
    assert lot["total_cents"] == 6120
    assert lot["party_id"] is None
    assert lot["status"] == "graded"


def test_batch_product_shipment_and_target_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    batch = create_record(
        store,
        registry,
        "shred-batch",
        {
            "code": "SHRED1",
            "facility_id": facility_id,
            "tyre_lot_id": lot_id,
            "shredded_on": "2026-03-03",
            "input_grams": 600000,
            "crumb_grams": 360000,
        },
    )
    assert batch["status"] == "recorded"
    assert batch["crumb_share_bp"] == 0
    crumb = create_record(
        store,
        registry,
        "crumb-lot",
        {
            "code": "CRUMB1",
            "facility_id": facility_id,
            "source_id": source_id,
            "produced_on": "2026-03-03",
            "weight_grams": 360000,
            "mesh_size": 40,
            "purity_bp": 9600,
        },
    )
    assert crumb["shred_batch_id"] is None
    assert crumb["status"] == "produced"
    steel = create_record(
        store,
        registry,
        "steel-wire-lot",
        {
            "code": "STEEL1",
            "facility_id": facility_id,
            "produced_on": "2026-03-03",
            "weight_grams": 90000,
            "purity_bp": 9600,
        },
    )
    assert steel["status"] == "produced"
    fluff = create_record(
        store,
        registry,
        "textile-fluff-lot",
        {
            "code": "FLUFF1",
            "facility_id": facility_id,
            "produced_on": "2026-03-03",
            "weight_grams": 60000,
            "moisture_bp": 1000,
        },
    )
    assert fluff["status"] == "produced"
    shipment = create_record(
        store,
        registry,
        "rubber-shipment",
        {
            "code": "SHIP1",
            "facility_id": facility_id,
            "planned_on": "2026-03-04",
            "weight_grams": 360000,
        },
    )
    assert shipment["crumb_lot_id"] is None
    assert shipment["product_kind"] == "crumb"
    assert shipment["status"] == "planned"
    target = create_record(
        store,
        registry,
        "tyre-target",
        {
            "code": "TARGET1",
            "facility_id": facility_id,
            "label": "March recovery",
            "period_start": "2026-03-01",
            "target_grams": 500000,
        },
    )
    assert target["achieved_grams"] == 0
    assert target["status"] == "active"
    listed = list_records(store, registry, "rubber-shipment", filters={"status": "planned"})
    assert [row["code"] for row in listed] == ["SHIP1"]


def test_status_moves_only_via_transition(store: Store, registry: SpecRegistry) -> None:
    source_id = seed_source(store, registry, activate=False)
    with pytest.raises(TransitionError):
        update_record(store, registry, "tyre-source", source_id, {"status": "active"})
    active = transition_record(store, registry, "tyre-source", source_id, "active")
    assert active["status"] == "active"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "tyre-source", source_id, "draft")
    retired = transition_record(store, registry, "tyre-source", source_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "tyre-source", source_id, "active")


def test_create_cannot_skip_initial_status(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "tyre-lot",
            {
                "code": "LOTX",
                "facility_id": facility_id,
                "source_id": source_id,
                "received_on": "2026-03-02",
                "status": "graded",
            },
        )
    assert list_records(store, registry, "tyre-lot") == []


def test_lot_shipment_and_target_transition_paths(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    source_id = seed_source(store, registry)
    lot_id = seed_lot(store, registry, facility_id, source_id)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "tyre-lot", lot_id, "received")
    shredded = transition_record(store, registry, "tyre-lot", lot_id, "shredded")
    assert shredded["status"] == "shredded"
    shipment = create_record(
        store,
        registry,
        "rubber-shipment",
        {
            "code": "SHIP1",
            "facility_id": facility_id,
            "planned_on": "2026-03-04",
            "weight_grams": 360000,
        },
    )
    shipment_id = shipment["id"]
    assert isinstance(shipment_id, int)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "rubber-shipment", shipment_id, "dispatched")
    loaded = transition_record(store, registry, "rubber-shipment", shipment_id, "loaded")
    assert loaded["status"] == "loaded"
    dispatched = transition_record(store, registry, "rubber-shipment", shipment_id, "dispatched")
    assert dispatched["status"] == "dispatched"
    delivered = transition_record(store, registry, "rubber-shipment", shipment_id, "delivered")
    assert delivered["status"] == "delivered"
    target = create_record(
        store,
        registry,
        "tyre-target",
        {
            "code": "TARGET1",
            "facility_id": facility_id,
            "label": "March recovery",
            "period_start": "2026-03-01",
            "target_grams": 500000,
        },
    )
    target_id = target["id"]
    assert isinstance(target_id, int)
    met = transition_record(store, registry, "tyre-target", target_id, "met")
    assert met["status"] == "met"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "tyre-target", target_id, "missed")
    closed = transition_record(store, registry, "tyre-target", target_id, "closed")
    assert closed["status"] == "closed"


def test_field_validation_is_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        seed_source(store, registry, code="BAD1", source_kind="dealer")
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "tyre-source",
            {"code": "BAD2", "label": "Too pure", "min_crumb_purity_bp": 10001},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "tyre-lot",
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
            "crumb-lot",
            {
                "code": "BAD4",
                "facility_id": facility_id,
                "source_id": seed_source(store, registry),
                "produced_on": "2026-03-03",
                "weight_grams": -5,
            },
        )


def test_duplicate_code_conflicts(store: Store, registry: SpecRegistry) -> None:
    seed_source(store, registry)
    with pytest.raises(ConflictError):
        seed_source(store, registry)
    sources = list_records(store, registry, "tyre-source")
    assert [row["code"] for row in sources] == ["GARAGE-A"]
