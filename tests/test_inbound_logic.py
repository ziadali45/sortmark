"""Inbound quality logic: exact rates, lifecycles, transactions."""

import pytest

from sortmark.errors import ValidationError
from sortmark.inbound_quality import (
    acceptance_bp,
    rate_bp,
    rejection_bp,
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
