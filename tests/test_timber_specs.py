"""Timber entity specs, schema migrations and record wiring."""

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_timber import TIMBER_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_timber import TIMBER_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from timber_seed import seed_base, seed_facility


def test_timber_specs_registered_with_migrations() -> None:
    registry = build_registry()
    assert [spec.name for spec in TIMBER_SPECS] == [
        "timber-source",
        "timber-lot",
        "chip-batch",
        "chip-lot",
        "mulch-lot",
        "contamination-check",
        "biomass-shipment",
        "timber-target",
    ]
    for spec in TIMBER_SPECS:
        assert spec.name in registry.names()
    assert len(registry.names()) == 269
    assert [version for version, _ in TIMBER_MIGRATIONS] == [99, 100, 101]
    versions = [version for version, _ in all_migrations()]
    assert versions[-1] == 104


def test_source_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    assert facility_id == 1
    source = get_by_code(store, registry, "timber-source", "DEMO")
    assert source["status"] == "active"
    assert source["source_kind"] == "demolition"
    assert source["max_grade_band"] == "painted"
    assert source["moisture_limit_bp"] == 3500
    assert source["target_moisture_bp"] == 2000
    assert source["base_price_cents_per_tonne"] == 9000
    assert source["mulch_price_cents_per_tonne"] == 16000
    assert row_int(source, "id") == source_id


def test_source_choice_and_status_bypass_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "timber-source",
            {"code": "SRC-X", "facility_id": facility_id, "label": "Ash", "source_kind": "ash"},
        )
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "timber-source",
            {"code": "SRC-Y", "facility_id": facility_id, "label": "Pallets", "status": "paused"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "timber-source",
            {
                "code": "SRC-Z",
                "facility_id": facility_id,
                "label": "Pallets",
                "moisture_limit_bp": 10001,
            },
        )


def test_source_transitions_and_update_guard(store: Store, registry: SpecRegistry) -> None:
    _, source_id = seed_base(store, registry)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "timber-source", source_id, "active")
    paused = transition_record(store, registry, "timber-source", source_id, "paused")
    assert paused["status"] == "paused"
    with pytest.raises(TransitionError):
        update_record(store, registry, "timber-source", source_id, {"status": "retired"})
    resumed = transition_record(store, registry, "timber-source", source_id, "active")
    assert resumed["status"] == "active"
    retired = transition_record(store, registry, "timber-source", source_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "timber-source", source_id, "active")
    listed = list_records(store, registry, "timber-source", filters={"status": "retired"})
    assert [row["code"] for row in listed] == ["DEMO"]


def test_duplicate_code_and_missing_ref_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    assert source_id == 1
    with pytest.raises(ConflictError):
        create_record(
            store,
            registry,
            "timber-source",
            {"code": "DEMO", "facility_id": facility_id, "label": "Duplicate"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "timber-lot",
            {
                "code": "LOT-9",
                "facility_id": facility_id,
                "source_id": 9999,
                "supplier": "City Demolition",
                "received_on": "2026-02-01",
                "gross_g": 20000000,
            },
        )


def test_lot_stock_shipment_and_target_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    lot = create_record(
        store,
        registry,
        "timber-lot",
        {
            "code": "LOT-1",
            "facility_id": facility_id,
            "source_id": source_id,
            "supplier": "City Demolition",
            "received_on": "2026-02-01",
            "gross_g": 20500000,
            "net_g": 20000000,
        },
    )
    assert lot["status"] == "received"
    assert lot["grade_band"] == "clean"
    assert lot["dry_g"] == 0
    chip_lot = create_record(
        store,
        registry,
        "chip-lot",
        {
            "code": "CHIPLOT-1",
            "facility_id": facility_id,
            "source_id": source_id,
            "produced_on": "2026-02-03",
            "net_g": 14000000,
            "stock_g": 14000000,
        },
    )
    assert chip_lot["status"] == "available"
    assert chip_lot["capacity_g"] == 500000000
    assert chip_lot["chip_batch_id"] is None
    mulch_lot = create_record(
        store,
        registry,
        "mulch-lot",
        {
            "code": "MULCH-1",
            "facility_id": facility_id,
            "source_id": source_id,
            "produced_on": "2026-02-03",
            "net_g": 4000000,
            "stock_g": 4000000,
        },
    )
    assert mulch_lot["colour"] == "natural"
    shipment = create_record(
        store,
        registry,
        "biomass-shipment",
        {
            "code": "SHP-1",
            "facility_id": facility_id,
            "chip_lot_id": row_int(chip_lot, "id"),
            "buyer": "Energy Plant",
            "shipped_on": "2026-02-04",
            "net_g": 10000000,
        },
    )
    assert shipment["status"] == "dispatched"
    assert shipment["product"] == "chip"
    assert shipment["energy_mj"] == 0
    assert shipment["net_cents"] == 0
    target = create_record(
        store,
        registry,
        "timber-target",
        {
            "code": "TGT-1",
            "facility_id": facility_id,
            "label": "February intake",
            "starts_on": "2026-02-01",
            "ends_on": "2026-02-28",
            "target_g": 25000000,
        },
    )
    assert target["status"] == "open"
    assert target["achieved_g"] == 0
    assert target["attainment_bp"] == 0
