"""Inbound quality logic: exact rates, lifecycles, transactions."""

import json
from pathlib import Path

import pytest

from sortmark.app import build_registry
from sortmark.cli import COMMAND_PERMISSIONS, main, permission_for_command
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.inbound_audits import (
    acknowledge_finding,
    cancel_audit,
    close_finding,
    complete_audit,
    correct_finding,
    escalate_finding,
    overdue_findings,
    raise_finding,
    start_audit,
    verify_finding,
)
from sortmark.inbound_quality import (
    acceptance_bp,
    build_scorecard,
    classify_contamination,
    decide_appeal,
    lodge_appeal,
    publish_scorecard,
    rate_bp,
    rejection_bp,
    rejection_fee_cents,
    reversal_for,
    review_appeal,
    supplier_grade_for,
    weighted_contamination_bp,
    withdraw_appeal,
)
from sortmark.inbound_reports import (
    appeal_outcomes,
    audit_summary,
    contamination_trend,
    findings_summary,
    published_scorecards,
    sampling_compliance,
    supplier_quality,
)
from sortmark.inbound_sampling import (
    activate_sampling_plan,
    assign_sampling_event,
    collect_sampling_event,
    create_sampling_plan,
    required_samples,
    sample_size_kg,
    sampling_band,
    sampling_due_dates,
    sampling_interval_days,
    schedule_sampling_events,
    sweep_missed_sampling_events,
    verify_sampling_event,
    waive_sampling_event,
)
from sortmark.records import create_record, get_record
from sortmark.reports import status_counts
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_inbound_specs import make_audit, make_load, seed_plant


@pytest.fixture()
def registry(store: Store) -> SpecRegistry:
    return build_registry()


def test_weighted_contamination_exact() -> None:
    # (10000*400 + 5000*1000) / 15000 = 600 exactly.
    assert weighted_contamination_bp([(10_000, 400), (5_000, 1_000)]) == 600
    # (3000*333 + 1000*334) / 4000 = 333.25 -> 333.
    assert weighted_contamination_bp([(3_000, 333), (1_000, 334)]) == 333
    # (1000*333 + 1000*334) / 2000 = 333.5 -> 334 half-up.
    assert weighted_contamination_bp([(1_000, 333), (1_000, 334)]) == 334
    assert weighted_contamination_bp([]) == 0
    assert weighted_contamination_bp([(0, 9_000)]) == 0
    with pytest.raises(ValidationError, match="contamination_bp must be between"):
        weighted_contamination_bp([(1_000, 10_001)])
    with pytest.raises(ValidationError, match="net_kg must be a non-negative integer"):
        weighted_contamination_bp([(-1, 400)])


def test_acceptance_and_rejection_rates_exact() -> None:
    assert acceptance_bp(19, 20) == 9_500
    assert acceptance_bp(2, 3) == 6_667
    assert acceptance_bp(1, 3) == 3_333
    assert acceptance_bp(0, 0) == 0
    assert rejection_bp(1, 20) == 500
    assert rejection_bp(1, 8) == 1_250
    assert rate_bp(1, 16) == 625
    with pytest.raises(ValidationError, match="cannot exceed total"):
        acceptance_bp(3, 2)


def test_grade_bands_require_both_measures() -> None:
    assert supplier_grade_for(500, 9_500) == "a"
    assert supplier_grade_for(0, 10_000) == "a"
    assert supplier_grade_for(501, 10_000) == "b"
    assert supplier_grade_for(500, 9_499) == "b"
    assert supplier_grade_for(1_000, 9_000) == "b"
    assert supplier_grade_for(1_001, 10_000) == "c"
    assert supplier_grade_for(2_000, 8_000) == "c"
    assert supplier_grade_for(2_001, 10_000) == "d"
    assert supplier_grade_for(0, 7_999) == "d"
    assert supplier_grade_for(10_000, 0) == "d"
    with pytest.raises(ValidationError, match="contamination_bp must be between"):
        supplier_grade_for(-1, 9_500)
    with pytest.raises(ValidationError, match="acceptance_bp must be between"):
        supplier_grade_for(500, 10_001)


def test_classify_contamination_against_material_limits() -> None:
    assert classify_contamination(500, 500, 2_500) == "within_target"
    assert classify_contamination(501, 500, 2_500) == "above_target"
    assert classify_contamination(2_500, 500, 2_500) == "above_target"
    assert classify_contamination(2_501, 500, 2_500) == "above_reject"
    with pytest.raises(ValidationError, match="cannot exceed reject_bp"):
        classify_contamination(100, 3_000, 2_500)


def test_sampling_bands_at_boundaries() -> None:
    assert sampling_band(0) == (0, 0)
    assert sampling_band(1) == (1, 25)
    assert sampling_band(9_999) == (1, 25)
    assert sampling_band(10_000) == (2, 50)
    assert sampling_band(49_999) == (2, 50)
    assert sampling_band(50_000) == (4, 50)
    assert sampling_band(199_999) == (4, 50)
    assert sampling_band(200_000) == (8, 100)
    assert sampling_band(999_999) == (8, 100)
    assert sampling_band(1_000_000) == (16, 100)
    assert sampling_band(5_000_000) == (16, 100)
    assert required_samples(120_000) == 4
    assert sample_size_kg(120_000) == 50
    with pytest.raises(ValidationError, match="expected_period_kg"):
        sampling_band(-1)


def test_sampling_interval_and_due_dates() -> None:
    assert sampling_interval_days(30, 4) == 7
    assert sampling_interval_days(30, 2) == 15
    assert sampling_interval_days(7, 16) == 1
    assert sampling_interval_days(30, 0) == 0
    with pytest.raises(ValidationError, match="period_days must be a positive integer"):
        sampling_interval_days(0, 4)
    assert sampling_due_dates("2026-12-01", 7, 4) == [
        "2026-12-01",
        "2026-12-08",
        "2026-12-15",
        "2026-12-22",
    ]
    assert sampling_due_dates("2026-12-30", 3, 2) == ["2026-12-30", "2027-01-02"]
    assert sampling_due_dates("2026-12-01", 7, 0) == []
    with pytest.raises(ValidationError, match="interval_days must be a positive integer"):
        sampling_due_dates("2026-12-01", 0, 2)
    with pytest.raises(ValidationError, match="start_on must be an ISO date"):
        sampling_due_dates("01/12/2026", 7, 2)


def test_rejection_fee_and_reversal_exact() -> None:
    # 12,500 kg at 900 cents/tonne = 11,250 cents, plus 2,500 flat.
    assert rejection_fee_cents(12_500, 900, 2_500) == 13_750
    # 1 kg at 500 cents/tonne = half a cent, rounds up to 1.
    assert rejection_fee_cents(1, 500, 0) == 1
    assert rejection_fee_cents(0, 900, 2_500) == 2_500
    assert reversal_for(13_750, "upheld") == (0, 0)
    assert reversal_for(13_750, "overturned") == (13_750, 10_000)
    assert reversal_for(13_750, "partial", 4_000) == (5_500, 4_000)
    # 1 cent at 5000 bp = half a cent, rounds up to 1.
    assert reversal_for(1, "partial", 5_000) == (1, 5_000)
    with pytest.raises(ValidationError, match="between 1 and 9999"):
        reversal_for(13_750, "partial", 0)
    with pytest.raises(ValidationError, match="between 1 and 9999"):
        reversal_for(13_750, "partial", 10_000)
    with pytest.raises(ValidationError, match="outcome must be"):
        reversal_for(13_750, "pending")


def seed_december_loads(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> None:
    # 19 accepted at 400 bp, 1 rejected at 3200 bp, each 10,000 kg:
    # weighted contamination = (19*400 + 3200) / 20 = 540 bp.
    for index in range(19):
        make_load(store, registry, ids, f"LD-A{index:02d}", contamination_bp=400)
    make_load(store, registry, ids, "LD-R01", contamination_bp=3_200, status="rejected")
    # Excluded: still received, and outside the period.
    make_load(store, registry, ids, "LD-P01", contamination_bp=9_000, status="received")
    make_load(store, registry, ids, "LD-N01", contamination_bp=9_000, arrived_on="2026-11-30")


def test_build_scorecard_exact_aggregates(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    seed_december_loads(store, registry, ids)
    card = build_scorecard(
        store,
        registry,
        code="SC-DEC",
        party_id=ids["supplier_id"],
        facility_id=ids["facility_id"],
        period_start="2026-12-01",
        period_end="2026-12-31",
    )
    assert card["status"] == "draft"
    assert card["load_count"] == 20
    assert card["accepted_count"] == 19
    assert card["rejected_count"] == 1
    assert card["net_kg"] == 200_000
    assert card["accepted_kg"] == 190_000
    assert card["rejected_kg"] == 10_000
    assert card["contamination_bp"] == 540
    assert card["acceptance_bp"] == 9_500
    # 540 bp misses the a band on contamination alone.
    assert card["grade"] == "b"
    reread = get_record(store, registry, "supplier-scorecard", int(str(card["id"])))
    assert reread["contamination_bp"] == 540
    assert reread["grade"] == "b"


def test_build_scorecard_empty_period_and_material_scope(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_plant(store, registry)
    seed_december_loads(store, registry, ids)
    empty = build_scorecard(
        store,
        registry,
        code="SC-FEB",
        party_id=ids["supplier_id"],
        facility_id=ids["facility_id"],
        period_start="2027-02-01",
        period_end="2027-02-28",
    )
    assert empty["load_count"] == 0
    assert empty["grade"] == "ungraded"
    assert empty["contamination_bp"] == 0
    assert empty["acceptance_bp"] == 0
    scoped = build_scorecard(
        store,
        registry,
        code="SC-DEC-PAPER",
        party_id=ids["supplier_id"],
        facility_id=ids["facility_id"],
        period_start="2026-12-01",
        period_end="2026-12-31",
        material_id=ids["material_id"],
    )
    assert scoped["material_id"] == ids["material_id"]
    assert scoped["load_count"] == 20


def test_build_scorecard_rejects_buyer_and_bad_period(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    with pytest.raises(ValidationError, match="not a supplier"):
        build_scorecard(
            store,
            registry,
            code="SC-BUY",
            party_id=ids["buyer_id"],
            facility_id=ids["facility_id"],
            period_start="2026-12-01",
            period_end="2026-12-31",
        )
    with pytest.raises(ValidationError, match="is before period_start"):
        build_scorecard(
            store,
            registry,
            code="SC-BAD",
            party_id=ids["supplier_id"],
            facility_id=ids["facility_id"],
            period_start="2026-12-31",
            period_end="2026-12-01",
        )


def build_december_card(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str
) -> int:
    card = build_scorecard(
        store,
        registry,
        code=code,
        party_id=ids["supplier_id"],
        facility_id=ids["facility_id"],
        period_start="2026-12-01",
        period_end="2026-12-31",
    )
    return int(str(card["id"]))


def test_publish_scorecard_supersedes_previous(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    seed_december_loads(store, registry, ids)
    first = build_december_card(store, registry, ids, "SC-V1")
    second = build_december_card(store, registry, ids, "SC-V2")
    assert publish_scorecard(store, registry, first)["status"] == "published"
    assert publish_scorecard(store, registry, second)["status"] == "published"
    assert get_record(store, registry, "supplier-scorecard", first)["status"] == "superseded"
    assert get_record(store, registry, "supplier-scorecard", second)["status"] == "published"


def test_publish_scorecard_rolls_back_on_failure(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    seed_december_loads(store, registry, ids)
    first = build_december_card(store, registry, ids, "SC-V1")
    second = build_december_card(store, registry, ids, "SC-V2")
    publish_scorecard(store, registry, first)
    # Force the abnormal state publish must survive: both published.
    transition_record(store, registry, "supplier-scorecard", second, "published")
    with pytest.raises(TransitionError):
        publish_scorecard(store, registry, second)
    # The supersede of the first edition rolled back with the failure.
    assert get_record(store, registry, "supplier-scorecard", first)["status"] == "published"
    assert get_record(store, registry, "supplier-scorecard", second)["status"] == "published"


def make_sample(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "sample",
        {
            "code": "SMP-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "sample_kg": 50,
            "contamination_bp": 3_200,
            "sampled_on": "2026-12-10",
        },
    )


def test_audit_lifecycle_with_findings(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    audit = make_audit(store, registry, ids)
    audit_id = int(str(audit["id"]))
    with pytest.raises(ConflictError, match="not in_progress"):
        raise_finding(
            store,
            registry,
            {
                "code": "FND-EARLY",
                "audit_id": audit_id,
                "category": "other",
                "title": "Too early",
                "due_on": "2026-12-20",
            },
        )
    started = start_audit(store, registry, audit_id, on_date="2026-12-10")
    assert (started["status"], started["started_on"]) == ("in_progress", "2026-12-10")
    sample = make_sample(store, registry, ids)
    finding = raise_finding(
        store,
        registry,
        {
            "code": "FND-1",
            "audit_id": audit_id,
            "sample_id": int(str(sample["id"])),
            "category": "contamination",
            "severity": "critical",
            "title": "Battery in paper load",
            "due_on": "2026-12-12",
        },
    )
    finding_id = int(str(finding["id"]))
    assert get_record(store, registry, "contamination-audit", audit_id)["finding_count"] == 1
    with pytest.raises(ConflictError, match="1 open critical finding"):
        complete_audit(store, registry, audit_id, on_date="2026-12-11")
    assert get_record(store, registry, "contamination-audit", audit_id)["status"] == "in_progress"
    assert acknowledge_finding(store, registry, finding_id)["status"] == "acknowledged"
    corrected = correct_finding(
        store, registry, finding_id, corrective_action="Supplier retrained drivers"
    )
    assert corrected["corrective_action"] == "Supplier retrained drivers"
    assert verify_finding(store, registry, finding_id)["status"] == "verified"
    completed = complete_audit(store, registry, audit_id, on_date="2026-12-11")
    assert completed["status"] == "completed"
    assert completed["completed_on"] == "2026-12-11"
    assert (completed["finding_count"], completed["sample_count"]) == (1, 1)
    closed = close_finding(store, registry, finding_id, on_date="2026-12-12")
    assert (closed["status"], closed["closed_on"]) == ("closed", "2026-12-12")


def test_finding_escalation_overdue_and_cancel(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    audit = make_audit(store, registry, ids)
    audit_id = int(str(audit["id"]))
    start_audit(store, registry, audit_id, on_date="2026-12-10")
    finding = raise_finding(
        store,
        registry,
        {
            "code": "FND-9",
            "audit_id": audit_id,
            "category": "housekeeping",
            "severity": "major",
            "title": "Bales blocking fire exit",
            "due_on": "2026-12-12",
        },
    )
    finding_id = int(str(finding["id"]))
    assert escalate_finding(store, registry, finding_id)["status"] == "escalated"
    assert overdue_findings(store, "2026-12-12") == []
    overdue = overdue_findings(store, "2026-12-13")
    assert [(row["code"], row["audit_code"]) for row in overdue] == [("FND-9", "AUD-1")]
    with pytest.raises(ValidationError, match="corrective_action must be"):
        correct_finding(store, registry, finding_id, corrective_action="  ")
    assert get_record(store, registry, "audit-finding", finding_id)["status"] == "escalated"
    cancelled = cancel_audit(store, registry, audit_id)
    assert cancelled["status"] == "cancelled"
    with pytest.raises(TransitionError):
        start_audit(store, registry, audit_id, on_date="2026-12-14")


def test_raise_finding_rejects_other_facility_load(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    other = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South", "city": "York"}
    )
    foreign_load = create_record(
        store,
        registry,
        "load",
        {
            "code": "LD-FOREIGN",
            "facility_id": int(str(other["id"])),
            "party_id": ids["supplier_id"],
            "material_id": ids["material_id"],
            "gross_kg": 20_000,
            "tare_kg": 10_000,
            "net_kg": 10_000,
            "arrived_on": "2026-12-01",
        },
    )
    foreign_load = transition_record(
        store, registry, "load", int(str(foreign_load["id"])), "rejected"
    )
    audit = make_audit(store, registry, ids)
    audit_id = int(str(audit["id"]))
    start_audit(store, registry, audit_id, on_date="2026-12-10")
    with pytest.raises(ValidationError, match="different facility"):
        raise_finding(
            store,
            registry,
            {
                "code": "FND-X",
                "audit_id": audit_id,
                "load_id": int(str(foreign_load["id"])),
                "category": "contamination",
                "title": "Wrong site",
                "due_on": "2026-12-20",
            },
        )
    assert get_record(store, registry, "contamination-audit", audit_id)["finding_count"] == 0


def lodge_rejected_appeal(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "APL-1"
) -> dict[str, object]:
    load = make_load(
        store,
        registry,
        ids,
        f"LD-{code}",
        contamination_bp=3_200,
        net_kg=12_500,
        status="rejected",
        arrived_on="2026-12-01",
    )
    return lodge_appeal(
        store,
        registry,
        code=code,
        load_id=int(str(load["id"])),
        grounds="Sample taken from the top layer only",
        lodged_on="2026-12-05",
        fee_cents_per_tonne=900,
        flat_fee_cents=2_500,
    )


def test_lodge_appeal_prices_fee_from_net_weight(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    appeal = lodge_rejected_appeal(store, registry, ids)
    # 12,500 kg at 900 cents/tonne = 11,250, plus 2,500 flat.
    assert appeal["fee_cents"] == 13_750
    assert appeal["party_id"] == ids["supplier_id"]
    assert (appeal["status"], appeal["outcome"]) == ("submitted", "pending")
    assert appeal["reversal_cents"] == 0


def test_appeal_partial_decision_exact_reversal(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    appeal = lodge_rejected_appeal(store, registry, ids)
    appeal_id = int(str(appeal["id"]))
    with pytest.raises(TransitionError):
        decide_appeal(
            store,
            registry,
            appeal_id,
            outcome="partial",
            decided_on="2026-12-09",
            reversal_bp=4_000,
        )
    assert review_appeal(store, registry, appeal_id)["status"] == "under_review"
    decided = decide_appeal(
        store,
        registry,
        appeal_id,
        outcome="partial",
        decided_on="2026-12-09",
        reversal_bp=4_000,
        decision_note="Sampling was unrepresentative in part",
    )
    assert decided["status"] == "decided"
    assert decided["outcome"] == "partial"
    assert decided["reversal_cents"] == 5_500
    assert decided["reversal_bp"] == 4_000
    assert decided["decided_on"] == "2026-12-09"
    reread = get_record(store, registry, "rejection-appeal", appeal_id)
    assert reread["reversal_cents"] == 5_500


def test_appeal_upheld_and_overturned(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    upheld = lodge_rejected_appeal(store, registry, ids, "APL-U")
    review_appeal(store, registry, int(str(upheld["id"])))
    decided = decide_appeal(
        store, registry, int(str(upheld["id"])), outcome="upheld", decided_on="2026-12-09"
    )
    assert (decided["reversal_cents"], decided["reversal_bp"]) == (0, 0)
    overturned = lodge_rejected_appeal(store, registry, ids, "APL-O")
    review_appeal(store, registry, int(str(overturned["id"])))
    decided = decide_appeal(
        store, registry, int(str(overturned["id"])), outcome="overturned", decided_on="2026-12-09"
    )
    assert (decided["reversal_cents"], decided["reversal_bp"]) == (13_750, 10_000)


def test_lodge_appeal_guards(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    accepted = make_load(store, registry, ids, "LD-ACC", status="accepted")
    with pytest.raises(ConflictError, match="not rejected"):
        lodge_appeal(
            store,
            registry,
            code="APL-ACC",
            load_id=int(str(accepted["id"])),
            grounds="x",
            lodged_on="2026-12-05",
        )
    rejected = make_load(store, registry, ids, "LD-REJ", contamination_bp=3_200, status="rejected")
    load_id = int(str(rejected["id"]))
    with pytest.raises(ValidationError, match="appeal window"):
        lodge_appeal(
            store, registry, code="APL-LATE", load_id=load_id, grounds="x", lodged_on="2026-12-30"
        )
    appeal = lodge_appeal(
        store, registry, code="APL-OK", load_id=load_id, grounds="x", lodged_on="2026-12-29"
    )
    with pytest.raises(ConflictError, match="already has appeal APL-OK"):
        lodge_appeal(
            store, registry, code="APL-DUP", load_id=load_id, grounds="x", lodged_on="2026-12-29"
        )
    assert withdraw_appeal(store, registry, int(str(appeal["id"])))["status"] == "withdrawn"
    relodged = lodge_appeal(
        store,
        registry,
        code="APL-AGAIN",
        load_id=load_id,
        grounds="New evidence",
        lodged_on="2026-12-29",
    )
    assert relodged["status"] == "submitted"


def test_decide_appeal_failure_leaves_appeal_unchanged(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_plant(store, registry)
    appeal = lodge_rejected_appeal(store, registry, ids)
    appeal_id = int(str(appeal["id"]))
    review_appeal(store, registry, appeal_id)
    with pytest.raises(ValidationError, match="between 1 and 9999"):
        decide_appeal(
            store, registry, appeal_id, outcome="partial", decided_on="2026-12-09", reversal_bp=0
        )
    with pytest.raises(ValidationError, match="is before lodged_on"):
        decide_appeal(store, registry, appeal_id, outcome="upheld", decided_on="2026-12-04")
    reread = get_record(store, registry, "rejection-appeal", appeal_id)
    assert (reread["status"], reread["outcome"], reread["reversal_cents"]) == (
        "under_review",
        "pending",
        0,
    )


def make_active_plan(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "PLAN-1"
) -> dict[str, object]:
    plan = create_sampling_plan(
        store,
        registry,
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "expected_period_kg": 120_000,
            "period_days": 30,
            "min_load_kg": 5_000,
        },
    )
    return activate_sampling_plan(store, registry, int(str(plan["id"])))


def test_create_sampling_plan_sizes_by_band(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    plan = create_sampling_plan(
        store,
        registry,
        {
            "code": "PLAN-1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "expected_period_kg": 120_000,
            "period_days": 30,
        },
    )
    assert plan["status"] == "draft"
    assert (plan["samples_per_period"], plan["sample_kg"], plan["interval_days"]) == (4, 50, 7)
    small = create_sampling_plan(
        store,
        registry,
        {
            "code": "PLAN-2",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "expected_period_kg": 8_000,
            "period_days": 30,
        },
    )
    assert (small["samples_per_period"], small["sample_kg"], small["interval_days"]) == (1, 25, 30)


def test_activate_plan_retires_previous_and_rolls_back(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_plant(store, registry)
    first = make_active_plan(store, registry, ids, "PLAN-1")
    second = make_active_plan(store, registry, ids, "PLAN-2")
    assert (
        get_record(store, registry, "sampling-plan", int(str(first["id"])))["status"] == "retired"
    )
    assert second["status"] == "active"
    with pytest.raises(TransitionError):
        activate_sampling_plan(store, registry, int(str(second["id"])))
    assert (
        get_record(store, registry, "sampling-plan", int(str(second["id"])))["status"] == "active"
    )


def test_schedule_and_collect_sampling_events(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    plan = make_active_plan(store, registry, ids)
    events = schedule_sampling_events(
        store, registry, int(str(plan["id"])), code_prefix="EVT-DEC", start_on="2026-12-01"
    )
    assert [event["code"] for event in events] == [
        "EVT-DEC-01",
        "EVT-DEC-02",
        "EVT-DEC-03",
        "EVT-DEC-04",
    ]
    assert [event["due_on"] for event in events] == [
        "2026-12-01",
        "2026-12-08",
        "2026-12-15",
        "2026-12-22",
    ]
    sample = make_sample(store, registry, ids)
    first_id = int(str(events[0]["id"]))
    collected = collect_sampling_event(
        store, registry, first_id, sample_id=int(str(sample["id"])), collected_on="2026-12-01"
    )
    assert (collected["status"], collected["sample_id"]) == ("collected", sample["id"])
    with pytest.raises(ConflictError, match="not verified"):
        verify_sampling_event(store, registry, first_id)
    transition_record(store, registry, "sample", int(str(sample["id"])), "verified")
    assert verify_sampling_event(store, registry, first_id)["status"] == "verified"
    assert sweep_missed_sampling_events(store, registry, on_date="2026-12-16") == 2
    assert (
        get_record(store, registry, "sampling-event", int(str(events[3]["id"])))["status"] == "due"
    )
    assert waive_sampling_event(store, registry, int(str(events[1]["id"])))["status"] == "waived"


def test_assign_sampling_event_guards(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    plan = make_active_plan(store, registry, ids)
    plan_id = int(str(plan["id"]))
    small_load = make_load(store, registry, ids, "LD-SMALL", net_kg=4_000)
    with pytest.raises(ValidationError, match="below plan minimum"):
        assign_sampling_event(
            store,
            registry,
            code="EVT-S",
            plan_id=plan_id,
            due_on="2026-12-03",
            load_id=int(str(small_load["id"])),
        )
    big_load = make_load(store, registry, ids, "LD-BIG", net_kg=9_000)
    event = assign_sampling_event(
        store,
        registry,
        code="EVT-B",
        plan_id=plan_id,
        due_on="2026-12-03",
        load_id=int(str(big_load["id"])),
    )
    assert (event["status"], event["load_id"]) == ("due", big_load["id"])
    draft = create_sampling_plan(
        store,
        registry,
        {
            "code": "PLAN-DRAFT",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "expected_period_kg": 120_000,
        },
    )
    with pytest.raises(ConflictError, match="not active"):
        assign_sampling_event(
            store, registry, code="EVT-D", plan_id=int(str(draft["id"])), due_on="2026-12-03"
        )
    with pytest.raises(ConflictError, match="not active"):
        schedule_sampling_events(
            store, registry, int(str(draft["id"])), code_prefix="EVT-X", start_on="2026-12-01"
        )


def test_supplier_quality_and_trend_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    seed_december_loads(store, registry, ids)
    rows = supplier_quality(store, period_start="2026-12-01", period_end="2026-12-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["party_code"] == "CITYCO"
    assert (row["load_count"], row["accepted_count"], row["rejected_count"]) == (20, 19, 1)
    assert row["net_kg"] == 200_000
    assert row["contamination_bp"] == 540
    assert row["acceptance_bp"] == 9_500
    assert row["grade"] == "b"
    assert supplier_quality(store, facility_id=999) == []
    trend = contamination_trend(store)
    december = [item for item in trend if item["month"] == "2026-12"]
    assert len(december) == 1
    assert december[0]["material_code"] == "MIXPAPER"
    assert december[0]["contamination_bp"] == 540
    november = [item for item in trend if item["month"] == "2026-11"]
    assert november[0]["contamination_bp"] == 9_000


def test_published_scorecards_report(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    seed_december_loads(store, registry, ids)
    card_id = build_december_card(store, registry, ids, "SC-V1")
    assert published_scorecards(store) == []
    publish_scorecard(store, registry, card_id)
    rows = published_scorecards(store, facility_id=ids["facility_id"])
    assert len(rows) == 1
    assert rows[0]["code"] == "SC-V1"
    assert rows[0]["party_code"] == "CITYCO"
    assert rows[0]["grade"] == "b"
    assert rows[0]["contamination_bp"] == 540


def test_findings_and_audit_summaries(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    audit = make_audit(store, registry, ids)
    audit_id = int(str(audit["id"]))
    start_audit(store, registry, audit_id, on_date="2026-12-10")
    raise_finding(
        store,
        registry,
        {
            "code": "FND-1",
            "audit_id": audit_id,
            "category": "contamination",
            "severity": "critical",
            "title": "Battery",
            "due_on": "2026-12-12",
        },
    )
    raise_finding(
        store,
        registry,
        {
            "code": "FND-2",
            "audit_id": audit_id,
            "category": "housekeeping",
            "severity": "minor",
            "title": "Litter",
            "due_on": "2026-12-20",
        },
    )
    summary = findings_summary(store, "2026-12-13")
    assert summary["overdue"] == 1
    assert summary["open_by_severity"] == [
        {"severity": "critical", "findings": 1},
        {"severity": "minor", "findings": 1},
    ]
    audits = audit_summary(store)
    assert audits["audits_by_status"] == [{"status": "in_progress", "audits": 1}]
    assert audits["findings_by_category"] == [
        {"category": "contamination", "findings": 1},
        {"category": "housekeeping", "findings": 1},
    ]
    assert status_counts(store, "audit_findings") == [{"status": "open", "records": 2}]


def test_appeal_outcomes_report(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    partial = lodge_rejected_appeal(store, registry, ids, "APL-P")
    review_appeal(store, registry, int(str(partial["id"])))
    decide_appeal(
        store,
        registry,
        int(str(partial["id"])),
        outcome="partial",
        decided_on="2026-12-09",
        reversal_bp=4_000,
    )
    upheld = lodge_rejected_appeal(store, registry, ids, "APL-U")
    review_appeal(store, registry, int(str(upheld["id"])))
    decide_appeal(
        store, registry, int(str(upheld["id"])), outcome="upheld", decided_on="2026-12-09"
    )
    report = appeal_outcomes(store)
    assert report["fee_cents"] == 27_500
    assert report["reversal_cents"] == 5_500
    # 5500 / 27500 = 2000 bp exactly.
    assert report["reversal_share_bp"] == 2_000
    assert report["by_outcome"] == [
        {"outcome": "partial", "appeals": 1, "fee_cents": 13_750, "reversal_cents": 5_500},
        {"outcome": "upheld", "appeals": 1, "fee_cents": 13_750, "reversal_cents": 0},
    ]


def test_sampling_compliance_report(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    plan = make_active_plan(store, registry, ids)
    events = schedule_sampling_events(
        store, registry, int(str(plan["id"])), code_prefix="EVT-DEC", start_on="2026-12-01"
    )
    sample = make_sample(store, registry, ids)
    collect_sampling_event(
        store,
        registry,
        int(str(events[0]["id"])),
        sample_id=int(str(sample["id"])),
        collected_on="2026-12-01",
    )
    waive_sampling_event(store, registry, int(str(events[1]["id"])))
    sweep_missed_sampling_events(store, registry, on_date="2026-12-16")
    rows = sampling_compliance(store, facility_id=ids["facility_id"])
    assert len(rows) == 1
    row = rows[0]
    assert row["plan_code"] == "PLAN-1"
    assert (row["events"], row["done"], row["missed"], row["waived"], row["due"]) == (4, 1, 1, 1, 1)
    # 1 done of 3 non-waived, floored: 3333 bp.
    assert row["compliance_bp"] == 3_333
    assert sampling_compliance(store, facility_id=999) == []


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> object:
    assert main(["--db", str(db), *argv]) == 0
    return json.loads(capsys.readouterr().out)


def seed_cli_plant(capsys: pytest.CaptureFixture[str], db: Path) -> dict[str, int]:
    facility = invoke(
        capsys, db, "facility", "add", "--code", "MRF1", "--name", "North", "--city", "Leeds"
    )
    party = invoke(
        capsys, db, "party", "add", "--code", "CITYCO", "--name", "City Co", "--kind", "supplier"
    )
    material = invoke(
        capsys,
        db,
        "material",
        "add",
        "--code",
        "MIXPAPER",
        "--name",
        "Paper",
        "--category",
        "paper",
    )
    assert isinstance(facility, dict) and isinstance(party, dict) and isinstance(material, dict)
    return {
        "facility_id": int(str(facility["id"])),
        "party_id": int(str(party["id"])),
        "material_id": int(str(material["id"])),
    }


def test_cli_scorecard_and_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    ids = seed_cli_plant(capsys, db)
    load = invoke(
        capsys,
        db,
        "receive-load",
        "--code",
        "LD-1",
        "--facility-id",
        str(ids["facility_id"]),
        "--party-id",
        str(ids["party_id"]),
        "--material-id",
        str(ids["material_id"]),
        "--gross-kg",
        "22000",
        "--tare-kg",
        "12000",
        "--contamination-bp",
        "400",
        "--arrived-on",
        "2026-12-01",
    )
    assert isinstance(load, dict) and load["status"] == "accepted"
    card = invoke(
        capsys,
        db,
        "build-scorecard",
        "--code",
        "SC-DEC",
        "--party-id",
        str(ids["party_id"]),
        "--facility-id",
        str(ids["facility_id"]),
        "--period-start",
        "2026-12-01",
        "--period-end",
        "2026-12-31",
    )
    assert isinstance(card, dict)
    assert (card["contamination_bp"], card["acceptance_bp"], card["grade"]) == (400, 10_000, "a")
    published = invoke(capsys, db, "publish-scorecard", "--scorecard-id", str(card["id"]))
    assert isinstance(published, dict) and published["status"] == "published"
    rows = invoke(capsys, db, "supplier-quality")
    assert isinstance(rows, dict)
    assert rows["rows"][0]["grade"] == "a"
    cards = invoke(capsys, db, "published-scorecards")
    assert isinstance(cards, dict) and cards["rows"][0]["code"] == "SC-DEC"
    trend = invoke(capsys, db, "contamination-trend")
    assert isinstance(trend, dict) and trend["rows"][0]["contamination_bp"] == 400


def test_cli_appeal_sampling_and_permissions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "plant.db"
    ids = seed_cli_plant(capsys, db)
    load = invoke(
        capsys,
        db,
        "receive-load",
        "--code",
        "LD-R",
        "--facility-id",
        str(ids["facility_id"]),
        "--party-id",
        str(ids["party_id"]),
        "--material-id",
        str(ids["material_id"]),
        "--gross-kg",
        "24500",
        "--tare-kg",
        "12000",
        "--contamination-bp",
        "3200",
        "--arrived-on",
        "2026-12-01",
    )
    assert isinstance(load, dict) and load["status"] == "rejected"
    appeal = invoke(
        capsys,
        db,
        "lodge-appeal",
        "--code",
        "APL-1",
        "--load-id",
        str(load["id"]),
        "--grounds",
        "Unrepresentative sample",
        "--lodged-on",
        "2026-12-05",
        "--fee-cents-per-tonne",
        "900",
        "--flat-fee-cents",
        "2500",
    )
    assert isinstance(appeal, dict) and appeal["fee_cents"] == 13_750
    invoke(capsys, db, "review-appeal", "--appeal-id", str(appeal["id"]))
    decided = invoke(
        capsys,
        db,
        "decide-appeal",
        "--appeal-id",
        str(appeal["id"]),
        "--outcome",
        "partial",
        "--decided-on",
        "2026-12-09",
        "--reversal-bp",
        "4000",
    )
    assert isinstance(decided, dict) and decided["reversal_cents"] == 5_500
    outcomes = invoke(capsys, db, "appeal-outcomes")
    assert isinstance(outcomes, dict) and outcomes["reversal_share_bp"] == 4_000
    plan = invoke(
        capsys,
        db,
        "create-sampling-plan",
        "--code",
        "PLAN-1",
        "--facility-id",
        str(ids["facility_id"]),
        "--material-id",
        str(ids["material_id"]),
        "--expected-period-kg",
        "120000",
    )
    assert isinstance(plan, dict) and plan["samples_per_period"] == 4
    invoke(capsys, db, "activate-sampling-plan", "--plan-id", str(plan["id"]))
    scheduled = invoke(
        capsys,
        db,
        "schedule-sampling",
        "--plan-id",
        str(plan["id"]),
        "--code-prefix",
        "EVT-DEC",
        "--start-on",
        "2026-12-01",
    )
    assert isinstance(scheduled, dict) and len(scheduled["events"]) == 4
    compliance = invoke(capsys, db, "sampling-compliance")
    assert isinstance(compliance, dict) and compliance["rows"][0]["compliance_bp"] == 0
    assert permission_for_command("decide-appeal", None) == "quality.write"
    assert permission_for_command("supplier-quality", None) == "report.view"
    assert COMMAND_PERMISSIONS["build-scorecard"] == "quality.write"


def test_sampling_scope_guards(store: Store, registry: SpecRegistry) -> None:
    ids = seed_plant(store, registry)
    with pytest.raises(ValidationError, match="target_bp must be between"):
        classify_contamination(100, -1, 2_500)
    empty_plan = create_sampling_plan(
        store,
        registry,
        {
            "code": "PLAN-EMPTY",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "expected_period_kg": 0,
        },
    )
    activate_sampling_plan(store, registry, int(str(empty_plan["id"])))
    with pytest.raises(ConflictError, match="requires no samples"):
        schedule_sampling_events(
            store,
            registry,
            int(str(empty_plan["id"])),
            code_prefix="EVT-E",
            start_on="2026-12-01",
        )
    plan = create_sampling_plan(
        store,
        registry,
        {
            "code": "PLAN-PARTY",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "party_id": ids["buyer_id"],
            "expected_period_kg": 120_000,
        },
    )
    activate_sampling_plan(store, registry, int(str(plan["id"])))
    load = make_load(store, registry, ids, "LD-SCOPE")
    with pytest.raises(ValidationError, match="does not match the sampling plan party"):
        assign_sampling_event(
            store,
            registry,
            code="EVT-P",
            plan_id=int(str(plan["id"])),
            due_on="2026-12-03",
            load_id=int(str(load["id"])),
        )
    other_material = create_record(
        store,
        registry,
        "material",
        {"code": "GLASS", "name": "Glass", "category": "glass"},
    )
    glass_load = create_record(
        store,
        registry,
        "load",
        {
            "code": "LD-GLASS",
            "facility_id": ids["facility_id"],
            "party_id": ids["supplier_id"],
            "material_id": int(str(other_material["id"])),
            "gross_kg": 22_000,
            "tare_kg": 12_000,
            "net_kg": 10_000,
            "arrived_on": "2026-12-01",
        },
    )
    glass_load = transition_record(store, registry, "load", int(str(glass_load["id"])), "accepted")
    with pytest.raises(ValidationError, match="facility/material"):
        assign_sampling_event(
            store,
            registry,
            code="EVT-G",
            plan_id=int(str(plan["id"])),
            due_on="2026-12-03",
            load_id=int(str(glass_load["id"])),
        )
    event = assign_sampling_event(
        store, registry, code="EVT-NONE", plan_id=int(str(plan["id"])), due_on="2026-12-03"
    )
    with pytest.raises(ConflictError, match="has no sample to verify"):
        verify_sampling_event(store, registry, int(str(event["id"])))
    glass_sample = create_record(
        store,
        registry,
        "sample",
        {
            "code": "SMP-GLASS",
            "facility_id": ids["facility_id"],
            "material_id": int(str(other_material["id"])),
            "sample_kg": 50,
            "sampled_on": "2026-12-03",
        },
    )
    with pytest.raises(ValidationError, match="sample does not match"):
        collect_sampling_event(
            store,
            registry,
            int(str(event["id"])),
            sample_id=int(str(glass_sample["id"])),
            collected_on="2026-12-03",
        )
