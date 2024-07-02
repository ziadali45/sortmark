"""Compliance arithmetic, operations, reports and CLI wiring."""

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.test_compliance_specs import (
    compliance_registry,
    compliance_store,
    seed_accreditation,
    seed_base,
)

from sortmark.cli_compliance import COMPLIANCE_COMMAND_PERMISSIONS, add_compliance_commands
from sortmark.compliance import (
    accreditation_headroom_kg,
    complete_regulator_visit,
    evidence_value_cents,
    evidenced_bp,
    expiry_standing,
    fulfil_obligation,
    fulfilment_bp,
    issue_evidence_note,
    redeem_evidence,
    shortfall_kg,
    submission_late_days,
    submit_producer_return,
    submit_regulatory_submission,
    visit_outcome,
)
from sortmark.compliance_reports import compliance_report
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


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


def seed_return_line(store: Store, registry: SpecRegistry, party_id: int, material_id: int) -> int:
    ret = create_record(
        store,
        registry,
        "producer-return",
        {
            "code": "RET-1",
            "party_id": party_id,
            "period_start": "2026-01-01",
            "period_end": "2026-03-31",
        },
    )
    line = create_record(
        store,
        registry,
        "return-line",
        {
            "code": "RET-1-PET",
            "return_id": row_int(ret, "id"),
            "material_id": material_id,
            "declared_kg": 12_000,
        },
    )
    return row_int(line, "id")


def test_issue_evidence_note_moves_accreditation_total(
    store: Store, registry: SpecRegistry
) -> None:
    base = seed_base(store, registry)
    accreditation_id = seed_accreditation(store, registry, base["facility_id"])
    result = issue_evidence_note(
        store,
        registry,
        accreditation_id,
        code="EV-1",
        material_id=base["material_id"],
        party_id=base["party_id"],
        issued_on="2026-03-01",
        quantity_kg=10_000,
        price_cents_per_tonne=25_000,
    )
    note = result["note"]
    assert isinstance(note, dict)
    assert note["code"] == "EV-1"
    assert note["quantity_kg"] == 10_000
    assert note["remaining_kg"] == 10_000
    assert note["status"] == "issued"
    accreditation = result["accreditation"]
    assert isinstance(accreditation, dict)
    assert accreditation["issued_kg"] == 10_000
    assert result["value_cents"] == 250_000


def test_redeem_evidence_partial_then_full(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    accreditation_id = seed_accreditation(store, registry, base["facility_id"])
    issued = issue_evidence_note(
        store,
        registry,
        accreditation_id,
        code="EV-1",
        material_id=base["material_id"],
        party_id=base["party_id"],
        issued_on="2026-03-01",
        quantity_kg=10_000,
        price_cents_per_tonne=25_000,
    )
    note = issued["note"]
    assert isinstance(note, dict)
    line_id = seed_return_line(store, registry, base["party_id"], base["material_id"])
    partial = redeem_evidence(
        store, registry, row_int(note, "id"), return_line_id=line_id, quantity_kg=7_500
    )
    partial_note = partial["note"]
    assert isinstance(partial_note, dict)
    assert partial_note["remaining_kg"] == 2_500
    assert partial_note["status"] == "partially_redeemed"
    line = partial["line"]
    assert isinstance(line, dict)
    assert line["evidenced_kg"] == 7_500
    assert line["shortfall_kg"] == 4_500
    full = redeem_evidence(
        store, registry, row_int(note, "id"), return_line_id=line_id, quantity_kg=2_500
    )
    full_note = full["note"]
    assert isinstance(full_note, dict)
    assert full_note["remaining_kg"] == 0
    assert full_note["status"] == "redeemed"
    full_line = full["line"]
    assert isinstance(full_line, dict)
    assert full_line["evidenced_kg"] == 10_000
    assert full_line["shortfall_kg"] == 2_000
    with pytest.raises(ConflictError, match="is redeemed"):
        redeem_evidence(store, registry, row_int(note, "id"), return_line_id=line_id, quantity_kg=1)


def test_issue_evidence_note_refuses_over_limit_and_expired(
    store: Store, registry: SpecRegistry
) -> None:
    base = seed_base(store, registry)
    accreditation_id = seed_accreditation(store, registry, base["facility_id"])
    with pytest.raises(ConflictError, match="100000 kg headroom"):
        issue_evidence_note(
            store,
            registry,
            accreditation_id,
            code="EV-BIG",
            material_id=base["material_id"],
            party_id=base["party_id"],
            issued_on="2026-03-01",
            quantity_kg=100_001,
            price_cents_per_tonne=25_000,
        )
    with pytest.raises(ConflictError, match="expired before issue"):
        issue_evidence_note(
            store,
            registry,
            accreditation_id,
            code="EV-LATE",
            material_id=base["material_id"],
            party_id=base["party_id"],
            issued_on="2027-01-02",
            quantity_kg=1_000,
            price_cents_per_tonne=25_000,
        )
    transition_record(store, registry, "accreditation", accreditation_id, "suspended")
    with pytest.raises(ConflictError, match="is suspended"):
        issue_evidence_note(
            store,
            registry,
            accreditation_id,
            code="EV-SUSP",
            material_id=base["material_id"],
            party_id=base["party_id"],
            issued_on="2026-03-01",
            quantity_kg=1_000,
            price_cents_per_tonne=25_000,
        )
    row = get_record(store, registry, "accreditation", accreditation_id)
    assert row["issued_kg"] == 0


def test_redeem_refuses_over_redeem_and_wrong_material(
    store: Store, registry: SpecRegistry
) -> None:
    base = seed_base(store, registry)
    accreditation_id = seed_accreditation(store, registry, base["facility_id"])
    issued = issue_evidence_note(
        store,
        registry,
        accreditation_id,
        code="EV-1",
        material_id=base["material_id"],
        party_id=base["party_id"],
        issued_on="2026-03-01",
        quantity_kg=10_000,
        price_cents_per_tonne=25_000,
    )
    note = issued["note"]
    assert isinstance(note, dict)
    line_id = seed_return_line(store, registry, base["party_id"], base["material_id"])
    with pytest.raises(ConflictError, match="10000 kg remaining"):
        redeem_evidence(
            store, registry, row_int(note, "id"), return_line_id=line_id, quantity_kg=10_001
        )
    other = create_record(
        store,
        registry,
        "material",
        {"code": "HDPE", "name": "HDPE bottles", "category": "plastic"},
    )
    wrong_line = create_record(
        store,
        registry,
        "return-line",
        {
            "code": "RET-1-HDPE",
            "return_id": row_int(get_record(store, registry, "return-line", line_id), "return_id"),
            "material_id": row_int(other, "id"),
            "declared_kg": 5_000,
        },
    )
    with pytest.raises(ConflictError, match="another material"):
        redeem_evidence(
            store,
            registry,
            row_int(note, "id"),
            return_line_id=row_int(wrong_line, "id"),
            quantity_kg=1_000,
        )
    row = get_record(store, registry, "evidence-note", row_int(note, "id"))
    assert row["remaining_kg"] == 10_000
    assert row["status"] == "issued"


def test_submit_producer_return_totals_lines(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    accreditation_id = seed_accreditation(store, registry, base["facility_id"])
    issued = issue_evidence_note(
        store,
        registry,
        accreditation_id,
        code="EV-1",
        material_id=base["material_id"],
        party_id=base["party_id"],
        issued_on="2026-03-01",
        quantity_kg=10_000,
        price_cents_per_tonne=25_000,
    )
    note = issued["note"]
    assert isinstance(note, dict)
    line_id = seed_return_line(store, registry, base["party_id"], base["material_id"])
    redeem_evidence(store, registry, row_int(note, "id"), return_line_id=line_id, quantity_kg=7_500)
    line = get_record(store, registry, "return-line", line_id)
    result = submit_producer_return(store, registry, row_int(line, "return_id"))
    ret = result["return"]
    assert isinstance(ret, dict)
    assert ret["declared_kg"] == 12_000
    assert ret["evidenced_kg"] == 7_500
    assert ret["shortfall_kg"] == 4_500
    assert ret["status"] == "submitted"
    assert result["evidenced_bp"] == 6_250
    assert result["shortfall_kg"] == 4_500
    with pytest.raises(ConflictError, match="is submitted"):
        submit_producer_return(store, registry, row_int(line, "return_id"))


def test_submit_empty_return_refuses(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    ret = create_record(
        store,
        registry,
        "producer-return",
        {
            "code": "RET-EMPTY",
            "party_id": base["party_id"],
            "period_start": "2026-01-01",
            "period_end": "2026-03-31",
        },
    )
    with pytest.raises(ConflictError, match="has no lines"):
        submit_producer_return(store, registry, row_int(ret, "id"))
    row = get_record(store, registry, "producer-return", row_int(ret, "id"))
    assert row["status"] == "draft"


def test_submit_regulatory_submission_states_lateness(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    submission = create_record(
        store,
        registry,
        "regulatory-submission",
        {
            "code": "SUB-1",
            "facility_id": base["facility_id"],
            "period": "2026-Q1",
            "due_on": "2026-04-30",
        },
    )
    result = submit_regulatory_submission(
        store, registry, row_int(submission, "id"), submitted_on="2026-05-03"
    )
    row = result["submission"]
    assert isinstance(row, dict)
    assert row["submitted_on"] == "2026-05-03"
    assert row["status"] == "submitted"
    assert result["late_days"] == 3
    with pytest.raises(ConflictError, match="is submitted"):
        submit_regulatory_submission(
            store, registry, row_int(submission, "id"), submitted_on="2026-05-04"
        )


def test_complete_regulator_visit_outcomes(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    visit = create_record(
        store,
        registry,
        "regulator-visit",
        {
            "code": "VIS-1",
            "facility_id": base["facility_id"],
            "visited_on": "2026-05-01",
            "inspector": "A. Inspector",
        },
    )
    result = complete_regulator_visit(
        store, registry, row_int(visit, "id"), findings=4, major_findings=1
    )
    row = result["visit"]
    assert isinstance(row, dict)
    assert row["findings"] == 4
    assert row["major_findings"] == 1
    assert row["status"] == "actions_open"
    assert result["outcome"] == "actions_open"
    with pytest.raises(ConflictError, match="is actions_open"):
        complete_regulator_visit(
            store, registry, row_int(visit, "id"), findings=0, major_findings=0
        )


def test_fulfil_obligation_partial_then_full(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    obligation = create_record(
        store,
        registry,
        "obligation",
        {
            "code": "OBL-1",
            "party_id": base["party_id"],
            "material_id": base["material_id"],
            "obligation_kg": 50_000,
            "deadline_on": "2026-12-31",
        },
    )
    partial = fulfil_obligation(store, registry, row_int(obligation, "id"), quantity_kg=25_000)
    row = partial["obligation"]
    assert isinstance(row, dict)
    assert row["fulfilled_kg"] == 25_000
    assert row["status"] == "open"
    assert partial["fulfilment_bp"] == 5_000
    with pytest.raises(ConflictError, match="cannot fulfil 50001 kg"):
        fulfil_obligation(store, registry, row_int(obligation, "id"), quantity_kg=25_001)
    full = fulfil_obligation(store, registry, row_int(obligation, "id"), quantity_kg=25_000)
    full_row = full["obligation"]
    assert isinstance(full_row, dict)
    assert full_row["fulfilled_kg"] == 50_000
    assert full_row["status"] == "fulfilled"
    assert full["fulfilment_bp"] == 10_000


def test_compliance_report_aggregates(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    accreditation_id = seed_accreditation(store, registry, base["facility_id"])
    issued = issue_evidence_note(
        store,
        registry,
        accreditation_id,
        code="EV-1",
        material_id=base["material_id"],
        party_id=base["party_id"],
        issued_on="2026-03-01",
        quantity_kg=10_000,
        price_cents_per_tonne=25_000,
    )
    note = issued["note"]
    assert isinstance(note, dict)
    line_id = seed_return_line(store, registry, base["party_id"], base["material_id"])
    redeem_evidence(store, registry, row_int(note, "id"), return_line_id=line_id, quantity_kg=7_500)
    line = get_record(store, registry, "return-line", line_id)
    submit_producer_return(store, registry, row_int(line, "return_id"))
    create_record(
        store,
        registry,
        "regulatory-submission",
        {
            "code": "SUB-1",
            "facility_id": base["facility_id"],
            "period": "2026-Q1",
            "due_on": "2026-04-30",
        },
    )
    obligation = create_record(
        store,
        registry,
        "obligation",
        {
            "code": "OBL-1",
            "party_id": base["party_id"],
            "material_id": base["material_id"],
            "obligation_kg": 50_000,
            "deadline_on": "2026-12-31",
        },
    )
    fulfil_obligation(store, registry, row_int(obligation, "id"), quantity_kg=25_000)
    visit = create_record(
        store,
        registry,
        "regulator-visit",
        {
            "code": "VIS-1",
            "facility_id": base["facility_id"],
            "visited_on": "2026-05-01",
            "inspector": "A. Inspector",
        },
    )
    complete_regulator_visit(store, registry, row_int(visit, "id"), findings=4, major_findings=1)
    create_record(
        store,
        registry,
        "permit-return",
        {
            "code": "PER-1",
            "facility_id": base["facility_id"],
            "permit_ref": "EPR-1",
            "period_start": "2026-01-01",
            "period_end": "2026-03-31",
            "tonnes_kg": 500_000,
        },
    )
    report = compliance_report(store, registry, "2026-10-03")
    assert report["accreditations"] == [
        {
            "code": "ACC-1",
            "scheme": "packaging",
            "status": "active",
            "expires_on": "2027-01-01",
            "standing": "expiring",
            "annual_limit_kg": 100_000,
            "issued_kg": 10_000,
            "headroom_kg": 90_000,
        }
    ]
    assert report["evidence_balance"] == [
        {
            "material_id": base["material_id"],
            "remaining_kg": 2_500,
            "value_cents": 62_500,
            "notes": 1,
        }
    ]
    assert report["return_shortfalls"] == [
        {
            "code": "RET-1",
            "party_id": base["party_id"],
            "declared_kg": 12_000,
            "evidenced_kg": 7_500,
            "shortfall_kg": 4_500,
            "evidenced_bp": 6_250,
        }
    ]
    assert report["submission_deadlines"] == [
        {
            "code": "SUB-1",
            "kind": "quarterly_return",
            "period": "2026-Q1",
            "due_on": "2026-04-30",
            "overdue": True,
        }
    ]
    assert report["obligations"] == [
        {
            "code": "OBL-1",
            "party_id": base["party_id"],
            "status": "open",
            "obligation_kg": 50_000,
            "fulfilled_kg": 25_000,
            "fulfilment_bp": 5_000,
            "deadline_on": "2026-12-31",
        }
    ]
    assert report["open_visit_actions"] == [
        {
            "code": "VIS-1",
            "facility_id": base["facility_id"],
            "visited_on": "2026-05-01",
            "inspector": "A. Inspector",
            "findings": 4,
            "major_findings": 1,
        }
    ]
    assert report["draft_permit_returns"] == [
        {
            "code": "PER-1",
            "facility_id": base["facility_id"],
            "permit_ref": "EPR-1",
            "period_start": "2026-01-01",
            "period_end": "2026-03-31",
            "tonnes_kg": 500_000,
            "breaches": 0,
        }
    ]


def test_compliance_cli_commands_and_permissions() -> None:
    parser = argparse.ArgumentParser(prog="sortmark")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_compliance_commands(subparsers)
    assert set(subparsers.choices) == set(COMPLIANCE_COMMAND_PERMISSIONS)
    assert COMPLIANCE_COMMAND_PERMISSIONS == {
        "issue-evidence-note": "compliance.write",
        "redeem-evidence": "compliance.write",
        "submit-producer-return": "compliance.write",
        "submit-regulatory-submission": "compliance.write",
        "complete-regulator-visit": "compliance.write",
        "fulfil-obligation": "compliance.write",
        "compliance-report": "report.view",
    }
