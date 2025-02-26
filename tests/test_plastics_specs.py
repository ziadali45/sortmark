"""Plastics entity specs, migrations and record-engine behaviour."""

import pytest

from plastics_seed import seed_bale, seed_facility, seed_resin
from sortmark.domain_plastics import PLASTICS_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, get_record, list_records
from sortmark.schema_plastics import PLASTICS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def test_plastics_specs_registered_with_migrations(store: Store, registry: SpecRegistry) -> None:
    assert [spec.name for spec in PLASTICS_SPECS] == [
        "resin-type",
        "plastic-bale",
        "contamination-sample",
        "wash-line-run",
        "flake-batch",
        "extrusion-run",
        "pellet-lot",
        "plastic-shipment",
    ]
    for spec in PLASTICS_SPECS:
        assert registry.get(spec.name) is spec
        assert spec.table in store.table_names()
    assert [version for version, _ in PLASTICS_MIGRATIONS] == [87, 88, 89]
    assert store.applied_migrations()[-3:] == [87, 88, 89]
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_resin_and_bale_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry, activate=False)
    resin = get_record(store, registry, "resin-type", resin_id)
    assert resin["resin_code"] == "pet"
    assert resin["contamination_limit_bp"] == 800
    assert resin["min_purity_bp"] == 9000
    assert resin["bale_price_cents_per_kg"] == 35
    assert resin["flake_price_cents_per_kg"] == 55
    assert resin["pellet_price_cents_per_kg"] == 85
    assert resin["status"] == "draft"
    transition_record(store, registry, "resin-type", resin_id, "active")
    bale_id = seed_bale(store, registry, facility_id, resin_id)
    bale = get_by_code(store, registry, "plastic-bale", "BALE1")
    assert bale["id"] == bale_id
    assert bale["gross_kg"] == 1000
    assert bale["net_kg"] == 920
    assert bale["bale_grade"] == "standard"
    assert bale["party_id"] is None
    assert bale["status"] == "graded"


def test_sample_run_batch_lot_and_shipment_records(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    bale_id = seed_bale(store, registry, facility_id, resin_id)
    sample = create_record(
        store,
        registry,
        "contamination-sample",
        {
            "code": "SMP1",
            "facility_id": facility_id,
            "bale_id": bale_id,
            "sampled_on": "2026-03-03",
            "sample_grams": 1000,
            "contaminant_grams": 37,
        },
    )
    assert sample["status"] == "recorded"
    assert sample["verdict"] == "pass"
    run = create_record(
        store,
        registry,
        "wash-line-run",
        {
            "code": "WASH1",
            "facility_id": facility_id,
            "bale_id": bale_id,
            "run_on": "2026-03-03",
            "input_kg": 900,
            "washed_kg": 810,
        },
    )
    assert run["status"] == "recorded"
    assert run["loss_bp"] == 0
    batch = create_record(
        store,
        registry,
        "flake-batch",
        {
            "code": "FLAKE1",
            "facility_id": facility_id,
            "bale_id": bale_id,
            "produced_on": "2026-03-04",
            "input_kg": 810,
            "flake_kg": 700,
        },
    )
    assert batch["status"] == "produced"
    lot = create_record(
        store,
        registry,
        "pellet-lot",
        {
            "code": "PELLET1",
            "facility_id": facility_id,
            "resin_id": resin_id,
            "produced_on": "2026-03-05",
            "weight_kg": 630,
            "purity_bp": 9500,
        },
    )
    assert lot["flake_batch_id"] is None
    assert lot["status"] == "produced"
    shipment = create_record(
        store,
        registry,
        "plastic-shipment",
        {
            "code": "SHIP1",
            "facility_id": facility_id,
            "planned_on": "2026-03-06",
            "weight_kg": 630,
        },
    )
    assert shipment["pellet_lot_id"] is None
    assert shipment["status"] == "planned"
    listed = list_records(store, registry, "plastic-shipment", filters={"status": "planned"})
    assert [row["code"] for row in listed] == ["SHIP1"]


def test_status_moves_only_via_transition(store: Store, registry: SpecRegistry) -> None:
    resin_id = seed_resin(store, registry, activate=False)
    with pytest.raises(TransitionError):
        update_record(store, registry, "resin-type", resin_id, {"status": "active"})
    active = transition_record(store, registry, "resin-type", resin_id, "active")
    assert active["status"] == "active"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "resin-type", resin_id, "draft")
    retired = transition_record(store, registry, "resin-type", resin_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "resin-type", resin_id, "active")


def test_create_cannot_skip_initial_status(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "plastic-bale",
            {
                "code": "BALEX",
                "facility_id": facility_id,
                "resin_id": resin_id,
                "received_on": "2026-03-02",
                "status": "graded",
            },
        )
    assert list_records(store, registry, "plastic-bale") == []


def test_bale_and_shipment_transition_paths(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    bale_id = seed_bale(store, registry, facility_id, resin_id)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "plastic-bale", bale_id, "processed")
    washed = transition_record(store, registry, "plastic-bale", bale_id, "washed")
    assert washed["status"] == "washed"
    graded = transition_record(store, registry, "plastic-bale", bale_id, "graded")
    assert graded["status"] == "graded"
    shipment = create_record(
        store,
        registry,
        "plastic-shipment",
        {
            "code": "SHIP1",
            "facility_id": facility_id,
            "planned_on": "2026-03-06",
            "weight_kg": 630,
        },
    )
    shipment_id = shipment["id"]
    assert isinstance(shipment_id, int)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "plastic-shipment", shipment_id, "dispatched")
    loaded = transition_record(store, registry, "plastic-shipment", shipment_id, "loaded")
    assert loaded["status"] == "loaded"
    dispatched = transition_record(store, registry, "plastic-shipment", shipment_id, "dispatched")
    assert dispatched["status"] == "dispatched"
    delivered = transition_record(store, registry, "plastic-shipment", shipment_id, "delivered")
    assert delivered["status"] == "delivered"


def test_field_validation_is_exact(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        seed_resin(store, registry, code="BAD1", resin_code="abs")
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "resin-type",
            {"code": "BAD2", "label": "Too pure", "min_purity_bp": 10001},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "plastic-bale",
            {
                "code": "BAD3",
                "facility_id": facility_id,
                "resin_id": 9999,
                "received_on": "2026-03-02",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "pellet-lot",
            {
                "code": "BAD4",
                "facility_id": facility_id,
                "resin_id": seed_resin(store, registry),
                "produced_on": "2026-03-05",
                "weight_kg": -5,
            },
        )


def test_duplicate_code_conflicts(store: Store, registry: SpecRegistry) -> None:
    seed_resin(store, registry)
    with pytest.raises(ConflictError):
        seed_resin(store, registry)
    resins = list_records(store, registry, "resin-type")
    assert [row["code"] for row in resins] == ["PET-A"]
