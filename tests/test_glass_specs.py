"""Glass entity specs, schema migrations and record wiring."""

import pytest

from glass_seed import seed_base, seed_facility
from sortmark.app import all_migrations, build_registry
from sortmark.domain_glass import GLASS_SPECS
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, row_int
from sortmark.schema_glass import GLASS_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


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
    assert len(registry.names()) == 205
    assert [version for version, _ in GLASS_MIGRATIONS] == [81, 82, 83]
    versions = [version for version, _ in all_migrations()]
    assert versions == sorted(versions)
    assert versions[-3:] == [81, 82, 83]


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
