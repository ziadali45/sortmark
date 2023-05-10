from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_safety import SAFETY_SPECS, register_safety
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records
from sortmark.schema_safety import SAFETY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    register_safety(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "safety.db")
    opened.migrate((*all_migrations(), *SAFETY_MIGRATIONS))
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Two facilities, two users, a party, two machines, an incident."""
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    other = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF2", "name": "South Plant", "city": "Hull"},
    )
    facility_id = int(str(facility["id"]))
    user = create_record(
        store,
        registry,
        "user",
        {
            "code": "OP1",
            "name": "Omar Operator",
            "email": "omar@example.com",
            "facility_id": facility_id,
        },
    )
    transition_record(store, registry, "user", int(str(user["id"])), "active")
    assessor = create_record(
        store,
        registry,
        "user",
        {
            "code": "SAFE1",
            "name": "Sara Safety",
            "email": "sara@example.com",
            "facility_id": facility_id,
        },
    )
    transition_record(store, registry, "user", int(str(assessor["id"])), "active")
    party = create_record(
        store,
        registry,
        "party",
        {"code": "CONT1", "name": "FixIt Contractors", "kind": "supplier"},
    )
    equipment = create_record(
        store,
        registry,
        "equipment",
        {
            "code": "BALER1",
            "facility_id": facility_id,
            "name": "Main baler",
            "kind": "baler",
            "installed_on": "2024-03-01",
        },
    )
    other_equipment = create_record(
        store,
        registry,
        "equipment",
        {
            "code": "SHRED1",
            "facility_id": int(str(other["id"])),
            "name": "South shredder",
            "kind": "shredder",
            "installed_on": "2024-06-15",
        },
    )
    incident = create_record(
        store,
        registry,
        "incident",
        {
            "code": "INC1",
            "facility_id": facility_id,
            "title": "Bale wire snap",
            "severity": "major",
            "reported_on": "2026-12-20",
        },
    )
    return {
        "facility_id": facility_id,
        "other_facility_id": int(str(other["id"])),
        "user_id": int(str(user["id"])),
        "assessor_id": int(str(assessor["id"])),
        "party_id": int(str(party["id"])),
        "equipment_id": int(str(equipment["id"])),
        "other_equipment_id": int(str(other_equipment["id"])),
        "incident_id": int(str(incident["id"])),
    }


def test_safety_specs_register_nine_entities(registry: SpecRegistry) -> None:
    names = tuple(spec.name for spec in SAFETY_SPECS)
    assert names == (
        "safety-permit",
        "incident-action",
        "risk-assessment",
        "hazard",
        "ppe-issue",
        "lockout-tagout",
        "safety-inspection",
        "safety-drill",
        "safety-training",
    )
    for spec in SAFETY_SPECS:
        assert registry.get(spec.name) is spec
        assert spec.status_field == "status"
        assert spec.code_field == "code"
    tables = tuple(spec.table for spec in SAFETY_SPECS)
    assert tables == (
        "safety_permits",
        "incident_actions",
        "risk_assessments",
        "hazards",
        "ppe_issues",
        "lockout_tagouts",
        "safety_inspections",
        "safety_drills",
        "safety_trainings",
    )


def test_safety_migrations_own_versions_24_to_26(store: Store) -> None:
    assert tuple(version for version, _ in SAFETY_MIGRATIONS) == (24, 25, 26)
    applied = store.applied_migrations()
    assert applied[-3:] == [24, 25, 26]
    tables = store.table_names()
    for table in (
        "safety_permits",
        "incident_actions",
        "risk_assessments",
        "hazards",
        "ppe_issues",
        "lockout_tagouts",
        "safety_inspections",
        "safety_drills",
        "safety_trainings",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
    # Re-running migrations is a no-op.
    assert store.migrate((*all_migrations(), *SAFETY_MIGRATIONS)) == []


def test_permit_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    permit = create_record(
        store,
        registry,
        "safety-permit",
        {
            "code": "PTW1",
            "facility_id": ids["facility_id"],
            "equipment_id": ids["equipment_id"],
            "holder_user_id": ids["user_id"],
            "party_id": ids["party_id"],
            "permit_type": "hot_work",
            "title": "Weld baler frame",
            "valid_from": "2026-12-28",
            "valid_to": "2026-12-30",
        },
    )
    assert permit["status"] == "draft"
    assert permit["issued_on"] == ""
    assert permit["closed_on"] == ""
    permit_id = int(str(permit["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "safety-permit", permit_id, "closed")
    active = transition_record(store, registry, "safety-permit", permit_id, "active")
    assert active["status"] == "active"
    suspended = transition_record(store, registry, "safety-permit", permit_id, "suspended")
    assert suspended["status"] == "suspended"
    resumed = transition_record(store, registry, "safety-permit", permit_id, "active")
    assert resumed["status"] == "active"
    closed = transition_record(store, registry, "safety-permit", permit_id, "closed")
    assert closed["status"] == "closed"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "safety-permit", permit_id, "active")
    assert get_by_code(store, registry, "safety-permit", "ptw1")["id"] == permit_id


def test_permit_validation_rejects_bad_values(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base: dict[str, object] = {
        "code": "PTW2",
        "facility_id": ids["facility_id"],
        "title": "Inspect roof",
        "valid_from": "2026-12-28",
        "valid_to": "2026-12-29",
    }
    with pytest.raises(ValidationError):
        create_record(store, registry, "safety-permit", {**base, "permit_type": "diving"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "safety-permit", {**base, "valid_from": "28-12-2026"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "safety-permit", {**base, "facility_id": 9999})
    with pytest.raises(ValidationError):
        create_record(store, registry, "safety-permit", {**base, "code": "bad code!"})
    permit = create_record(store, registry, "safety-permit", base)
    assert permit["permit_type"] == "general"
    assert permit["equipment_id"] is None
    with pytest.raises(TransitionError):
        update_record(
            store, registry, "safety-permit", int(str(permit["id"])), {"status": "active"}
        )


def test_action_and_risk_spec_defaults(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    action = create_record(
        store,
        registry,
        "incident-action",
        {
            "code": "ACT1",
            "incident_id": ids["incident_id"],
            "owner_user_id": ids["user_id"],
            "title": "Replace wire guard",
            "due_on": "2027-01-05",
        },
    )
    assert action["status"] == "open"
    assert action["priority"] == "medium"
    assert action["completed_on"] == ""
    action_id = int(str(action["id"]))
    moved = transition_record(store, registry, "incident-action", action_id, "overdue")
    assert moved["status"] == "overdue"
    back = transition_record(store, registry, "incident-action", action_id, "in_progress")
    assert back["status"] == "in_progress"
    done = transition_record(store, registry, "incident-action", action_id, "done")
    assert done["status"] == "done"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "incident-action", action_id, "open")
    assessment = create_record(
        store,
        registry,
        "risk-assessment",
        {
            "code": "RA1",
            "facility_id": ids["facility_id"],
            "assessor_user_id": ids["assessor_id"],
            "title": "Baler wire handling",
            "assessed_on": "2026-12-28",
            "review_on": "2027-06-28",
        },
    )
    assert assessment["likelihood"] == 1
    assert assessment["consequence"] == 1
    assert assessment["risk_score"] == 0
    assert assessment["band"] == "low"
    assert assessment["status"] == "draft"


def test_risk_matrix_axes_are_bounded(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base: dict[str, object] = {
        "code": "RA2",
        "facility_id": ids["facility_id"],
        "assessor_user_id": ids["assessor_id"],
        "title": "Roof access",
        "assessed_on": "2026-12-28",
        "review_on": "2027-06-28",
    }
    with pytest.raises(ValidationError):
        create_record(store, registry, "risk-assessment", {**base, "likelihood": 0})
    with pytest.raises(ValidationError):
        create_record(store, registry, "risk-assessment", {**base, "likelihood": 6})
    with pytest.raises(ValidationError):
        create_record(store, registry, "risk-assessment", {**base, "consequence": 6})
    with pytest.raises(ValidationError):
        create_record(store, registry, "risk-assessment", {**base, "band": "severe"})
    ok = create_record(
        store,
        registry,
        "risk-assessment",
        {**base, "likelihood": 5, "consequence": 5, "band": "extreme"},
    )
    assert ok["likelihood"] == 5
    assert ok["consequence"] == 5


def test_hazard_ppe_lockout_spec_defaults(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    hazard = create_record(
        store,
        registry,
        "hazard",
        {
            "code": "HZ1",
            "facility_id": ids["facility_id"],
            "equipment_id": ids["equipment_id"],
            "title": "Unguarded wire spool",
            "category": "mechanical",
            "severity": "major",
            "identified_on": "2026-12-28",
        },
    )
    assert hazard["status"] == "identified"
    assert hazard["risk_assessment_id"] is None
    hazard_id = int(str(hazard["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "hazard", hazard_id, "monitoring")
    controlled = transition_record(store, registry, "hazard", hazard_id, "controlled")
    assert controlled["status"] == "controlled"
    monitoring = transition_record(store, registry, "hazard", hazard_id, "monitoring")
    assert monitoring["status"] == "monitoring"
    ppe = create_record(
        store,
        registry,
        "ppe-issue",
        {
            "code": "PPE1",
            "user_id": ids["user_id"],
            "item": "gloves",
            "issued_on": "2026-12-28",
        },
    )
    assert ppe["status"] == "issued"
    assert ppe["quantity"] == 1
    assert ppe["unit_cost_cents"] == 0
    assert ppe["total_cents"] == 0
    lockout = create_record(
        store,
        registry,
        "lockout-tagout",
        {
            "code": "LOTO1",
            "equipment_id": ids["equipment_id"],
            "applied_by_user_id": ids["user_id"],
            "reason": "Wire guard refit",
            "applied_on": "2026-12-28",
        },
    )
    assert lockout["status"] == "applied"
    assert lockout["released_on"] == ""
    released = transition_record(
        store, registry, "lockout-tagout", int(str(lockout["id"])), "released"
    )
    assert released["status"] == "released"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "ppe-issue",
            {
                "code": "PPE2",
                "user_id": ids["user_id"],
                "item": "cape",
                "issued_on": "2026-12-28",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "ppe-issue",
            {
                "code": "PPE3",
                "user_id": ids["user_id"],
                "item": "boots",
                "quantity": 0,
                "issued_on": "2026-12-28",
            },
        )


def test_inspection_drill_training_spec_defaults(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    inspection = create_record(
        store,
        registry,
        "safety-inspection",
        {
            "code": "INSP1",
            "facility_id": ids["facility_id"],
            "inspector_user_id": ids["assessor_id"],
            "scheduled_on": "2027-01-10",
        },
    )
    assert inspection["status"] == "scheduled"
    assert inspection["inspection_type"] == "routine"
    assert inspection["items_total"] == 0
    assert inspection["score_bp"] == 0
    inspection_id = int(str(inspection["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "safety-inspection", inspection_id, "completed")
    started = transition_record(store, registry, "safety-inspection", inspection_id, "in_progress")
    assert started["status"] == "in_progress"
    drill = create_record(
        store,
        registry,
        "safety-drill",
        {
            "code": "DRILL1",
            "facility_id": ids["facility_id"],
            "scheduled_on": "2027-01-15",
            "expected_participants": 40,
        },
    )
    assert drill["status"] == "scheduled"
    assert drill["drill_type"] == "fire"
    assert drill["participants"] == 0
    assert drill["compliance_bp"] == 0
    training = create_record(
        store,
        registry,
        "safety-training",
        {"code": "TRN1", "user_id": ids["user_id"], "course": "lockout_tagout"},
    )
    assert training["status"] == "scheduled"
    assert training["completed_on"] == ""
    assert training["score_bp"] == 0
    training_id = int(str(training["id"]))
    failed = transition_record(store, registry, "safety-training", training_id, "failed")
    assert failed["status"] == "failed"
    retake = transition_record(store, registry, "safety-training", training_id, "scheduled")
    assert retake["status"] == "scheduled"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "safety-training",
            {
                "code": "TRN2",
                "user_id": ids["user_id"],
                "course": "first_aid",
                "score_bp": 10001,
            },
        )
    listed = list_records(store, registry, "safety-drill")
    assert [row["code"] for row in listed] == ["DRILL1"]
