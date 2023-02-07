"""Inbound quality logic: exact rates, lifecycles, transactions."""

import pytest

from sortmark.errors import ValidationError
from sortmark.inbound_quality import (
    acceptance_bp,
    classify_contamination,
    grade_for,
    rate_bp,
    rejection_bp,
    rejection_fee_cents,
    required_samples,
    reversal_for,
    sample_size_kg,
    sampling_band,
    sampling_due_dates,
    sampling_interval_days,
    weighted_contamination_bp,
)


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
    assert grade_for(500, 9_500) == "a"
    assert grade_for(0, 10_000) == "a"
    assert grade_for(501, 10_000) == "b"
    assert grade_for(500, 9_499) == "b"
    assert grade_for(1_000, 9_000) == "b"
    assert grade_for(1_001, 10_000) == "c"
    assert grade_for(2_000, 8_000) == "c"
    assert grade_for(2_001, 10_000) == "d"
    assert grade_for(0, 7_999) == "d"
    assert grade_for(10_000, 0) == "d"
    with pytest.raises(ValidationError, match="contamination_bp must be between"):
        grade_for(-1, 9_500)
    with pytest.raises(ValidationError, match="acceptance_bp must be between"):
        grade_for(500, 10_001)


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
