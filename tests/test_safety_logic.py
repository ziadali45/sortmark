import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.cli_safety import add_safety_commands
from sortmark.domain_safety import register_safety
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_record
from sortmark.safety import (
    active_lockout,
    apply_lockout,
    approve_risk_assessment,
    assess_risk,
    close_permit,
    complete_incident_action,
    create_incident_action,
    expire_permits,
    expire_risk_assessments,
    incident_severity_score,
    issue_permit,
    open_action_count,
    overdue_actions_sweep,
    permit_blockers,
    release_lockout,
    report_hazard,
    resolve_incident,
    risk_band,
    risk_score,
    severity_band,
)
from sortmark.safety_reports import (
    active_lockouts,
    complete_inspection,
    complete_training,
    conduct_drill,
    drill_compliance_bp,
    drill_compliance_by_facility,
    expire_trainings,
    hazard_status_totals,
    inspection_score_bp,
    inspection_scores_by_facility,
    issue_ppe,
    overdue_drills_sweep,
    overdue_incident_actions,
    permit_status_totals,
    permits_expiring,
    ppe_cost_by_item,
    return_ppe,
    risk_band_totals,
    safety_summary,
    trainings_expiring,
)
from sortmark.schema_safety import SAFETY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_safety_specs import seed_base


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


def test_risk_score_and_band_exact_values() -> None:
    assert risk_score(1, 1) == 1
    assert risk_score(2, 2) == 4
    assert risk_score(3, 3) == 9
    assert risk_score(4, 4) == 16
    assert risk_score(5, 5) == 25
    assert risk_score(2, 5) == 10
    assert risk_band(1) == "low"
    assert risk_band(4) == "low"
    assert risk_band(5) == "medium"
    assert risk_band(9) == "medium"
    assert risk_band(10) == "high"
    assert risk_band(16) == "high"
    assert risk_band(17) == "extreme"
    assert risk_band(25) == "extreme"
    with pytest.raises(ValidationError):
        risk_score(0, 3)
    with pytest.raises(ValidationError):
        risk_score(3, 6)
    with pytest.raises(ValidationError):
        risk_band(0)
    with pytest.raises(ValidationError):
        risk_band(26)


def test_incident_severity_score_exact_values() -> None:
    assert incident_severity_score("minor") == 10
    assert incident_severity_score("major") == 40
    assert incident_severity_score("critical") == 100
    # Major + 2 injuries x15 + 5 lost days x2 = 40 + 30 + 10.
    assert incident_severity_score("major", injuries=2, lost_days=5) == 80
    # Minor + 1 injury + 3 lost days = 10 + 15 + 6.
    assert incident_severity_score("minor", injuries=1, lost_days=3) == 31
    # Near miss, no injury: half the base, floored, plus lost days.
    assert incident_severity_score("major", near_miss=True) == 20
    assert incident_severity_score("minor", near_miss=True, lost_days=2) == 9
    # A near miss that still injured someone scores in full.
    assert incident_severity_score("major", injuries=1, near_miss=True) == 55
    # Cap: critical + 10 injuries + 30 days would be 310, capped 200.
    assert incident_severity_score("critical", injuries=10, lost_days=30) == 200
    assert severity_band(0) == "minor"
    assert severity_band(24) == "minor"
    assert severity_band(25) == "major"
    assert severity_band(74) == "major"
    assert severity_band(75) == "critical"
    assert severity_band(149) == "critical"
    assert severity_band(150) == "catastrophic"
    with pytest.raises(ValidationError):
        incident_severity_score("severe")
    with pytest.raises(ValidationError):
        incident_severity_score("major", injuries=-1)
    with pytest.raises(ValidationError):
        severity_band(-1)


def _permit_values(ids: dict[str, int], code: str) -> dict[str, object]:
    return {
        "code": code,
        "facility_id": ids["facility_id"],
        "equipment_id": ids["equipment_id"],
        "holder_user_id": ids["user_id"],
        "permit_type": "hot_work",
        "title": "Weld baler frame",
        "valid_from": "2026-12-28",
        "valid_to": "2026-12-30",
    }


def test_issue_permit_activates_and_stamps(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    permit = issue_permit(store, registry, _permit_values(ids, "PTW1"))
    assert permit["status"] == "active"
    assert permit["issued_on"] == "2026-12-28"
    assert permit["closed_on"] == ""
    assert permit_blockers(permit, "2026-12-28") == ()
    assert permit_blockers(permit, "2026-12-30") == ()
    early = permit_blockers(permit, "2026-12-27")
    assert early == ("permit PTW1 is not valid until 2026-12-28",)
    late = permit_blockers(permit, "2026-12-31")
    assert late == ("permit PTW1 expired 2026-12-30",)
    closed = close_permit(store, registry, int(str(permit["id"])), closed_on="2026-12-29")
    assert closed["status"] == "closed"
    assert closed["closed_on"] == "2026-12-29"
    blockers = permit_blockers(closed, "2026-12-29")
    assert blockers == ("permit PTW1 is closed, not active",)


def test_issue_permit_refuses_overlap_and_bad_window(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    issue_permit(store, registry, _permit_values(ids, "PTW1"))
    with pytest.raises(ConflictError):
        issue_permit(store, registry, _permit_values(ids, "PTW2"))
    other_type = {**_permit_values(ids, "PTW3"), "permit_type": "electrical"}
    assert issue_permit(store, registry, other_type)["status"] == "active"
    later = {
        **_permit_values(ids, "PTW4"),
        "valid_from": "2026-12-31",
        "valid_to": "2027-01-02",
    }
    assert issue_permit(store, registry, later)["status"] == "active"
    backwards = {
        **_permit_values(ids, "PTW5"),
        "permit_type": "lifting",
        "valid_from": "2027-01-10",
        "valid_to": "2027-01-09",
    }
    with pytest.raises(ValidationError):
        issue_permit(store, registry, backwards)
    wrong_plant = {
        **_permit_values(ids, "PTW6"),
        "permit_type": "lifting",
        "equipment_id": ids["other_equipment_id"],
    }
    with pytest.raises(ConflictError):
        issue_permit(store, registry, wrong_plant)
    # Nothing from the refused issues was written.
    codes = [row["code"] for row in store.query("SELECT code FROM safety_permits ORDER BY code")]
    assert codes == ["PTW1", "PTW3", "PTW4"]


def test_expire_permits_sweep(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    issue_permit(store, registry, _permit_values(ids, "PTW1"))
    long_values = {
        **_permit_values(ids, "PTW2"),
        "permit_type": "electrical",
        "valid_to": "2027-03-31",
    }
    issue_permit(store, registry, long_values)
    assert expire_permits(store, registry, on_date="2026-12-30") == []
    expired = expire_permits(store, registry, on_date="2026-12-31")
    assert [row["code"] for row in expired] == ["PTW1"]
    assert expired[0]["status"] == "expired"
    assert expire_permits(store, registry, on_date="2027-01-01") == []
    still = get_record(store, registry, "safety-permit", int(str(expired[0]["id"])))
    assert still["status"] == "expired"


def test_assess_risk_computes_score_and_band(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    assessment = assess_risk(
        store,
        registry,
        {
            "code": "RA1",
            "facility_id": ids["facility_id"],
            "equipment_id": ids["equipment_id"],
            "assessor_user_id": ids["assessor_id"],
            "title": "Baler wire handling",
            "likelihood": 3,
            "consequence": 4,
            "assessed_on": "2026-12-28",
            "review_on": "2027-06-28",
        },
    )
    assert assessment["risk_score"] == 12
    assert assessment["band"] == "high"
    assert assessment["status"] == "draft"
    approved = approve_risk_assessment(
        store, registry, int(str(assessment["id"])), on_date="2026-12-29"
    )
    assert approved["status"] == "approved"
    assert expire_risk_assessments(store, registry, on_date="2027-06-28") == []
    expired = expire_risk_assessments(store, registry, on_date="2027-06-29")
    assert [row["code"] for row in expired] == ["RA1"]
    stale = assess_risk(
        store,
        registry,
        {
            "code": "RA2",
            "facility_id": ids["facility_id"],
            "assessor_user_id": ids["assessor_id"],
            "title": "Roof access",
            "likelihood": 2,
            "consequence": 5,
            "assessed_on": "2026-01-10",
            "review_on": "2026-07-10",
        },
    )
    assert stale["risk_score"] == 10
    assert stale["band"] == "high"
    with pytest.raises(ConflictError):
        approve_risk_assessment(store, registry, int(str(stale["id"])), on_date="2026-12-29")
    with pytest.raises(ValidationError):
        assess_risk(
            store,
            registry,
            {
                "code": "RA3",
                "facility_id": ids["facility_id"],
                "assessor_user_id": ids["assessor_id"],
                "title": "Bad dates",
                "likelihood": 1,
                "consequence": 1,
                "assessed_on": "2026-12-28",
                "review_on": "2026-12-28",
            },
        )


def test_report_hazard_checks_linked_assessment(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    assessment = assess_risk(
        store,
        registry,
        {
            "code": "RA1",
            "facility_id": ids["facility_id"],
            "assessor_user_id": ids["assessor_id"],
            "title": "Wire handling",
            "likelihood": 3,
            "consequence": 4,
            "assessed_on": "2026-12-28",
            "review_on": "2027-06-28",
        },
    )
    hazard = report_hazard(
        store,
        registry,
        {
            "code": "HZ1",
            "facility_id": ids["facility_id"],
            "equipment_id": ids["equipment_id"],
            "risk_assessment_id": int(str(assessment["id"])),
            "title": "Unguarded wire spool",
            "category": "mechanical",
            "severity": "major",
            "identified_on": "2026-12-28",
        },
    )
    assert hazard["status"] == "identified"
    with pytest.raises(ConflictError):
        report_hazard(
            store,
            registry,
            {
                "code": "HZ2",
                "facility_id": ids["other_facility_id"],
                "risk_assessment_id": int(str(assessment["id"])),
                "title": "Wrong plant",
                "identified_on": "2026-12-28",
            },
        )
    with pytest.raises(ConflictError):
        report_hazard(
            store,
            registry,
            {
                "code": "HZ3",
                "facility_id": ids["facility_id"],
                "equipment_id": ids["other_equipment_id"],
                "title": "Wrong machine",
                "identified_on": "2026-12-28",
            },
        )
    codes = [row["code"] for row in store.query("SELECT code FROM hazards ORDER BY code")]
    assert codes == ["HZ1"]


def test_incident_action_lifecycle_and_sweep(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    first = create_incident_action(
        store,
        registry,
        {
            "code": "ACT1",
            "incident_id": ids["incident_id"],
            "owner_user_id": ids["user_id"],
            "title": "Replace wire guard",
            "priority": "high",
            "due_on": "2027-01-05",
        },
    )
    second = create_incident_action(
        store,
        registry,
        {
            "code": "ACT2",
            "incident_id": ids["incident_id"],
            "owner_user_id": ids["assessor_id"],
            "title": "Brief wire crew",
            "due_on": "2027-01-20",
        },
    )
    assert open_action_count(store, ids["incident_id"]) == 2
    with pytest.raises(ConflictError):
        resolve_incident(store, registry, ids["incident_id"])
    assert overdue_actions_sweep(store, registry, on_date="2027-01-05") == []
    swept = overdue_actions_sweep(store, registry, on_date="2027-01-06")
    assert [row["code"] for row in swept] == ["ACT1"]
    assert swept[0]["status"] == "overdue"
    done = complete_incident_action(
        store, registry, int(str(first["id"])), completed_on="2027-01-07"
    )
    assert done["status"] == "done"
    assert done["completed_on"] == "2027-01-07"
    assert open_action_count(store, ids["incident_id"]) == 1
    complete_incident_action(store, registry, int(str(second["id"])), completed_on="2027-01-18")
    assert open_action_count(store, ids["incident_id"]) == 0
    resolved = resolve_incident(store, registry, ids["incident_id"])
    assert resolved["status"] == "resolved"
    with pytest.raises(ValidationError):
        create_incident_action(
            store,
            registry,
            {
                "code": "ACT3",
                "incident_id": ids["incident_id"],
                "owner_user_id": ids["user_id"],
                "title": "Too early",
                "due_on": "2026-12-19",
            },
        )


def test_incident_action_refuses_closed_incident(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    transition_record(store, registry, "incident", ids["incident_id"], "resolved")
    transition_record(store, registry, "incident", ids["incident_id"], "closed")
    with pytest.raises(ConflictError):
        create_incident_action(
            store,
            registry,
            {
                "code": "ACT1",
                "incident_id": ids["incident_id"],
                "owner_user_id": ids["user_id"],
                "title": "Late work",
                "due_on": "2027-02-01",
            },
        )
    assert open_action_count(store, ids["incident_id"]) == 0


def test_lockout_moves_equipment_and_refuses_second_lock(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    lockout = apply_lockout(
        store,
        registry,
        {
            "code": "LOTO1",
            "equipment_id": ids["equipment_id"],
            "applied_by_user_id": ids["user_id"],
            "reason": "Wire guard refit",
            "applied_on": "2026-12-28",
        },
    )
    assert lockout["status"] == "applied"
    equipment = get_record(store, registry, "equipment", ids["equipment_id"])
    assert equipment["status"] == "maintenance"
    active = active_lockout(store, ids["equipment_id"])
    assert active is not None
    assert active["code"] == "LOTO1"
    with pytest.raises(ConflictError):
        apply_lockout(
            store,
            registry,
            {
                "code": "LOTO2",
                "equipment_id": ids["equipment_id"],
                "applied_by_user_id": ids["assessor_id"],
                "reason": "Second lock",
                "applied_on": "2026-12-29",
            },
        )
    lockout_id = int(str(lockout["id"]))
    with pytest.raises(ValidationError):
        release_lockout(
            store,
            registry,
            lockout_id,
            released_on="2026-12-27",
            released_by="Omar Operator",
        )
    still = get_record(store, registry, "lockout-tagout", lockout_id)
    assert still["status"] == "applied"
    assert still["released_on"] == ""
    released = release_lockout(
        store,
        registry,
        lockout_id,
        released_on="2026-12-30",
        released_by="Omar Operator",
    )
    assert released["status"] == "released"
    assert released["released_on"] == "2026-12-30"
    assert released["released_by"] == "Omar Operator"
    equipment = get_record(store, registry, "equipment", ids["equipment_id"])
    assert equipment["status"] == "operational"
    assert active_lockout(store, ids["equipment_id"]) is None
    with pytest.raises(TransitionError):
        release_lockout(
            store,
            registry,
            lockout_id,
            released_on="2026-12-31",
            released_by="Omar Operator",
        )


def test_inspection_and_drill_bp_exact_values() -> None:
    assert inspection_score_bp(40, 40) == 10000
    assert inspection_score_bp(0, 40) == 0
    assert inspection_score_bp(1, 3) == 3333
    assert inspection_score_bp(37, 40) == 9250
    assert inspection_score_bp(31, 40) == 7750
    with pytest.raises(ValidationError):
        inspection_score_bp(41, 40)
    with pytest.raises(ValidationError):
        inspection_score_bp(0, 0)
    with pytest.raises(ValidationError):
        inspection_score_bp(-1, 40)
    assert drill_compliance_bp(40, 40) == 10000
    assert drill_compliance_bp(34, 40) == 8500
    assert drill_compliance_bp(1, 3) == 3333
    assert drill_compliance_bp(0, 0) == 0
    # Turnout above the roster caps at 10000, never above.
    assert drill_compliance_bp(45, 40) == 10000
    with pytest.raises(ValidationError):
        drill_compliance_bp(-1, 40)


def _inspection(store: Store, registry: SpecRegistry, ids: dict[str, int], code: str) -> int:
    row = create_record(
        store,
        registry,
        "safety-inspection",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "equipment_id": ids["equipment_id"],
            "inspector_user_id": ids["assessor_id"],
            "inspection_type": "monthly",
            "scheduled_on": "2027-01-10",
        },
    )
    inspection_id = int(str(row["id"]))
    transition_record(store, registry, "safety-inspection", inspection_id, "in_progress")
    return inspection_id


def test_complete_inspection_pass_and_fail(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    good_id = _inspection(store, registry, ids, "INSP1")
    result = complete_inspection(
        store,
        registry,
        good_id,
        completed_on="2027-01-10",
        items_total=40,
        items_passed=37,
    )
    assert result["score_bp"] == 9250
    assert result["passed"] is True
    assert result["hazard"] is None
    inspection = result["inspection"]
    assert isinstance(inspection, dict)
    assert inspection["status"] == "completed"
    assert inspection["score_bp"] == 9250
    bad_id = _inspection(store, registry, ids, "INSP2")
    failed = complete_inspection(
        store,
        registry,
        bad_id,
        completed_on="2027-01-11",
        items_total=40,
        items_passed=18,
    )
    # 18/40 = 4500 bp: below the 5000 critical line, major hazard.
    assert failed["score_bp"] == 4500
    assert failed["passed"] is False
    hazard = failed["hazard"]
    assert isinstance(hazard, dict)
    assert hazard["code"] == "INSP2-HZ"
    assert hazard["severity"] == "major"
    assert hazard["status"] == "identified"
    assert hazard["facility_id"] == ids["facility_id"]
    assert hazard["equipment_id"] == ids["equipment_id"]
    mid_id = _inspection(store, registry, ids, "INSP3")
    mid = complete_inspection(
        store,
        registry,
        mid_id,
        completed_on="2027-01-12",
        items_total=40,
        items_passed=31,
    )
    assert mid["score_bp"] == 7750
    assert mid["passed"] is False
    mid_hazard = mid["hazard"]
    assert isinstance(mid_hazard, dict)
    assert mid_hazard["severity"] == "minor"


def test_complete_inspection_rolls_back_on_hazard_conflict(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    inspection_id = _inspection(store, registry, ids, "INSP1")
    # Occupy the hazard code the failing completion would raise.
    create_record(
        store,
        registry,
        "hazard",
        {
            "code": "INSP1-HZ",
            "facility_id": ids["facility_id"],
            "title": "Already filed",
            "identified_on": "2027-01-09",
        },
    )
    with pytest.raises(ConflictError):
        complete_inspection(
            store,
            registry,
            inspection_id,
            completed_on="2027-01-10",
            items_total=40,
            items_passed=10,
        )
    # The whole completion rolled back: still in progress, no score.
    inspection = get_record(store, registry, "safety-inspection", inspection_id)
    assert inspection["status"] == "in_progress"
    assert inspection["completed_on"] == ""
    assert inspection["items_total"] == 0
    assert inspection["score_bp"] == 0
    hazards = store.query("SELECT code FROM hazards ORDER BY code")
    assert [row["code"] for row in hazards] == ["INSP1-HZ"]


def test_drill_conduct_and_overdue_sweep(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    drill = create_record(
        store,
        registry,
        "safety-drill",
        {
            "code": "DRILL1",
            "facility_id": ids["facility_id"],
            "drill_type": "fire",
            "scheduled_on": "2027-01-15",
            "expected_participants": 40,
        },
    )
    assert overdue_drills_sweep(store, registry, on_date="2027-01-15") == []
    swept = overdue_drills_sweep(store, registry, on_date="2027-01-16")
    assert [row["code"] for row in swept] == ["DRILL1"]
    conducted = conduct_drill(
        store,
        registry,
        int(str(drill["id"])),
        conducted_on="2027-01-20",
        participants=34,
    )
    assert conducted["status"] == "conducted"
    assert conducted["participants"] == 34
    assert conducted["compliance_bp"] == 8500
    assert conducted["conducted_on"] == "2027-01-20"
    with pytest.raises(TransitionError):
        conduct_drill(
            store,
            registry,
            int(str(drill["id"])),
            conducted_on="2027-01-21",
            participants=40,
        )


def test_issue_and_return_ppe_exact_total(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    issue = issue_ppe(
        store,
        registry,
        {
            "code": "PPE1",
            "user_id": ids["user_id"],
            "facility_id": ids["facility_id"],
            "item": "gloves",
            "quantity": 12,
            "unit_cost_cents": 349,
            "issued_on": "2026-12-28",
            "expires_on": "2027-06-28",
        },
    )
    assert issue["total_cents"] == 4188  # 12 x 349 cents exactly
    assert issue["status"] == "issued"
    returned = return_ppe(store, registry, int(str(issue["id"])), returned_on="2027-02-01")
    assert returned["status"] == "returned"
    assert returned["returned_on"] == "2027-02-01"
    with pytest.raises(ValidationError):
        issue_ppe(
            store,
            registry,
            {
                "code": "PPE2",
                "user_id": ids["user_id"],
                "item": "boots",
                "quantity": 0,
                "issued_on": "2026-12-28",
            },
        )
    with pytest.raises(ValidationError):
        issue_ppe(
            store,
            registry,
            {
                "code": "PPE3",
                "user_id": ids["user_id"],
                "item": "boots",
                "issued_on": "2026-12-28",
                "expires_on": "2026-12-27",
            },
        )
    invited = create_record(
        store,
        registry,
        "user",
        {
            "code": "NEW1",
            "name": "New Starter",
            "email": "new@example.com",
            "facility_id": ids["facility_id"],
        },
    )
    with pytest.raises(ConflictError):
        issue_ppe(
            store,
            registry,
            {
                "code": "PPE4",
                "user_id": int(str(invited["id"])),
                "item": "helmet",
                "issued_on": "2026-12-28",
            },
        )


def test_complete_training_pass_fail_and_expiry(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    training = create_record(
        store,
        registry,
        "safety-training",
        {"code": "TRN1", "user_id": ids["user_id"], "course": "lockout_tagout"},
    )
    done = complete_training(
        store,
        registry,
        int(str(training["id"])),
        completed_on="2026-12-28",
        expires_on="2027-12-28",
        score_bp=9250,
    )
    assert done["status"] == "completed"
    assert done["score_bp"] == 9250
    assert expire_trainings(store, registry, on_date="2027-12-28") == []
    expired = expire_trainings(store, registry, on_date="2027-12-29")
    assert [row["code"] for row in expired] == ["TRN1"]
    weak = create_record(
        store,
        registry,
        "safety-training",
        {"code": "TRN2", "user_id": ids["user_id"], "course": "first_aid"},
    )
    failed = complete_training(
        store,
        registry,
        int(str(weak["id"])),
        completed_on="2026-12-28",
        expires_on="2027-12-28",
        score_bp=6999,
    )
    assert failed["status"] == "failed"  # one bp below the 7000 pass mark
    assert failed["score_bp"] == 6999
    with pytest.raises(ValidationError):
        complete_training(
            store,
            registry,
            int(str(weak["id"])),
            completed_on="2027-01-10",
            expires_on="2027-01-10",
            score_bp=8000,
        )


def test_safety_reports_exact_aggregates(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    issue_permit(store, registry, _permit_values(ids, "PTW1"))
    assessment = assess_risk(
        store,
        registry,
        {
            "code": "RA1",
            "facility_id": ids["facility_id"],
            "assessor_user_id": ids["assessor_id"],
            "title": "Wire handling",
            "likelihood": 3,
            "consequence": 4,
            "assessed_on": "2026-12-28",
            "review_on": "2027-06-28",
        },
    )
    approve_risk_assessment(store, registry, int(str(assessment["id"])), on_date="2026-12-29")
    create_incident_action(
        store,
        registry,
        {
            "code": "ACT1",
            "incident_id": ids["incident_id"],
            "owner_user_id": ids["user_id"],
            "title": "Replace guard",
            "priority": "high",
            "due_on": "2027-01-05",
        },
    )
    apply_lockout(
        store,
        registry,
        {
            "code": "LOTO1",
            "equipment_id": ids["equipment_id"],
            "applied_by_user_id": ids["user_id"],
            "reason": "Guard refit",
            "applied_on": "2026-12-28",
        },
    )
    issue_ppe(
        store,
        registry,
        {
            "code": "PPE1",
            "user_id": ids["user_id"],
            "item": "gloves",
            "quantity": 12,
            "unit_cost_cents": 349,
            "issued_on": "2026-12-28",
        },
    )
    assert permit_status_totals(store) == [{"status": "active", "permits": 1}]
    expiring = permits_expiring(store, on_date="2026-12-28", within_days=7)
    assert [(row["code"], row["days_left"]) for row in expiring] == [("PTW1", 2)]
    assert permits_expiring(store, on_date="2026-12-20", within_days=7) == []
    overdue = overdue_incident_actions(store, on_date="2027-01-08")
    assert [(row["code"], row["days_overdue"]) for row in overdue] == [("ACT1", 3)]
    assert risk_band_totals(store) == [{"band": "high", "assessments": 1, "peak_score": 12}]
    assert hazard_status_totals(store) == []
    lockouts = active_lockouts(store)
    assert [(row["code"], row["equipment_code"]) for row in lockouts] == [("LOTO1", "BALER1")]
    assert ppe_cost_by_item(store) == [
        {"item": "gloves", "issues": 1, "quantity": 12, "total_cents": 4188}
    ]
    summary = safety_summary(store, on_date="2027-01-08")
    assert summary == {
        "on_date": "2027-01-08",
        "active_permits": 1,
        "permits_expiring_7d": 0,
        "overdue_actions": 1,
        "uncontrolled_hazards": 0,
        "active_lockouts": 1,
        "overdue_drills": 0,
        "trainings_expiring_30d": 0,
        "approved_risk_assessments": 1,
    }


def test_facility_score_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    for code, passed in (("INSP1", 37), ("INSP2", 31)):
        inspection_id = _inspection(store, registry, ids, code)
        complete_inspection(
            store,
            registry,
            inspection_id,
            completed_on="2027-01-10",
            items_total=40,
            items_passed=passed,
        )
    rows = inspection_scores_by_facility(store)
    assert len(rows) == 1
    # Scores 9250 + 7750 = 17000 over 2 inspections; items 68/80.
    assert rows[0]["inspections"] == 2
    assert rows[0]["average_score_bp"] == 8500
    assert rows[0]["item_pass_bp"] == 8500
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
    conduct_drill(
        store,
        registry,
        int(str(drill["id"])),
        conducted_on="2027-01-15",
        participants=34,
    )
    drills = drill_compliance_by_facility(store)
    assert drills[0]["drills"] == 1
    assert drills[0]["compliance_bp"] == 8500
    training = create_record(
        store,
        registry,
        "safety-training",
        {"code": "TRN1", "user_id": ids["user_id"], "course": "fire_warden"},
    )
    complete_training(
        store,
        registry,
        int(str(training["id"])),
        completed_on="2026-12-28",
        expires_on="2027-01-27",
        score_bp=9000,
    )
    expiring = trainings_expiring(store, on_date="2026-12-28", within_days=30)
    assert [(row["code"], row["days_left"]) for row in expiring] == [("TRN1", 30)]


def test_safety_cli_parse_and_handlers(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    parser = argparse.ArgumentParser(prog="sortmark")
    parser.add_argument("--actor", default="cli")
    add_safety_commands(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args(
        [
            "issue-permit",
            "--code",
            "PTW1",
            "--facility-id",
            str(ids["facility_id"]),
            "--equipment-id",
            str(ids["equipment_id"]),
            "--permit-type",
            "hot_work",
            "--title",
            "Weld baler frame",
            "--valid-from",
            "2026-12-28",
            "--valid-to",
            "2026-12-30",
        ]
    )
    permit = args.handler(store, registry, args)
    assert permit["status"] == "active"
    assert permit["code"] == "PTW1"
    score_args = parser.parse_args(["risk-score", "--likelihood", "3", "--consequence", "4"])
    assert score_args.handler(store, registry, score_args) == {
        "risk_score": 12,
        "band": "high",
    }
    severity_args = parser.parse_args(
        ["severity-score", "--severity", "major", "--injuries", "2", "--lost-days", "5"]
    )
    assert severity_args.handler(store, registry, severity_args) == {
        "severity_score": 80,
        "band": "critical",
    }
    report_args = parser.parse_args(["safety-report", "--on", "2026-12-29"])
    report = report_args.handler(store, registry, report_args)
    assert report["summary"]["active_permits"] == 1
    assert report["permit_status"] == [{"status": "active", "permits": 1}]
    with pytest.raises(SystemExit):
        parser.parse_args(["issue-permit", "--code", "PTW2"])
