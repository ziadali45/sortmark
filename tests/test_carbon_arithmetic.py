"""Carbon arithmetic rules, exact values throughout."""

import pytest

from sortmark.carbon import (
    annualised_kg,
    credit_cost_cents,
    credit_standing,
    emissions_kg,
    factor_valid_on,
    implied_price_cents_per_tonne,
    intensity_kg_per_tonne,
    net_emissions_kg,
    offset_balance_kg,
    offset_coverage_bp,
    retirement_share_bp,
    scope_share_bp,
    scope_total_kg,
)
from sortmark.errors import ValidationError


def test_emissions_from_milli_units_and_milli_factor() -> None:
    # 12,500 litres of diesel at 2.680 kg per litre.
    assert emissions_kg(12_500_000, 2680) == 33500
    # 1,000,000 kWh at 0.207 kg per kWh.
    assert emissions_kg(1_000_000_000, 207) == 207000
    # 40,000 tonne-km at 0.110 kg per tonne-km.
    assert emissions_kg(40_000_000, 110) == 4400
    assert emissions_kg(0, 2680) == 0
    assert emissions_kg(12_500_000, 0) == 0


def test_emissions_round_half_up_once_at_the_line() -> None:
    # 500 units at 0.001 kg is exactly half a kilogram.
    assert emissions_kg(500_000, 1) == 1
    assert emissions_kg(499_999, 1) == 0
    assert emissions_kg(1_500_000, 1) == 2
    # 1.5 litres of diesel is 4.02 kg, stored as 4.
    assert emissions_kg(1500, 2680) == 4
    with pytest.raises(ValidationError):
        emissions_kg(-1, 2680)
    with pytest.raises(ValidationError):
        emissions_kg(1000, -1)


def test_scope_totals_and_shares() -> None:
    assert scope_total_kg(33500, 20700, 4400) == 58600
    assert scope_total_kg(0, 0, 0) == 0
    # 33500/58600 = 5716.72 bp floored; 20700/58600 = 3532.42.
    assert scope_share_bp(33500, 58600) == 5716
    assert scope_share_bp(20700, 58600) == 3532
    assert scope_share_bp(4400, 58600) == 750
    assert scope_share_bp(0, 0) == 0
    assert scope_share_bp(58600, 58600) == 10000


def test_net_emissions_and_offset_coverage() -> None:
    assert net_emissions_kg(100000, 25000) == 75000
    assert net_emissions_kg(100000, 100000) == 0
    # Over-retirement reports negative, never a clamped zero.
    assert net_emissions_kg(100000, 120000) == -20000
    assert offset_coverage_bp(100000, 25000) == 2500
    assert offset_coverage_bp(100000, 120000) == 12000
    assert offset_coverage_bp(0, 0) == 0
    # 1/3 coverage floors to 3333 bp.
    assert offset_coverage_bp(30000, 10000) == 3333


def test_annualised_and_intensity() -> None:
    assert annualised_kg(36500, 365) == 36500
    # 73000 kg in 182 days scales to 146401.09, half up.
    assert annualised_kg(73000, 182) == 146401
    assert annualised_kg(1000, 30) == 12167
    assert annualised_kg(0, 90) == 0
    with pytest.raises(ValidationError):
        annualised_kg(1000, 0)
    assert intensity_kg_per_tonne(50000, 2_000_000) == 25
    assert intensity_kg_per_tonne(33333, 1_000_000) == 33
    # 33.5 kg per tonne rounds half up to 34.
    assert intensity_kg_per_tonne(33500, 1_000_000) == 34
    with pytest.raises(ValidationError):
        intensity_kg_per_tonne(1000, 0)


def test_factor_validity_window_is_inclusive() -> None:
    assert factor_valid_on("2026-01-01", "2026-12-31", "2026-01-01") is True
    assert factor_valid_on("2026-01-01", "2026-12-31", "2026-12-31") is True
    assert factor_valid_on("2026-01-01", "2026-12-31", "2025-12-31") is False
    assert factor_valid_on("2026-01-01", "2026-12-31", "2027-01-01") is False
    assert factor_valid_on("2026-01-01", "", "2031-06-15") is True
    with pytest.raises(ValidationError):
        factor_valid_on("2026-13-01", "", "2026-06-15")


def test_offset_balance_share_and_standing() -> None:
    assert offset_balance_kg(100000, 0) == 100000
    assert offset_balance_kg(100000, 40000) == 60000
    assert offset_balance_kg(100000, 100000) == 0
    with pytest.raises(ValidationError):
        offset_balance_kg(100000, 100001)
    assert retirement_share_bp(100000, 40000) == 4000
    assert retirement_share_bp(30000, 10000) == 3333
    assert credit_standing(100000, 0) == "held"
    assert credit_standing(100000, 1) == "partially_retired"
    assert credit_standing(100000, 99999) == "partially_retired"
    assert credit_standing(100000, 100000) == "fully_retired"


def test_credit_pricing_in_cents() -> None:
    # 100 tonnes at 2500 cents per tonne.
    assert credit_cost_cents(100000, 2500) == 250000
    # 1.5 tonnes at 3333 cents is 4999.5 cents, half up.
    assert credit_cost_cents(1500, 3333) == 5000
    assert credit_cost_cents(0, 2500) == 0
    assert credit_cost_cents(100000, 0) == 0
    assert implied_price_cents_per_tonne(250000, 100000) == 2500
    assert implied_price_cents_per_tonne(5000, 1500) == 3333
    with pytest.raises(ValidationError):
        implied_price_cents_per_tonne(5000, 0)
