import pytest

from sortmark.app import build_registry
from sortmark.domain_commercial import COMMERCIAL_SPECS, register_commercial
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records
from sortmark.schema_commercial import COMMERCIAL_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def cregistry(store: Store) -> SpecRegistry:
    registry = build_registry()
    register_commercial(registry)
    store.migrate(COMMERCIAL_MIGRATIONS)
    return registry


def seed_party_material(store: Store, registry: SpecRegistry) -> dict[str, int]:
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    party = create_record(
        store,
        registry,
        "party",
        {"code": "BUYER1", "name": "Repro Ltd", "kind": "buyer"},
    )
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    return {
        "material_id": int(str(material["id"])),
        "party_id": int(str(party["id"])),
        "facility_id": int(str(facility["id"])),
    }


def test_migration_versions_are_12_and_13(store: Store) -> None:
    assert [version for version, _ in COMMERCIAL_MIGRATIONS] == [12, 13]
    applied = store.migrate(COMMERCIAL_MIGRATIONS)
    assert applied == [12, 13]
    assert store.migrate(COMMERCIAL_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "price_indexes",
        "settlements",
        "payments",
        "credit_notes",
        "rebates",
        "deductions",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_commercial_adds_six_entities(cregistry: SpecRegistry) -> None:
    names = cregistry.names()
    for name in ("price-index", "settlement", "payment", "credit-note", "rebate", "deduction"):
        assert name in names
    assert [spec.name for spec in COMMERCIAL_SPECS] == [
        "price-index",
        "settlement",
        "payment",
        "credit-note",
        "rebate",
        "deduction",
    ]
    with pytest.raises(ValueError):
        register_commercial(cregistry)


def test_price_index_lifecycle(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_party_material(store, cregistry)
    index = create_record(
        store,
        cregistry,
        "price-index",
        {
            "code": "PET-2026-12",
            "material_id": ids["material_id"],
            "index_name": "PET clear bale",
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
            "index_cents_per_tonne": 13200,
            "movement_bp": 1000,
            "source": "market report",
        },
    )
    assert index["status"] == "draft"
    assert index["movement_bp"] == 1000
    published = transition_record(
        store, cregistry, "price-index", int(str(index["id"])), "published"
    )
    assert published["status"] == "published"
    superseded = transition_record(
        store, cregistry, "price-index", int(str(index["id"])), "superseded"
    )
    assert superseded["status"] == "superseded"
    with pytest.raises(TransitionError):
        transition_record(store, cregistry, "price-index", int(str(index["id"])), "published")
    assert get_by_code(store, cregistry, "price-index", "pet-2026-12")["id"] == index["id"]
    assert len(list_records(store, cregistry, "price-index")) == 1


def test_price_index_negative_movement_and_bad_ref(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_party_material(store, cregistry)
    index = create_record(
        store,
        cregistry,
        "price-index",
        {
            "code": "PET-2027-01",
            "material_id": ids["material_id"],
            "index_name": "PET clear bale",
            "period_start": "2027-01-01",
            "period_end": "2027-01-31",
            "index_cents_per_tonne": 11880,
            "movement_bp": -1000,
        },
    )
    assert index["movement_bp"] == -1000
    assert index["source"] == ""
    with pytest.raises(ValidationError):
        create_record(
            store,
            cregistry,
            "price-index",
            {
                "code": "PET-BAD",
                "material_id": 9999,
                "index_name": "PET",
                "period_start": "2027-02-01",
                "period_end": "2027-02-28",
            },
        )


def test_settlement_defaults_and_transitions(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_party_material(store, cregistry)
    settlement = create_record(
        store,
        cregistry,
        "settlement",
        {
            "code": "SET1",
            "party_id": ids["party_id"],
            "material_id": ids["material_id"],
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
        },
    )
    assert settlement["status"] == "draft"
    assert settlement["total_kg"] == 0
    assert settlement["net_cents"] == 0
    assert settlement["shipment_id"] is None
    sid = int(str(settlement["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, cregistry, "settlement", sid, "paid")
    assert (
        transition_record(store, cregistry, "settlement", sid, "calculated")["status"]
        == "calculated"
    )
    assert (
        transition_record(store, cregistry, "settlement", sid, "disputed")["status"] == "disputed"
    )
    assert (
        transition_record(store, cregistry, "settlement", sid, "calculated")["status"]
        == "calculated"
    )
    assert (
        transition_record(store, cregistry, "settlement", sid, "approved")["status"] == "approved"
    )
    assert transition_record(store, cregistry, "settlement", sid, "paid")["status"] == "paid"


def test_payment_defaults_and_method_validation(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_party_material(store, cregistry)
    payment = create_record(
        store,
        cregistry,
        "payment",
        {
            "code": "PAY1",
            "party_id": ids["party_id"],
            "amount_cents": 50000,
            "received_on": "2026-12-20",
        },
    )
    assert payment["method"] == "bank_transfer"
    assert payment["status"] == "received"
    assert payment["allocated_cents"] == 0
    assert payment["invoice_id"] is None
    with pytest.raises(ValidationError):
        create_record(
            store,
            cregistry,
            "payment",
            {
                "code": "PAY2",
                "party_id": ids["party_id"],
                "amount_cents": 100,
                "method": "barter",
                "received_on": "2026-12-20",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            cregistry,
            "payment",
            {
                "code": "PAY3",
                "party_id": ids["party_id"],
                "amount_cents": -5,
                "received_on": "2026-12-20",
            },
        )


def test_credit_note_rebate_deduction_specs(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_party_material(store, cregistry)
    note = create_record(
        store,
        cregistry,
        "credit-note",
        {
            "code": "CN1",
            "party_id": ids["party_id"],
            "amount_cents": 12000,
            "reason": "quality",
            "issued_on": "2026-12-15",
        },
    )
    assert note["status"] == "draft"
    assert note["applied_cents"] == 0
    nid = int(str(note["id"]))
    assert transition_record(store, cregistry, "credit-note", nid, "issued")["status"] == "issued"
    rebate = create_record(
        store,
        cregistry,
        "rebate",
        {
            "code": "REB1",
            "party_id": ids["party_id"],
            "material_id": ids["material_id"],
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
            "threshold_kg": 50000,
            "qualifying_kg": 62000,
            "rate_bp": 100,
            "accrued_cents": 7440,
        },
    )
    assert rebate["status"] == "accruing"
    rid = int(str(rebate["id"]))
    assert transition_record(store, cregistry, "rebate", rid, "earned")["status"] == "earned"
    assert transition_record(store, cregistry, "rebate", rid, "paid")["status"] == "paid"
    deduction = create_record(
        store,
        cregistry,
        "deduction",
        {
            "code": "DED1",
            "party_id": ids["party_id"],
            "kind": "contamination",
            "amount_cents": 3600,
            "rate_bp": 250,
            "basis_kg": 12000,
        },
    )
    assert deduction["status"] == "proposed"
    did = int(str(deduction["id"]))
    assert transition_record(store, cregistry, "deduction", did, "applied")["status"] == "applied"
    assert transition_record(store, cregistry, "deduction", did, "disputed")["status"] == "disputed"
    assert transition_record(store, cregistry, "deduction", did, "waived")["status"] == "waived"
    with pytest.raises(ValidationError):
        create_record(
            store,
            cregistry,
            "deduction",
            {"code": "DED2", "party_id": ids["party_id"], "kind": "theft"},
        )
