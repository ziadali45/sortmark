"""Residual entity specs, schema migrations and record wiring."""

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_residual import RESIDUAL_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_residual import RESIDUAL_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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
    assert versions[-12:] == [72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83]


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


def test_stream_kind_choice_and_status_bypass_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "residual-stream",
            {"code": "STR-X", "facility_id": facility_id, "label": "Ash", "kind": "ash"},
        )
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "residual-stream",
            {
                "code": "STR-Y",
                "facility_id": facility_id,
                "label": "Fines",
                "status": "paused",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "residual-stream",
            {
                "code": "STR-Z",
                "facility_id": facility_id,
                "label": "Fines",
                "contamination_limit_bp": 10001,
            },
        )


def test_cell_transitions_and_update_guard(store: Store, registry: SpecRegistry) -> None:
    _, _, _, cell_id = seed_base(store, registry)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "landfill-cell", cell_id, "open")
    filling = transition_record(store, registry, "landfill-cell", cell_id, "filling")
    assert filling["status"] == "filling"
    with pytest.raises(TransitionError):
        update_record(store, registry, "landfill-cell", cell_id, {"status": "closed"})
    capped = transition_record(store, registry, "landfill-cell", cell_id, "capping")
    assert capped["status"] == "capping"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "landfill-cell", cell_id, "filling")
    listed = list_records(store, registry, "landfill-cell", filters={"status": "capping"})
    assert [row["code"] for row in listed] == ["CELL-1"]


def test_contractor_duplicate_and_missing_ref_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id, _, contractor_id, _ = seed_base(store, registry)
    assert contractor_id == 1
    with pytest.raises(ConflictError):
        create_record(
            store,
            registry,
            "disposal-contractor",
            {
                "code": "CON-1",
                "facility_id": facility_id,
                "label": "Duplicate",
                "permit_no": "EPR-999",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "landfill-cell",
            {
                "code": "CELL-9",
                "facility_id": facility_id,
                "contractor_id": 9999,
                "label": "Ghost cell",
                "opened_on": "2026-01-05",
            },
        )


def test_credit_and_target_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, stream_id, _, _ = seed_base(store, registry)
    credit = create_record(
        store,
        registry,
        "diversion-credit",
        {
            "code": "CR-1",
            "facility_id": facility_id,
            "stream_id": stream_id,
            "scheme": "diversion-plus",
            "credited_on": "2026-02-01",
            "diverted_kg": 25000,
            "rate_cents_per_tonne": 3200,
            "value_cents": 80000,
        },
    )
    assert credit["status"] == "issued"
    assert credit["expires_on"] == ""
    target = create_record(
        store,
        registry,
        "diversion-target",
        {
            "code": "TGT-1",
            "facility_id": facility_id,
            "period_start": "2026-02-01",
            "target_bp": 7000,
        },
    )
    assert target["status"] == "active"
    assert target["period_days"] == 30
    assert target["inbound_kg"] == 0
