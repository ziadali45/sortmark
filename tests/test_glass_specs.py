"""Glass entity specs, schema migrations and record wiring."""

import pytest

from glass_seed import seed_base, seed_facility
from sortmark.app import all_migrations, build_registry
from sortmark.domain_glass import GLASS_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_glass import GLASS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def test_glass_specs_registered_with_migrations() -> None:
    registry = build_registry()
    assert [spec.name for spec in GLASS_SPECS] == [
        "cullet-source",
        "cullet-lot",
        "cullet-bunker",
        "colour-sort-run",
        "cullet-check",
        "furnace-feed-batch",
        "cullet-shipment",
        "glass-target",
    ]
    for spec in GLASS_SPECS:
        assert spec.name in registry.names()
    assert len(registry.names()) == 221
    assert [version for version, _ in GLASS_MIGRATIONS] == [81, 82, 83]
    versions = [version for version, _ in all_migrations()]
    assert versions == sorted(versions)
    assert versions[-6:] == [81, 82, 83, 84, 85, 86]


def test_source_and_bunker_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, bunker_id = seed_base(store, registry)
    assert facility_id == 1
    source = get_by_code(store, registry, "cullet-source", "SRC-1")
    assert source["status"] == "active"
    assert source["contamination_limit_bp"] == 500
    assert source["purchase_cents_per_tonne"] == 1200
    assert row_int(source, "id") == source_id
    bunker = get_by_code(store, registry, "cullet-bunker", "BNK-CLR")
    assert bunker["status"] == "open"
    assert bunker["stock_kg"] == 0
    assert bunker["capacity_kg"] == 100000
    assert row_int(bunker, "id") == bunker_id


def test_source_kind_choice_and_status_bypass_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "cullet-source",
            {"code": "SRC-X", "facility_id": facility_id, "label": "Ash", "kind": "ash"},
        )
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "cullet-source",
            {"code": "SRC-Y", "facility_id": facility_id, "label": "Banks", "status": "paused"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "cullet-source",
            {
                "code": "SRC-Z",
                "facility_id": facility_id,
                "label": "Banks",
                "contamination_limit_bp": 10001,
            },
        )


def test_bunker_transitions_and_update_guard(store: Store, registry: SpecRegistry) -> None:
    _, _, bunker_id = seed_base(store, registry)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "cullet-bunker", bunker_id, "open")
    sealed = transition_record(store, registry, "cullet-bunker", bunker_id, "sealed")
    assert sealed["status"] == "sealed"
    with pytest.raises(TransitionError):
        update_record(store, registry, "cullet-bunker", bunker_id, {"status": "closed"})
    reopened = transition_record(store, registry, "cullet-bunker", bunker_id, "open")
    assert reopened["status"] == "open"
    closed = transition_record(store, registry, "cullet-bunker", bunker_id, "closed")
    assert closed["status"] == "closed"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "cullet-bunker", bunker_id, "open")
    listed = list_records(store, registry, "cullet-bunker", filters={"status": "closed"})
    assert [row["code"] for row in listed] == ["BNK-CLR"]


def test_duplicate_code_and_missing_ref_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, _ = seed_base(store, registry)
    assert source_id == 1
    with pytest.raises(ConflictError):
        create_record(
            store,
            registry,
            "cullet-source",
            {"code": "SRC-1", "facility_id": facility_id, "label": "Duplicate"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "cullet-lot",
            {
                "code": "LOT-9",
                "facility_id": facility_id,
                "source_id": 9999,
                "received_on": "2026-02-01",
                "net_kg": 1000,
            },
        )


def test_lot_shipment_and_target_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id, bunker_id = seed_base(store, registry)
    lot = create_record(
        store,
        registry,
        "cullet-lot",
        {
            "code": "LOT-1",
            "facility_id": facility_id,
            "source_id": source_id,
            "received_on": "2026-02-01",
            "net_kg": 20000,
            "clear_bp": 7000,
            "green_bp": 2000,
            "amber_bp": 800,
            "other_bp": 200,
        },
    )
    assert lot["status"] == "received"
    assert lot["processed_kg"] == 0
    assert lot["contamination_bp"] == 0
    shipment = create_record(
        store,
        registry,
        "cullet-shipment",
        {
            "code": "SHP-1",
            "facility_id": facility_id,
            "bunker_id": bunker_id,
            "buyer": "Flint Glass Co",
            "shipped_on": "2026-02-03",
            "net_kg": 15000,
        },
    )
    assert shipment["status"] == "dispatched"
    assert shipment["grade"] == "mixed_melt"
    assert shipment["net_cents"] == 0
    target = create_record(
        store,
        registry,
        "glass-target",
        {
            "code": "GT-1",
            "facility_id": facility_id,
            "period_start": "2026-02-01",
            "target_bp": 8000,
        },
    )
    assert target["status"] == "active"
    assert target["period_days"] == 30
    assert target["recovered_kg"] == 0
