from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_safety import register_safety
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record
from sortmark.safety import (
    close_permit,
    expire_permits,
    incident_severity_score,
    issue_permit,
    permit_blockers,
    risk_band,
    risk_score,
    severity_band,
)
from sortmark.schema_safety import SAFETY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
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
