"""Inbound quality entity specs: defaults, references, lifecycles."""

import pytest

from sortmark.app import build_registry
from sortmark.domain_inbound import register_inbound
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, list_records, row_int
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
    assert [version for version, _ in INBOUND_MIGRATIONS] == [18, 19, 20]
    assert store.migrate(INBOUND_MIGRATIONS) == []
    tables = store.table_names()
    assert "supplier_scorecards" in tables
    assert "contamination_audits" in tables
    assert "audit_findings" in tables
    assert "rejection_appeals" in tables
    assert "sampling_plans" in tables
    assert "sampling_events" in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_inbound_entities(store: Store, inbound_registry: SpecRegistry) -> None:
    names = inbound_registry.names()
    for name in (
        "supplier-scorecard",
        "contamination-audit",
        "audit-finding",
        "rejection-appeal",
        "sampling-plan",
        "sampling-event",
    ):
        assert name in names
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
    load = create_record(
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
        },
    )
    if status == "received":
        return load
    return transition_record(store, registry, "load", row_int(load, "id"), status)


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


def test_finding_lifecycle(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    audit = make_audit(store, inbound_registry, ids)
    load = make_load(store, inbound_registry, ids, "LD-1", contamination_bp=3200, status="rejected")
    finding = create_record(
        store,
        inbound_registry,
        "audit-finding",
        {
            "code": "FND-1",
            "audit_id": int(str(audit["id"])),
            "load_id": int(str(load["id"])),
            "category": "contamination",
            "severity": "critical",
            "title": "Prohibited items in load",
            "due_on": "2026-12-20",
        },
    )
    assert finding["status"] == "open"
    assert finding["sample_id"] is None
    assert finding["corrective_action"] == ""
    assert finding["closed_on"] == ""
    finding_id = int(str(finding["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "audit-finding", finding_id, "closed")
    for target in ("acknowledged", "corrected", "acknowledged", "corrected", "verified", "closed"):
        finding = transition_record(store, inbound_registry, "audit-finding", finding_id, target)
    assert finding["status"] == "closed"
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "audit-finding", finding_id, "open")


def test_finding_escalation_and_bad_category(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    audit = make_audit(store, inbound_registry, ids)
    finding = create_record(
        store,
        inbound_registry,
        "audit-finding",
        {
            "code": "FND-2",
            "audit_id": int(str(audit["id"])),
            "category": "documentation",
            "title": "Missing transfer notes",
            "due_on": "2026-12-20",
        },
    )
    assert finding["severity"] == "minor"
    finding_id = int(str(finding["id"]))
    escalated = transition_record(store, inbound_registry, "audit-finding", finding_id, "escalated")
    assert escalated["status"] == "escalated"
    corrected = transition_record(store, inbound_registry, "audit-finding", finding_id, "corrected")
    assert corrected["status"] == "corrected"
    with pytest.raises(ValidationError, match="category must be one of"):
        create_record(
            store,
            inbound_registry,
            "audit-finding",
            {
                "code": "FND-3",
                "audit_id": int(str(audit["id"])),
                "category": "smell",
                "title": "Odour",
                "due_on": "2026-12-20",
            },
        )
    with pytest.raises(ValidationError, match="references missing contamination-audit"):
        create_record(
            store,
            inbound_registry,
            "audit-finding",
            {
                "code": "FND-4",
                "audit_id": 999,
                "category": "other",
                "title": "Orphan",
                "due_on": "2026-12-20",
            },
        )


def test_appeal_defaults_and_lifecycle(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    load = make_load(store, inbound_registry, ids, "LD-2", contamination_bp=3200, status="rejected")
    appeal = create_record(
        store,
        inbound_registry,
        "rejection-appeal",
        {
            "code": "APL-1",
            "load_id": int(str(load["id"])),
            "party_id": ids["supplier_id"],
            "grounds": "Sample was not representative",
            "fee_cents": 12_500,
            "lodged_on": "2026-12-05",
        },
    )
    assert appeal["status"] == "submitted"
    assert appeal["outcome"] == "pending"
    assert appeal["reversal_cents"] == 0
    assert appeal["reversal_bp"] == 0
    assert appeal["decided_on"] == ""
    appeal_id = int(str(appeal["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "rejection-appeal", appeal_id, "decided")
    review = transition_record(
        store, inbound_registry, "rejection-appeal", appeal_id, "under_review"
    )
    assert review["status"] == "under_review"
    decided = transition_record(store, inbound_registry, "rejection-appeal", appeal_id, "decided")
    assert decided["status"] == "decided"
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "rejection-appeal", appeal_id, "withdrawn")


def test_appeal_withdraw_and_bad_outcome(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    load = make_load(store, inbound_registry, ids, "LD-3", contamination_bp=3200, status="rejected")
    appeal = create_record(
        store,
        inbound_registry,
        "rejection-appeal",
        {
            "code": "APL-2",
            "load_id": int(str(load["id"])),
            "party_id": ids["supplier_id"],
            "grounds": "Weighbridge error",
            "lodged_on": "2026-12-05",
        },
    )
    withdrawn = transition_record(
        store, inbound_registry, "rejection-appeal", int(str(appeal["id"])), "withdrawn"
    )
    assert withdrawn["status"] == "withdrawn"
    with pytest.raises(ValidationError, match="outcome must be one of"):
        create_record(
            store,
            inbound_registry,
            "rejection-appeal",
            {
                "code": "APL-3",
                "load_id": int(str(load["id"])),
                "party_id": ids["supplier_id"],
                "grounds": "x",
                "outcome": "maybe",
                "lodged_on": "2026-12-05",
            },
        )
    with pytest.raises(ValidationError, match="fee_cents must be at least 0"):
        create_record(
            store,
            inbound_registry,
            "rejection-appeal",
            {
                "code": "APL-4",
                "load_id": int(str(load["id"])),
                "party_id": ids["supplier_id"],
                "grounds": "x",
                "fee_cents": -1,
                "lodged_on": "2026-12-05",
            },
        )


def make_plan(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "sampling-plan",
        {
            "code": "PLAN-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "expected_period_kg": 120_000,
        },
    )


def test_sampling_plan_defaults_and_lifecycle(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    plan = make_plan(store, inbound_registry, ids)
    assert plan["status"] == "draft"
    assert plan["party_id"] is None
    assert plan["period_days"] == 30
    assert plan["sample_kg"] == 0
    assert plan["samples_per_period"] == 0
    assert plan["interval_days"] == 0
    plan_id = int(str(plan["id"]))
    active = transition_record(store, inbound_registry, "sampling-plan", plan_id, "active")
    assert active["status"] == "active"
    retired = transition_record(store, inbound_registry, "sampling-plan", plan_id, "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "sampling-plan", plan_id, "active")
    with pytest.raises(ValidationError, match="period_days must be at least 1"):
        create_record(
            store,
            inbound_registry,
            "sampling-plan",
            {
                "code": "PLAN-BAD",
                "facility_id": ids["facility_id"],
                "material_id": ids["material_id"],
                "period_days": 0,
            },
        )


def test_sampling_event_lifecycle(store: Store, inbound_registry: SpecRegistry) -> None:
    ids = seed_plant(store, inbound_registry)
    plan = make_plan(store, inbound_registry, ids)
    load = make_load(store, inbound_registry, ids, "LD-4")
    event = create_record(
        store,
        inbound_registry,
        "sampling-event",
        {
            "code": "EVT-1",
            "plan_id": int(str(plan["id"])),
            "load_id": int(str(load["id"])),
            "due_on": "2026-12-03",
        },
    )
    assert event["status"] == "due"
    assert event["sample_id"] is None
    assert event["collected_on"] == ""
    event_id = int(str(event["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, inbound_registry, "sampling-event", event_id, "verified")
    collected = transition_record(store, inbound_registry, "sampling-event", event_id, "collected")
    assert collected["status"] == "collected"
    verified = transition_record(store, inbound_registry, "sampling-event", event_id, "verified")
    assert verified["status"] == "verified"
    missed = create_record(
        store,
        inbound_registry,
        "sampling-event",
        {"code": "EVT-2", "plan_id": int(str(plan["id"])), "due_on": "2026-12-04"},
    )
    missed_id = int(str(missed["id"]))
    assert (
        transition_record(store, inbound_registry, "sampling-event", missed_id, "missed")["status"]
        == "missed"
    )
    assert (
        transition_record(store, inbound_registry, "sampling-event", missed_id, "waived")["status"]
        == "waived"
    )
    with pytest.raises(ValidationError, match="references missing sampling-plan"):
        create_record(
            store,
            inbound_registry,
            "sampling-event",
            {"code": "EVT-3", "plan_id": 999, "due_on": "2026-12-04"},
        )
