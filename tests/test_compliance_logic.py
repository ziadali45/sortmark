"""Compliance arithmetic, operations, reports and CLI wiring."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_compliance_specs import compliance_registry, compliance_store

from sortmark.compliance import (
    accreditation_headroom_kg,
    evidence_value_cents,
    evidenced_bp,
    expiry_standing,
    fulfilment_bp,
    shortfall_kg,
    submission_late_days,
    visit_outcome,
)
from sortmark.errors import ValidationError
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    return compliance_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = compliance_store(tmp_path / "compliance-logic.db")
    yield opened
    opened.close()


def test_evidence_value_shortfall_and_shares() -> None:
    assert evidence_value_cents(10_000, 25_000) == 250_000
    assert evidence_value_cents(1_500, 33_333) == 50_000
    assert evidence_value_cents(0, 25_000) == 0
    assert shortfall_kg(12_000, 7_500) == 4_500
    assert shortfall_kg(7_500, 12_000) == 0
    assert evidenced_bp(7_500, 12_000) == 6_250
    assert evidenced_bp(1, 3) == 3_333
    assert evidenced_bp(5, 0) == 0
    assert fulfilment_bp(25_000, 50_000) == 5_000
    assert fulfilment_bp(1, 3) == 3_333
    with pytest.raises(ValidationError):
        evidence_value_cents(-1, 25_000)
    with pytest.raises(ValidationError):
        fulfilment_bp(1, 0)


def test_headroom_expiry_lateness_and_visit_outcome() -> None:
    assert accreditation_headroom_kg(100_000, 30_000) == 70_000
    assert accreditation_headroom_kg(100_000, 100_000) == 0
    assert expiry_standing("2027-01-01", "2026-10-02") == "ok"
    assert expiry_standing("2027-01-01", "2026-10-03") == "expiring"
    assert expiry_standing("2027-01-01", "2027-01-01") == "expiring"
    assert expiry_standing("2027-01-01", "2027-01-02") == "expired"
    assert submission_late_days("2026-04-30", "2026-05-03") == 3
    assert submission_late_days("2026-04-30", "2026-04-30") == 0
    assert submission_late_days("2026-04-30", "2026-04-01") == 0
    assert visit_outcome(0, 0) == "completed"
    assert visit_outcome(4, 0) == "completed"
    assert visit_outcome(4, 1) == "actions_open"
    with pytest.raises(ValidationError):
        accreditation_headroom_kg(10, 11)
    with pytest.raises(ValidationError):
        visit_outcome(1, 2)
