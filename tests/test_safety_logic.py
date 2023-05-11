from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_safety import register_safety
from sortmark.errors import ValidationError
from sortmark.safety import (
    incident_severity_score,
    risk_band,
    risk_score,
    severity_band,
)
from sortmark.schema_safety import SAFETY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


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
