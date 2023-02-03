"""Inbound quality entity specs: defaults, references, lifecycles."""

import pytest

from sortmark.app import build_registry
from sortmark.domain_inbound import register_inbound
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, list_records
from sortmark.schema_inbound import INBOUND_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def inbound_registry(store: Store) -> SpecRegistry:
    registry = build_registry()
    store.migrate(INBOUND_MIGRATIONS)
    return registry


def seed_plant(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    supplier = create_record(
        store, registry, "party", {"code": "CITYCO", "name": "City Co", "kind": "supplier"}
    )
    buyer = create_record(
        store, registry, "party", {"code": "BUYCO", "name": "Buy Co", "kind": "buyer"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {
            "code": "MIXPAPER",
            "name": "Mixed paper",
            "category": "paper",
            "target_contamination_bp": 500,
            "reject_contamination_bp": 2500,
        },
    )
    return {
        "facility_id": int(str(facility["id"])),
        "supplier_id": int(str(supplier["id"])),
        "buyer_id": int(str(buyer["id"])),
        "material_id": int(str(material["id"])),
    }


def test_inbound_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in INBOUND_MIGRATIONS] == [18, 19]
    assert store.migrate(INBOUND_MIGRATIONS) == []
    tables = store.table_names()
    assert "supplier_scorecards" in tables
    assert "contamination_audits" in tables
    assert "audit_findings" in tables
    assert "rejection_appeals" in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_inbound_entities(store: Store, inbound_registry: SpecRegistry) -> None:
    names = inbound_registry.names()
    assert "supplier-scorecard" in names
    assert "contamination-audit" in names
    with pytest.raises(ValueError, match="duplicate entity spec"):
        register_inbound(inbound_registry)


def test_scorecard_defaults_and_lifecycle(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    card = create_record(
        store,
        inbound_registry,
        "supplier-scorecard",
        {
            "code": "sc-dec",
            "party_id": ids["supplier_id"],
            "facility_id": ids["facility_id"],
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
        },
    )
    assert card["code"] == "SC-DEC"
    assert card["status"] == "draft"
    assert card["grade"] == "ungraded"
    assert card["material_id"] is None
    assert card["load_count"] == 0
    assert card["net_kg"] == 0
    assert card["contamination_bp"] == 0
    assert card["acceptance_bp"] == 0
    card_id = int(str(card["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "supplier-scorecard", card_id, "superseded")
    published = transition_record(
        store, inbound_registry, "supplier-scorecard", card_id, "published"
    )
    assert published["status"] == "published"
    with pytest.raises(TransitionError, match="status changes via transition"):
        update_record(store, inbound_registry, "supplier-scorecard", card_id, {"status": "void"})
    superseded = transition_record(
        store, inbound_registry, "supplier-scorecard", card_id, "superseded"
    )
    assert superseded["status"] == "superseded"
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "supplier-scorecard", card_id, "published")


def test_scorecard_rejects_bad_grade_and_missing_party(
    store: Store, inbound_registry: SpecRegistry
) -> None:
    ids = seed_plant(store, inbound_registry)
    base = {
        "facility_id": ids["facility_id"],
        "period_start": "2026-12-01",
        "period_end": "2026-12-31",
    }
    with pytest.raises(ValidationError, match="grade must be one of"):
        create_record(
            store,
            inbound_registry,
            "supplier-scorecard",
            {**base, "code": "SC-BAD", "party_id": ids["supplier_id"], "grade": "e"},
        )
    with pytest.raises(ValidationError, match="references missing party"):
        create_record(
            store,
            inbound_registry,
            "supplier-scorecard",
            {**base, "code": "SC-BAD2", "party_id": 999},
        )
    with pytest.raises(ValidationError, match="contamination_bp must be at most 10000"):
        create_record(
            store,
            inbound_registry,
            "supplier-scorecard",
            {**base, "code": "SC-BAD3", "party_id": ids["supplier_id"], "contamination_bp": 10001},
        )
    assert list_records(store, inbound_registry, "supplier-scorecard") == []


def test_audit_defaults_and_lifecycle(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    audit = create_record(
        store,
        inbound_registry,
        "contamination-audit",
        {
            "code": "AUD-DEC",
            "facility_id": ids["facility_id"],
            "party_id": ids["supplier_id"],
            "material_id": ids["material_id"],
            "auditor": "J. Hart",
            "scheduled_on": "2026-12-10",
        },
    )
    assert audit["status"] == "scheduled"
    assert audit["started_on"] == ""
    assert audit["completed_on"] == ""
    assert audit["sample_count"] == 0
    assert audit["finding_count"] == 0
    audit_id = int(str(audit["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "contamination-audit", audit_id, "completed")
    started = transition_record(
        store, inbound_registry, "contamination-audit", audit_id, "in_progress"
    )
    assert started["status"] == "in_progress"
    done = transition_record(store, inbound_registry, "contamination-audit", audit_id, "completed")
    assert done["status"] == "completed"
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "contamination-audit", audit_id, "cancelled")


def test_audit_cancel_and_missing_facility(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    audit = create_record(
        store,
        inbound_registry,
        "contamination-audit",
        {
            "code": "AUD-JAN",
            "facility_id": ids["facility_id"],
            "auditor": "J. Hart",
            "scheduled_on": "2027-01-10",
        },
    )
    assert audit["party_id"] is None
    assert audit["material_id"] is None
    cancelled = transition_record(
        store, inbound_registry, "contamination-audit", int(str(audit["id"])), "cancelled"
    )
    assert cancelled["status"] == "cancelled"
    with pytest.raises(ValidationError, match="references missing facility"):
        create_record(
            store,
            inbound_registry,
            "contamination-audit",
            {
                "code": "AUD-BAD",
                "facility_id": 999,
                "auditor": "J. Hart",
                "scheduled_on": "2027-01-10",
            },
        )


def make_load(
    store: Store,
    registry: SpecRegistry,
    ids: dict[str, int],
    code: str,
    *,
    contamination_bp: int = 400,
    net_kg: int = 10_000,
    status: str = "accepted",
    arrived_on: str = "2026-12-01",
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "load",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "party_id": ids["supplier_id"],
            "material_id": ids["material_id"],
            "gross_kg": net_kg + 12_000,
            "tare_kg": 12_000,
            "net_kg": net_kg,
            "contamination_bp": contamination_bp,
            "arrived_on": arrived_on,
            "status": status,
        },
    )


def make_audit(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "contamination-audit",
        {
            "code": "AUD-1",
            "facility_id": ids["facility_id"],
            "auditor": "J. Hart",
            "scheduled_on": "2026-12-10",
        },
    )
