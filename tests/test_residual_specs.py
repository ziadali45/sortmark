"""Residual entity specs, schema migrations and record wiring."""

from sortmark.app import all_migrations, build_registry
from sortmark.domain_residual import RESIDUAL_SPECS
from sortmark.records import create_record, get_by_code, row_int
from sortmark.schema_residual import RESIDUAL_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_stream(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "residual-stream",
        {
            "code": "STR-1",
            "facility_id": facility_id,
            "label": "Mixed rejects",
            "kind": "rejects",
            "expected_kg_per_day": 12000,
            "contamination_limit_bp": 1000,
            "divertible_bp": 2500,
        },
    )


def seed_contractor(store: Store, registry: SpecRegistry, facility_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "disposal-contractor",
        {
            "code": "CON-1",
            "facility_id": facility_id,
            "label": "Acme Landfill",
            "permit_no": "EPR-123",
            "gate_fee_cents_per_tonne": 4200,
            "haul_cents_per_tonne": 1800,
            "tax_cents_per_tonne": 9600,
        },
    )


def seed_cell(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    contractor_id: int,
    *,
    capacity_kg: int = 100000,
    filled_kg: int = 0,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "landfill-cell",
        {
            "code": "CELL-1",
            "facility_id": facility_id,
            "contractor_id": contractor_id,
            "label": "Cell one",
            "capacity_kg": capacity_kg,
            "filled_kg": filled_kg,
            "opened_on": "2026-01-05",
        },
    )


def seed_base(store: Store, registry: SpecRegistry) -> tuple[int, int, int, int]:
    """Facility, stream, contractor and cell ids for logic tests."""
    facility_id = seed_facility(store, registry)
    stream = seed_stream(store, registry, facility_id)
    contractor = seed_contractor(store, registry, facility_id)
    cell = seed_cell(store, registry, facility_id, row_int(contractor, "id"))
    return (
        facility_id,
        row_int(stream, "id"),
        row_int(contractor, "id"),
        row_int(cell, "id"),
    )


def test_residual_specs_registered_with_migrations() -> None:
    registry = build_registry()
    assert [spec.name for spec in RESIDUAL_SPECS] == [
        "residual-stream",
        "disposal-contractor",
        "landfill-cell",
        "disposal-load",
        "diversion-credit",
        "leachate-sample",
        "gas-flare-reading",
        "diversion-target",
    ]
    for spec in RESIDUAL_SPECS:
        assert spec.name in registry.names()
    assert [version for version, _ in RESIDUAL_MIGRATIONS] == [72, 73, 74]
    versions = [version for version, _ in all_migrations()]
    assert versions == sorted(versions)
    assert versions[-3:] == [72, 73, 74]


def test_stream_contractor_cell_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, stream_id, contractor_id, cell_id = seed_base(store, registry)
    assert facility_id == 1
    stream = get_by_code(store, registry, "residual-stream", "STR-1")
    assert stream["status"] == "active"
    assert stream["contamination_limit_bp"] == 1000
    assert row_int(stream, "id") == stream_id
    contractor = get_by_code(store, registry, "disposal-contractor", "CON-1")
    assert contractor["gate_fee_cents_per_tonne"] == 4200
    assert row_int(contractor, "id") == contractor_id
    cell = get_by_code(store, registry, "landfill-cell", "CELL-1")
    assert cell["status"] == "open"
    assert cell["filled_kg"] == 0
    assert row_int(cell, "id") == cell_id
