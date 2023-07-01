from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.contracts import (
    fulfilment_bp,
    indexed_price_cents,
    price_score_bp,
    service_credit_cents,
    validate_weights,
    weighted_score_bp,
)
from sortmark.domain_contracts import register_contracts
from sortmark.errors import ValidationError
from sortmark.schema_contracts import CONTRACT_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    register_contracts(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "contracts.db")
    opened.migrate((*all_migrations(), *CONTRACT_MIGRATIONS))
    yield opened
    opened.close()


def test_validate_weights_exact() -> None:
    assert validate_weights(6000, 2500, 1500) == (6000, 2500, 1500)
    assert validate_weights(10000, 0, 0) == (10000, 0, 0)
    with pytest.raises(ValidationError):
        validate_weights(6000, 2500, 1400)
    with pytest.raises(ValidationError):
        validate_weights(6000, 2500, 1600)
    with pytest.raises(ValidationError):
        validate_weights(-1, 5000, 5001)
    with pytest.raises(ValidationError):
        validate_weights(10001, 0, 0)


def test_price_score_exact_values() -> None:
    assert price_score_bp(12000, 12000) == 10000
    # 12000/13500 = 8888.88... bp, half-up to 8889.
    assert price_score_bp(13500, 12000) == 8889
    assert price_score_bp(24000, 12000) == 5000
    # 10000/30000 = 3333.33... bp, rounds down to 3333.
    assert price_score_bp(30000, 10000) == 3333
    with pytest.raises(ValidationError):
        price_score_bp(0, 12000)
    with pytest.raises(ValidationError):
        price_score_bp(12000, 0)
    with pytest.raises(ValidationError):
        price_score_bp(11000, 12000)


def test_weighted_score_exact_values() -> None:
    weights = (6000, 2500, 1500)
    # Cheapest bid: 10000*.60 + 8000*.25 + 7000*.15 = 9050 exactly.
    assert weighted_score_bp(10000, 8000, 7000, weights) == 9050
    # (8889*6000 + 9000*2500 + 8500*1500) / 10000 = 8858.4 -> 8858.
    assert weighted_score_bp(8889, 9000, 8500, weights) == 8858
    # Half-up once: (5001*5000 + 0 + 0) / 10000 = 2500.5 -> 2501.
    assert weighted_score_bp(5001, 0, 0, (5000, 5000, 0)) == 2501
    with pytest.raises(ValidationError):
        weighted_score_bp(10001, 0, 0, weights)
    with pytest.raises(ValidationError):
        weighted_score_bp(5000, 5000, 5000, (6000, 2500, 1400))


def test_indexed_price_collar_exact() -> None:
    # Rise capped at 300 bp: 13200 * 1.03 = 13596.
    assert indexed_price_cents(13200, 420, cap_bp=300, floor_bp=200) == (300, 13596)
    # Fall floored at 200 bp: 13200 * 0.98 = 12936.
    assert indexed_price_cents(13200, -450, cap_bp=300, floor_bp=200) == (-200, 12936)
    # Inside the collar the movement passes through: 13200 * 1.015.
    assert indexed_price_cents(13200, 150, cap_bp=300, floor_bp=200) == (150, 13398)
    assert indexed_price_cents(13200, 0, cap_bp=300, floor_bp=200) == (0, 13200)
    # 9999 * 1.0333 = 10331.9667, half-up to 10332.
    assert indexed_price_cents(9999, 333, cap_bp=1000, floor_bp=1000) == (333, 10332)
    with pytest.raises(ValidationError):
        indexed_price_cents(-1, 100, cap_bp=300, floor_bp=200)
    with pytest.raises(ValidationError):
        indexed_price_cents(13200, 100, cap_bp=10001, floor_bp=200)


def test_service_credit_exact_values() -> None:
    # Milestone value 120 t x 13200 = 1,584,000; shortfall 30 t is
    # worth 396,000 and 500 bp of that is exactly 19,800.
    short = service_credit_cents(
        target_kg=120000,
        achieved_kg=90000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=0,
        late_rate_bp_per_day=25,
    )
    assert short.milestone_value_cents == 1584000
    assert short.shortfall_kg == 30000
    assert short.shortfall_cents == 19800
    assert short.late_cents == 0
    assert short.amount_cents == 19800
    assert short.kind == "shortfall"
    # Ten late days at 25 bp/day = 250 bp of 1,584,000 = 39,600.
    late = service_credit_cents(
        target_kg=120000,
        achieved_kg=120000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=10,
        late_rate_bp_per_day=25,
    )
    assert late.amount_cents == 39600
    assert late.kind == "late"
    both = service_credit_cents(
        target_kg=120000,
        achieved_kg=90000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=10,
        late_rate_bp_per_day=25,
    )
    assert both.amount_cents == 59400
    assert both.kind == "shortfall_and_late"
    met = service_credit_cents(
        target_kg=120000,
        achieved_kg=125000,
        price_cents_per_tonne=13200,
        credit_rate_bp=500,
        days_late=0,
        late_rate_bp_per_day=25,
    )
    assert met.amount_cents == 0
    assert met.kind == "other"
    # Total is capped at the milestone value, never above it.
    capped = service_credit_cents(
        target_kg=120000,
        achieved_kg=0,
        price_cents_per_tonne=13200,
        credit_rate_bp=10000,
        days_late=100,
        late_rate_bp_per_day=200,
    )
    assert capped.amount_cents == 1584000
    with pytest.raises(ValidationError):
        service_credit_cents(
            target_kg=-1,
            achieved_kg=0,
            price_cents_per_tonne=13200,
            credit_rate_bp=500,
            days_late=0,
            late_rate_bp_per_day=25,
        )


def test_fulfilment_bp_exact() -> None:
    assert fulfilment_bp(90000, 120000) == 7500
    assert fulfilment_bp(120000, 120000) == 10000
    assert fulfilment_bp(130000, 120000) == 10833
    assert fulfilment_bp(100, 0) == 0
    with pytest.raises(ValidationError):
        fulfilment_bp(-1, 120000)
