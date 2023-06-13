import argparse
import json
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.cli_lab import add_lab_commands
from sortmark.domain_lab import register_lab
from sortmark.errors import ConflictError, ValidationError
from sortmark.lab import (
    bp_to_ppm,
    claim_valuation,
    convert_value,
    deduction_bp_for_excess,
    deviation_bp,
    deviation_value,
    dispatch_sample,
    judge_result,
    ppm_to_bp,
    receive_sample,
    record_result,
    register_sample,
    report_sample,
    schedule_test,
    seal_sample,
    start_test,
    turnaround_days,
    verify_result,
)
from sortmark.lab_claims import (
    activate_spec_limit,
    add_claim_evidence,
    calibration_verdict,
    certificate_blockers,
    decide_claim,
    issue_certificate,
    open_claim,
    record_calibration,
    request_claim_evidence,
    review_claim,
    revoke_certificate,
    settle_claim,
    shipment_results,
    verify_calibration,
    verify_claim_evidence,
)
from sortmark.lab_reports import (
    calibration_due,
    calibration_failures,
    certificate_status_totals,
    claim_status_totals,
    claims_by_buyer,
    expiring_certificates,
    lab_compliance,
    overdue_samples,
    pass_rate_by_parameter,
    sample_status_totals,
    turnaround_by_facility,
    turnaround_by_material,
)
from sortmark.lab_reports import test_status_totals as lab_test_status_totals
from sortmark.records import create_record, get_record
from sortmark.schema_lab import LAB_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_lab_specs import seed_base, seed_limit, seed_sample


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    with suppress(ValueError):  # already wired into build_registry
        register_lab(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "plant.db")
    opened.migrate(all_migrations() + LAB_MIGRATIONS)
    yield opened
    opened.close()


def test_bp_ppm_conversion_exact() -> None:
    assert bp_to_ppm(200) == 20000
    assert bp_to_ppm(0) == 0
    assert ppm_to_bp(20000) == 200
    # 250 ppm = 2.5 bp, half-up to 3; 249 ppm = 2.49 bp, to 2.
    assert ppm_to_bp(250) == 3
    assert ppm_to_bp(249) == 2
    assert ppm_to_bp(50) == 1
    assert convert_value(150, from_unit="bp", to_unit="ppm") == 15000
    assert convert_value(15000, from_unit="ppm", to_unit="bp") == 150
    assert convert_value(150, from_unit="bp", to_unit="bp") == 150
    with pytest.raises(ValidationError):
        bp_to_ppm(-1)
    with pytest.raises(ValidationError):
        convert_value(10, from_unit="percent", to_unit="bp")


def test_deviation_signed_and_scaled_exact() -> None:
    assert deviation_value(260, 200) == 60
    assert deviation_value(180, 200) == -20
    assert deviation_value(200, 200) == 0
    # Minimum limit (yield): under is worse, over is headroom.
    assert deviation_value(8200, 8500, direction="min") == 300
    assert deviation_value(8700, 8500, direction="min") == -200
    with pytest.raises(ValidationError):
        deviation_value(1, 1, direction="sideways")
    # 60 over a 200 limit is 30.00% of the limit: 3000 bp.
    assert deviation_bp(60, 200) == 3000
    assert deviation_bp(-20, 200) == -1000
    # 1 over 3: 3333.33 bp, half-up 3333; 2 over 3: 6667.
    assert deviation_bp(1, 3) == 3333
    assert deviation_bp(2, 3) == 6667
    assert deviation_bp(5, 0) == 10000
    assert deviation_bp(0, 0) == 0
    assert deviation_bp(-5, 0) == 0


def test_judge_result_pass_marginal_fail_bands() -> None:
    inside = judge_result(180, 200, tolerance=50)
    assert inside.verdict == "pass"
    assert inside.deviation_value == -20
    assert inside.deviation_bp == -1000
    at_limit = judge_result(200, 200, tolerance=50)
    assert at_limit.verdict == "pass"
    marginal = judge_result(250, 200, tolerance=50)
    assert marginal.verdict == "marginal"
    assert marginal.deviation_value == 50
    assert marginal.deviation_bp == 2500
    failed = judge_result(251, 200, tolerance=50)
    assert failed.verdict == "fail"
    assert failed.deviation_bp == 2550
    no_tolerance = judge_result(201, 200)
    assert no_tolerance.verdict == "fail"
    yield_short = judge_result(8200, 8500, direction="min", tolerance=100)
    assert yield_short.verdict == "fail"
    assert yield_short.deviation_value == 300
    with pytest.raises(ValidationError):
        judge_result(1, 1, tolerance=-1)


def test_deduction_schedule_marginal_bands_exact() -> None:
    assert deduction_bp_for_excess(0) == 0
    assert deduction_bp_for_excess(50) == 0
    # 51st bp enters the 10-per-bp band.
    assert deduction_bp_for_excess(51) == 10
    # 150 bp in band two: 150 x 10 = 1500.
    assert deduction_bp_for_excess(200) == 1500
    # Plus 300 bp in band three: 1500 + 300 x 20 = 7500.
    assert deduction_bp_for_excess(500) == 7500
    # Plus 62 bp at 40 = 7500 + 2480 = 9980, just under the cap.
    assert deduction_bp_for_excess(562) == 9980
    assert deduction_bp_for_excess(563) == 10000
    assert deduction_bp_for_excess(10000) == 10000
    with pytest.raises(ValidationError):
        deduction_bp_for_excess(-5)


def test_claim_valuation_exact_cents() -> None:
    # 24 tonnes at 13200 cents/tonne = 316800 gross; 200 bp excess
    # deducts 1500 bp of it: 47520, net 269280.
    valuation = claim_valuation(24000, 13200, 200)
    assert valuation.gross_cents == 316800
    assert valuation.deduction_bp == 1500
    assert valuation.deduction_cents == 47520
    assert valuation.net_cents == 269280
    grace = claim_valuation(24000, 13200, 50)
    assert grace.deduction_cents == 0
    assert grace.net_cents == 316800
    # 1 kg at 500 cents/tonne = 0.5 cents gross, half-up to 1;
    # full deduction at 563 bp excess takes the whole cent.
    tiny = claim_valuation(1, 500, 563)
    assert tiny.gross_cents == 1
    assert tiny.deduction_cents == 1
    assert tiny.net_cents == 0
    # 333 kg at 10000 = 3330 gross; 100 bp excess deducts 500 bp:
    # 166.5 cents, half-up 167.
    odd = claim_valuation(333, 10000, 100)
    assert odd.gross_cents == 3330
    assert odd.deduction_bp == 500
    assert odd.deduction_cents == 167
    assert odd.net_cents == 3163
    with pytest.raises(ValidationError):
        claim_valuation(-1, 13200, 200)


def test_calibration_verdict_and_certificate_blockers() -> None:
    assert calibration_verdict(1010, 1000, 25) == ("pass", 10)
    assert calibration_verdict(1025, 1000, 25) == ("pass", 25)
    assert calibration_verdict(1026, 1000, 25) == ("fail", 26)
    assert calibration_verdict(970, 1000, 25) == ("fail", -30)
    assert certificate_blockers([]) == ("no verified test results for this shipment",)
    passing = [
        {"code": "RES1", "verdict": "pass", "parameter": "ash", "deviation_value": -5, "unit": "bp"}
    ]
    assert certificate_blockers(passing) == ()
    failing = [
        *passing,
        {
            "code": "RES2",
            "verdict": "fail",
            "parameter": "pvc",
            "deviation_value": 40,
            "unit": "ppm",
        },
    ]
    assert certificate_blockers(failing) == ("result RES2 failed pvc by 40 ppm",)


def sample_values(ids: dict[str, int]) -> dict[str, object]:
    return {
        "code": "SMP1",
        "facility_id": ids["facility_id"],
        "material_id": ids["material_id"],
        "shipment_id": ids["shipment_id"],
        "bale_id": ids["bale_id"],
        "sample_kind": "composite",
        "taken_on": "2026-12-21",
        "taken_by": "lab tech",
        "weight_grams": 2500,
    }


def test_register_sample_requires_consistent_source(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    values = sample_values(ids)
    values["bale_id"] = None
    values["shipment_id"] = None
    with pytest.raises(ValidationError, match="bale_id or a shipment_id"):
        register_sample(store, registry, values)
    other_material = create_record(
        store, registry, "material", {"code": "HDPE", "name": "HDPE", "category": "plastic"}
    )
    values = sample_values(ids)
    values["material_id"] = int(str(other_material["id"]))
    with pytest.raises(ConflictError, match="not the sampled material"):
        register_sample(store, registry, values)
    other_facility = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South", "city": "Hull"}
    )
    values = sample_values(ids)
    values["facility_id"] = int(str(other_facility["id"]))
    with pytest.raises(ConflictError, match="not at the sampling facility"):
        register_sample(store, registry, values)
    transition_record(store, registry, "bale", ids["bale_id"], "rejected")
    with pytest.raises(ConflictError, match="rejected"):
        register_sample(store, registry, sample_values(ids))
    values = sample_values(ids)
    values["bale_id"] = None
    sample = register_sample(store, registry, values)
    assert sample["status"] == "collected"
    assert sample["bale_id"] is None


def test_custody_chain_seal_dispatch_receive(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    sample = register_sample(store, registry, sample_values(ids))
    sid = int(str(sample["id"]))
    with pytest.raises(ValidationError, match="seal_ref"):
        seal_sample(store, registry, sid, seal_ref="  ")
    sealed = seal_sample(store, registry, sid, seal_ref="SEAL-9")
    assert sealed["status"] == "sealed"
    assert sealed["seal_ref"] == "SEAL-9"
    assert dispatch_sample(store, registry, sid)["status"] == "in_transit"
    with pytest.raises(ValidationError, match="before taken_on"):
        receive_sample(store, registry, sid, received_on="2026-12-20")
    received = receive_sample(store, registry, sid, received_on="2026-12-22")
    assert received["status"] == "received"
    assert received["received_on"] == "2026-12-22"
    assert turnaround_days(received) is None


def received_sample(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> int:
    sample = register_sample(store, registry, sample_values(ids))
    sid = int(str(sample["id"]))
    seal_sample(store, registry, sid, seal_ref="SEAL-9")
    receive_sample(store, registry, sid, received_on="2026-12-22")
    return sid


def test_schedule_test_gates_sample_and_limit(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    limit = seed_limit(store, registry, ids)
    sample = seed_sample(store, registry, ids)
    sid = int(str(sample["id"]))
    values: dict[str, object] = {
        "code": "TST1",
        "sample_id": sid,
        "spec_limit_id": int(str(limit["id"])),
        "parameter": "contamination",
    }
    with pytest.raises(ConflictError, match="not in the lab"):
        schedule_test(store, registry, values)
    seal_sample(store, registry, sid, seal_ref="SEAL-9")
    receive_sample(store, registry, sid, received_on="2026-12-22")
    wrong = {**values, "parameter": "moisture"}
    with pytest.raises(ConflictError, match="judges contamination"):
        schedule_test(store, registry, wrong)
    draft = create_record(
        store,
        registry,
        "spec-limit",
        {
            "code": "LIM9",
            "material_id": ids["material_id"],
            "parameter": "contamination",
            "limit_value": 100,
            "effective_from": "2026-12-01",
        },
    )
    inactive = {**values, "spec_limit_id": int(str(draft["id"]))}
    with pytest.raises(ConflictError, match="not active"):
        schedule_test(store, registry, inactive)
    test = schedule_test(store, registry, values)
    assert test["status"] == "queued"
    assert test["method"] == "gravimetric"


def run_test(
    store: Store, registry: SpecRegistry, ids: dict[str, int], *, measured: int, code: str = "RES1"
) -> dict[str, object]:
    """Received sample, active limit, running test, recorded result."""
    limit = seed_limit(store, registry, ids)
    sid = received_sample(store, registry, ids)
    test = schedule_test(
        store,
        registry,
        {
            "code": "TST1",
            "sample_id": sid,
            "spec_limit_id": int(str(limit["id"])),
            "parameter": "contamination",
            "method": "visual_sort",
        },
    )
    tid = int(str(test["id"]))
    started = start_test(store, registry, tid, analyst="ana", started_on="2026-12-23")
    assert started["status"] == "running"
    sample = get_record(store, registry, "lab-sample", sid)
    assert sample["status"] == "in_analysis"
    return record_result(
        store, registry, tid, code=code, measured_value=measured, recorded_on="2026-12-24"
    )


def test_record_result_judges_and_snapshots_limit(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    result = run_test(store, registry, ids, measured=230)
    # 230 vs limit 200, tolerance 50: marginal, +30, +1500 bp.
    assert result["verdict"] == "marginal"
    assert result["limit_value"] == 200
    assert result["deviation_value"] == 30
    assert result["deviation_bp"] == 1500
    assert result["unit"] == "bp"
    test = get_record(store, registry, "lab-test", int(str(result["test_id"])))
    assert test["status"] == "completed"
    assert test["completed_on"] == "2026-12-24"
    verified = verify_result(store, registry, int(str(result["id"])))
    assert verified["status"] == "verified"
    with pytest.raises(ConflictError, match="not running"):
        record_result(
            store,
            registry,
            int(str(result["test_id"])),
            code="RES9",
            measured_value=100,
            recorded_on="2026-12-24",
        )


def test_record_result_rolls_back_on_code_conflict(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    first = run_test(store, registry, ids, measured=180, code="RES1")
    assert first["verdict"] == "pass"
    sid = int(str(first["sample_id"]))
    second = schedule_test(
        store,
        registry,
        {"code": "TST2", "sample_id": sid, "parameter": "moisture", "method": "moisture_oven"},
    )
    tid = int(str(second["id"]))
    start_test(store, registry, tid, analyst="ana", started_on="2026-12-24")
    with pytest.raises(ConflictError):
        record_result(
            store, registry, tid, code="RES1", measured_value=900, recorded_on="2026-12-24"
        )
    test = get_record(store, registry, "lab-test", tid)
    assert test["status"] == "running"
    assert test["completed_on"] == ""
    results = store.query("SELECT * FROM test_results WHERE test_id = ?", (tid,))
    assert results == []


def test_report_sample_requires_finished_tests(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    sid = received_sample(store, registry, ids)
    with pytest.raises(ConflictError, match="no lab tests"):
        report_sample(store, registry, sid, reported_on="2026-12-25")
    test = schedule_test(store, registry, {"code": "TST1", "sample_id": sid, "parameter": "ash"})
    tid = int(str(test["id"]))
    start_test(store, registry, tid, analyst="ana", started_on="2026-12-23")
    with pytest.raises(ConflictError, match="unfinished tests: TST1"):
        report_sample(store, registry, sid, reported_on="2026-12-25")
    record_result(store, registry, tid, code="RES1", measured_value=500, recorded_on="2026-12-24")
    with pytest.raises(ValidationError, match="before taken_on"):
        report_sample(store, registry, sid, reported_on="2026-12-20")
    reported = report_sample(store, registry, sid, reported_on="2026-12-25")
    assert reported["status"] == "reported"
    assert reported["reported_on"] == "2026-12-25"
    assert turnaround_days(reported) == 4


def test_certificate_gated_on_verified_passing_results(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    with pytest.raises(ConflictError, match="no verified test results"):
        issue_certificate(
            store, registry, code="CERT1", shipment_id=ids["shipment_id"], issued_on="2026-12-25"
        )
    result = run_test(store, registry, ids, measured=180)
    # Recorded but unverified does not certify.
    with pytest.raises(ConflictError, match="no verified test results"):
        issue_certificate(
            store, registry, code="CERT1", shipment_id=ids["shipment_id"], issued_on="2026-12-25"
        )
    verify_result(store, registry, int(str(result["id"])))
    assert len(shipment_results(store, registry, ids["shipment_id"])) == 1
    with pytest.raises(ValidationError, match="expires_on is before"):
        issue_certificate(
            store,
            registry,
            code="CERT1",
            shipment_id=ids["shipment_id"],
            issued_on="2026-12-25",
            expires_on="2026-12-24",
        )
    certificate = issue_certificate(
        store,
        registry,
        code="CERT1",
        shipment_id=ids["shipment_id"],
        issued_on="2026-12-25",
        expires_on="2027-01-25",
    )
    assert certificate["status"] == "issued"
    assert certificate["result_count"] == 1
    assert certificate["pass_count"] == 1
    assert certificate["marginal_count"] == 0
    assert certificate["fail_count"] == 0
    assert certificate["worst_deviation_bp"] == -1000
    assert certificate["party_id"] == ids["buyer_id"]
    revoked = revoke_certificate(store, registry, int(str(certificate["id"])))
    assert revoked["status"] == "revoked"


def test_certificate_refused_when_verified_result_failed(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    result = run_test(store, registry, ids, measured=300)
    assert result["verdict"] == "fail"
    verify_result(store, registry, int(str(result["id"])))
    with pytest.raises(ConflictError, match="failed contamination by 100 bp"):
        issue_certificate(
            store, registry, code="CERT1", shipment_id=ids["shipment_id"], issued_on="2026-12-25"
        )
    assert store.query("SELECT * FROM quality_certificates") == []


def test_certificate_counts_marginal_results(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    result = run_test(store, registry, ids, measured=230)
    verify_result(store, registry, int(str(result["id"])))
    certificate = issue_certificate(
        store, registry, code="CERT1", shipment_id=ids["shipment_id"], issued_on="2026-12-25"
    )
    assert certificate["pass_count"] == 0
    assert certificate["marginal_count"] == 1
    assert certificate["worst_deviation_bp"] == 1500


def test_activate_spec_limit_window_coherence(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    limit = create_record(
        store,
        registry,
        "spec-limit",
        {
            "code": "LIM2",
            "material_id": ids["material_id"],
            "parameter": "ash",
            "limit_value": 500,
            "effective_from": "2026-12-01",
            "effective_to": "2026-11-01",
        },
    )
    with pytest.raises(ValidationError, match="effective_to is before"):
        activate_spec_limit(store, registry, int(str(limit["id"])))
    good = seed_limit(store, registry, ids, activate=False)
    activated = activate_spec_limit(store, registry, int(str(good["id"])))
    assert activated["status"] == "active"


def claim_values(ids: dict[str, int]) -> dict[str, object]:
    return {
        "code": "CLM1",
        "shipment_id": ids["shipment_id"],
        "party_id": ids["buyer_id"],
        "material_id": ids["material_id"],
        "claim_kind": "contamination",
        "claimed_on": "2027-01-05",
        "claimed_kg": 24000,
        "price_cents_per_tonne": 13200,
        "excess_bp": 200,
    }


def test_open_claim_prices_and_validates_buyer(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    stranger = create_record(
        store, registry, "party", {"code": "BUYER2", "name": "Other", "kind": "buyer"}
    )
    values = claim_values(ids)
    values["party_id"] = int(str(stranger["id"]))
    with pytest.raises(ConflictError, match="not sold to this buyer"):
        open_claim(store, registry, values)
    claim = open_claim(store, registry, claim_values(ids))
    assert claim["status"] == "open"
    assert claim["deduction_bp"] == 1500
    assert claim["claimed_cents"] == 316800
    assert claim["assessed_cents"] == 269280
    assert claim["approved_cents"] == 0


def test_claim_decision_requires_verified_evidence(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    claim = open_claim(store, registry, claim_values(ids))
    cid = int(str(claim["id"]))
    assert review_claim(store, registry, cid)["status"] == "under_review"
    with pytest.raises(ConflictError, match="no verified evidence"):
        decide_claim(store, registry, cid, decision="accepted", decided_on="2027-01-10")
    evidence = add_claim_evidence(
        store,
        registry,
        {
            "code": "EVD1",
            "claim_id": cid,
            "evidence_kind": "lab_report",
            "reference": "LAB-2027-001",
            "received_on": "2027-01-08",
        },
    )
    assert evidence["status"] == "received"
    with pytest.raises(ConflictError, match="no verified evidence"):
        decide_claim(store, registry, cid, decision="accepted", decided_on="2027-01-10")
    verified = verify_claim_evidence(store, registry, int(str(evidence["id"])))
    assert verified["status"] == "verified"
    decided = decide_claim(store, registry, cid, decision="accepted", decided_on="2027-01-10")
    assert decided["status"] == "accepted"
    assert decided["approved_cents"] == 269280
    assert decided["decision"] == "accepted"
    assert decided["decided_on"] == "2027-01-10"
    assert settle_claim(store, registry, cid)["status"] == "settled"
    with pytest.raises(ConflictError, match="evidence is closed"):
        add_claim_evidence(store, registry, {"code": "EVD2", "claim_id": cid, "reference": "LATE"})


def test_claim_partial_and_rejected_decisions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    claim = open_claim(store, registry, claim_values(ids))
    cid = int(str(claim["id"]))
    review_claim(store, registry, cid)
    assert request_claim_evidence(store, registry, cid)["status"] == "evidence_requested"
    assert review_claim(store, registry, cid)["status"] == "under_review"
    with pytest.raises(ValidationError, match="needs approved_cents"):
        decide_claim(store, registry, cid, decision="partially_accepted", decided_on="2027-01-10")
    with pytest.raises(ValidationError, match="below the assessed"):
        decide_claim(
            store,
            registry,
            cid,
            decision="partially_accepted",
            decided_on="2027-01-10",
            approved_cents=269280,
        )
    with pytest.raises(ValidationError, match="approves the assessed"):
        decide_claim(
            store,
            registry,
            cid,
            decision="accepted",
            decided_on="2027-01-10",
            approved_cents=100,
        )
    with pytest.raises(ValidationError, match="before claimed_on"):
        decide_claim(store, registry, cid, decision="rejected", decided_on="2027-01-01")
    rejected = decide_claim(store, registry, cid, decision="rejected", decided_on="2027-01-10")
    assert rejected["status"] == "rejected"
    assert rejected["approved_cents"] == 0


def test_record_calibration_computes_verdict(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    check = record_calibration(
        store,
        registry,
        {
            "code": "CAL1",
            "facility_id": ids["facility_id"],
            "instrument_name": "NIR-1",
            "parameter": "moisture",
            "reference_value": 1000,
            "measured_value": 1040,
            "tolerance_value": 25,
            "checked_on": "2026-12-22",
            "next_due_on": "2027-01-22",
        },
    )
    assert check["verdict"] == "fail"
    assert check["deviation_value"] == 40
    assert check["status"] == "recorded"
    verified = verify_calibration(store, registry, int(str(check["id"])))
    assert verified["status"] == "verified"
    with pytest.raises(ValidationError, match="next_due_on is before"):
        record_calibration(
            store,
            registry,
            {
                "code": "CAL2",
                "facility_id": ids["facility_id"],
                "instrument_name": "NIR-1",
                "parameter": "moisture",
                "reference_value": 1000,
                "measured_value": 1000,
                "checked_on": "2026-12-22",
                "next_due_on": "2026-12-01",
            },
        )


def seed_reported_lab(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One verified marginal result, reported sample, certificate, claim."""
    ids = seed_base(store, registry)
    result = run_test(store, registry, ids, measured=230)
    verify_result(store, registry, int(str(result["id"])))
    report_sample(store, registry, int(str(result["sample_id"])), reported_on="2026-12-25")
    issue_certificate(
        store,
        registry,
        code="CERT1",
        shipment_id=ids["shipment_id"],
        issued_on="2026-12-25",
        expires_on="2027-01-10",
    )
    claim = open_claim(store, registry, claim_values(ids))
    cid = int(str(claim["id"]))
    review_claim(store, registry, cid)
    evidence = add_claim_evidence(
        store,
        registry,
        {"code": "EVD1", "claim_id": cid, "reference": "LAB-1", "received_on": "2027-01-08"},
    )
    verify_claim_evidence(store, registry, int(str(evidence["id"])))
    decide_claim(
        store,
        registry,
        cid,
        decision="partially_accepted",
        decided_on="2027-01-10",
        approved_cents=134640,
    )
    record_calibration(
        store,
        registry,
        {
            "code": "CAL1",
            "facility_id": ids["facility_id"],
            "instrument_name": "NIR-1",
            "parameter": "moisture",
            "reference_value": 1000,
            "measured_value": 1040,
            "tolerance_value": 25,
            "checked_on": "2026-12-22",
            "next_due_on": "2027-01-05",
        },
    )
    return ids


def test_lab_reports_exact_figures(store: Store, registry: SpecRegistry) -> None:
    ids = seed_reported_lab(store, registry)
    assert sample_status_totals(store) == [
        {"status": "reported", "samples": 1, "weight_grams": 2500}
    ]
    # Taken 2026-12-21, reported 2026-12-25: 4 days, avg 4.00.
    assert turnaround_by_material(store) == [
        {
            "material_id": ids["material_id"],
            "samples": 1,
            "total_days": 4,
            "max_days": 4,
            "avg_days_x100": 400,
        }
    ]
    assert turnaround_by_facility(store)[0]["avg_days_x100"] == 400
    assert pass_rate_by_parameter(store) == [
        {
            "parameter": "contamination",
            "results": 1,
            "passes": 0,
            "marginals": 1,
            "fails": 0,
            "worst_deviation_bp": 1500,
            "pass_bp": 0,
        }
    ]
    assert lab_test_status_totals(store) == [
        {"parameter": "contamination", "status": "completed", "tests": 1}
    ]
    assert certificate_status_totals(store) == [
        {
            "status": "issued",
            "certificates": 1,
            "results": 1,
            "passes": 0,
            "marginals": 1,
            "fails": 0,
        }
    ]
    expiring = expiring_certificates(store, on_date="2026-12-28", within_days=30)
    assert [row["code"] for row in expiring] == ["CERT1"]
    assert expiring_certificates(store, on_date="2026-12-01", within_days=7) == []


def test_claim_and_calibration_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_reported_lab(store, registry)
    assert claim_status_totals(store) == [
        {
            "status": "partially_accepted",
            "claims": 1,
            "claimed_kg": 24000,
            "claimed_cents": 316800,
            "assessed_cents": 269280,
            "approved_cents": 134640,
        }
    ]
    by_buyer = claims_by_buyer(store)
    assert len(by_buyer) == 1
    assert by_buyer[0]["party_id"] == ids["buyer_id"]
    # 134640 approved of 269280 assessed is exactly half: 5000 bp.
    assert by_buyer[0]["approved_bp"] == 5000
    due = calibration_due(store, on_date="2026-12-28", within_days=30)
    assert [row["code"] for row in due] == ["CAL1"]
    assert calibration_due(store, on_date="2026-12-01", within_days=7) == []
    assert calibration_failures(store) == [
        {
            "facility_id": ids["facility_id"],
            "instrument_name": "NIR-1",
            "parameter": "moisture",
            "checks": 1,
            "failures": 1,
            "worst_deviation_value": 40,
        }
    ]
    with pytest.raises(ValidationError):
        calibration_due(store, on_date="2026-12-28", within_days=-1)


def test_overdue_samples_and_compliance_summary(store: Store, registry: SpecRegistry) -> None:
    ids = seed_reported_lab(store, registry)
    assert overdue_samples(store, on_date="2027-01-15") == []
    stale = create_record(
        store,
        registry,
        "lab-sample",
        {
            "code": "SMP9",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "shipment_id": ids["shipment_id"],
            "taken_on": "2027-01-01",
            "taken_by": "lab tech",
        },
    )
    assert stale["status"] == "collected"
    overdue = overdue_samples(store, on_date="2027-01-15", sla_days=7)
    assert len(overdue) == 1
    assert overdue[0]["code"] == "SMP9"
    assert overdue[0]["age_days"] == 14
    assert overdue[0]["days_overdue"] == 7
    summary = lab_compliance(store, on_date="2027-01-15")
    assert summary["open_samples"] == 1
    assert summary["overdue_samples"] == 1
    assert summary["verified_results"] == 1
    assert summary["pass_bp"] == 0
    assert summary["failures"] == 0
    assert summary["issued_certificates"] == 1
    assert summary["open_claims"] == 0
    assert summary["calibration_due"] == 1
    with pytest.raises(ValidationError):
        overdue_samples(store, on_date="15-01-2027")


def test_lab_cli_commands_register_and_run(store: Store, registry: SpecRegistry) -> None:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_lab_commands(subparsers)
    args = parser.parse_args(
        [
            "claim-valuation",
            "--claimed-kg",
            "24000",
            "--price-cents-per-tonne",
            "13200",
            "--excess-bp",
            "200",
        ]
    )
    args.actor = "cli"
    payload = args.handler(store, registry, args)
    assert payload == {
        "gross_cents": 316800,
        "deduction_bp": 1500,
        "deduction_cents": 47520,
        "net_cents": 269280,
    }
    assert json.loads(json.dumps(payload)) == payload
    report_args = parser.parse_args(["lab-report", "--on", "2026-12-28"])
    report_args.actor = "cli"
    report = report_args.handler(store, registry, report_args)
    assert report["compliance"]["open_samples"] == 0
    assert report["sample_status"] == []
    assert report["claim_status"] == []
    names = {
        "register-sample",
        "seal-sample",
        "dispatch-sample",
        "receive-sample",
        "report-sample",
        "activate-spec-limit",
        "schedule-test",
        "start-test",
        "record-result",
        "verify-result",
        "issue-certificate",
        "revoke-certificate",
        "claim-valuation",
        "open-claim",
        "add-claim-evidence",
        "verify-claim-evidence",
        "review-claim",
        "request-claim-evidence",
        "decide-claim",
        "settle-claim",
        "record-calibration",
        "verify-calibration",
        "lab-report",
    }
    assert len(names) == 23
    assert names <= set(subparsers.choices)
