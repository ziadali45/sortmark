"""Paper entity specs, schema migrations and record wiring."""

import pytest

from paper_seed import seed_base, seed_facility
from sortmark.app import all_migrations, build_registry
from sortmark.domain_paper import PAPER_SPECS
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_paper import PAPER_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def test_paper_specs_registered_with_migrations() -> None:
    registry = build_registry()
    assert [spec.name for spec in PAPER_SPECS] == [
        "paper-grade",
        "paper-bale",
        "moisture-test",
        "pulper-batch",
        "fibre-lot",
        "repulp-run",
        "paper-shipment",
        "reject-load",
    ]
    for spec in PAPER_SPECS:
        assert spec.name in registry.names()
    assert len(registry.names()) == 229
    assert [version for version, _ in PAPER_MIGRATIONS] == [90, 91, 92]
    versions = [version for version, _ in all_migrations()]
    assert versions[-3:] == [90, 91, 92]


def test_grade_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    assert facility_id == 1
    grade = get_by_code(store, registry, "paper-grade", "OCC")
    assert grade["status"] == "active"
    assert grade["family"] == "occ"
    assert grade["moisture_limit_bp"] == 1200
    assert grade["target_moisture_bp"] == 1000
    assert grade["base_price_cents_per_tonne"] == 12000
    assert row_int(grade, "id") == grade_id


def test_grade_family_choice_and_status_bypass_refused(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "paper-grade",
            {"code": "GRD-X", "facility_id": facility_id, "label": "Ash", "family": "ash"},
        )
    with pytest.raises(TransitionError):
        create_record(
            store,
            registry,
            "paper-grade",
            {"code": "GRD-Y", "facility_id": facility_id, "label": "Kraft", "status": "paused"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "paper-grade",
            {
                "code": "GRD-Z",
                "facility_id": facility_id,
                "label": "Kraft",
                "moisture_limit_bp": 10001,
            },
        )


def test_grade_transitions_and_update_guard(store: Store, registry: SpecRegistry) -> None:
    _, grade_id = seed_base(store, registry)
    with pytest.raises(TransitionError):
        transition_record(store, registry, "paper-grade", grade_id, "active")
    paused = transition_record(store, registry, "paper-grade", grade_id, "paused")
    assert paused["status"] == "paused"
    with pytest.raises(TransitionError):
        update_record(store, registry, "paper-grade", grade_id, {"status": "retired"})
    resumed = transition_record(store, registry, "paper-grade", grade_id, "active")
    assert resumed["status"] == "active"
    retired = transition_record(store, registry, "paper-grade", grade_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "paper-grade", grade_id, "active")
    listed = list_records(store, registry, "paper-grade", filters={"status": "retired"})
    assert [row["code"] for row in listed] == ["OCC"]


def test_duplicate_code_and_missing_ref_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    assert grade_id == 1
    with pytest.raises(ConflictError):
        create_record(
            store,
            registry,
            "paper-grade",
            {"code": "OCC", "facility_id": facility_id, "label": "Duplicate"},
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "paper-bale",
            {
                "code": "BALE-9",
                "facility_id": facility_id,
                "grade_id": 9999,
                "supplier": "City Collections",
                "received_on": "2026-02-01",
                "gross_g": 20000000,
            },
        )


def test_bale_lot_shipment_and_reject_defaults(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = create_record(
        store,
        registry,
        "paper-bale",
        {
            "code": "BALE-1",
            "facility_id": facility_id,
            "grade_id": grade_id,
            "supplier": "City Collections",
            "received_on": "2026-02-01",
            "gross_g": 20500000,
            "net_g": 20000000,
        },
    )
    assert bale["status"] == "received"
    assert bale["tare_g"] == 0
    assert bale["dry_g"] == 0
    lot = create_record(
        store,
        registry,
        "fibre-lot",
        {
            "code": "FIB-1",
            "facility_id": facility_id,
            "grade_id": grade_id,
            "produced_on": "2026-02-03",
            "net_g": 17000000,
            "stock_g": 17000000,
        },
    )
    assert lot["status"] == "available"
    assert lot["capacity_g"] == 500000000
    assert lot["pulper_batch_id"] is None
    shipment = create_record(
        store,
        registry,
        "paper-shipment",
        {
            "code": "SHP-1",
            "facility_id": facility_id,
            "fibre_lot_id": row_int(lot, "id"),
            "buyer": "Board Mill",
            "shipped_on": "2026-02-04",
            "net_g": 10000000,
        },
    )
    assert shipment["status"] == "dispatched"
    assert shipment["billable_g"] == 0
    assert shipment["net_cents"] == 0
    reject = create_record(
        store,
        registry,
        "reject-load",
        {
            "code": "REJ-1",
            "facility_id": facility_id,
            "destination": "Energy Recovery",
            "removed_on": "2026-02-03",
            "net_g": 2000000,
        },
    )
    assert reject["status"] == "pending"
    assert reject["repulp_run_id"] is None
    assert reject["disposal_cents"] == 0
