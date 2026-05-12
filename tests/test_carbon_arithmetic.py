"""Carbon arithmetic rules, exact values throughout."""

import pytest

from sortmark.carbon import (
    abatement_cost_cents_per_tonne,
    annualised_kg,
    credit_cost_cents,
    credit_standing,
    discrepancy_bp,
    discrepancy_kg,
    emissions_kg,
    factor_valid_on,
    implied_price_cents_per_tonne,
    intensity_kg_per_tonne,
    materiality_threshold_kg,
    net_emissions_kg,
    offset_balance_kg,
    offset_coverage_bp,
    project_lifetime_saving_kg,
    project_payback_months,
    reduction_achieved_bp,
    retirement_share_bp,
    saving_share_bp,
    scope_share_bp,
    scope_total_kg,
    suggested_opinion,
    target_kg_from_reduction,
    target_progress_bp,
    target_standing,
)
from sortmark.validation import ValidationError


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


def test_target_ceiling_from_reduction_share() -> None:
    assert target_kg_from_reduction(1_000_000, 4200) == 580000
    # 58 percent of 1,000,001 is 580000.58, half up.
    assert target_kg_from_reduction(1_000_001, 4200) == 580001
    assert target_kg_from_reduction(1_000_000, 0) == 1_000_000
    assert target_kg_from_reduction(1_000_000, 10000) == 0
    with pytest.raises(ValidationError):
        target_kg_from_reduction(1_000_000, 10001)


def test_reduction_achieved_and_target_progress() -> None:
    assert reduction_achieved_bp(1_000_000, 580000) == 4200
    assert reduction_achieved_bp(1_000_000, 1_000_000) == 0
    assert reduction_achieved_bp(1_000_000, 1_100_000) == -1000
    assert reduction_achieved_bp(1_000_000, 333333) == 6666
    # Half the required 420,000 kg cut is 5000 bp of progress.
    assert target_progress_bp(1_000_000, 580000, 790000) == 5000
    assert target_progress_bp(1_000_000, 580000, 580000) == 10000
    assert target_progress_bp(1_000_000, 580000, 370000) == 15000
    assert target_progress_bp(1_000_000, 580000, 1_210_000) == -5000
    with pytest.raises(ValidationError):
        target_progress_bp(580000, 580000, 500000)


def test_target_standing_bands() -> None:
    assert target_standing(1_000_000, 580000, 580000) == "met"
    assert target_standing(1_000_000, 580000, 500000) == "met"
    assert target_standing(1_000_000, 580000, 790000) == "on_track"
    assert target_standing(1_000_000, 580000, 900000) == "behind"
    assert target_standing(1_000_000, 580000, 1_000_000) == "behind"
    assert target_standing(1_000_000, 580000, 1_100_000) == "grown"


def test_project_payback_lifetime_and_abatement_cost() -> None:
    assert project_payback_months(1_200_000, 400000) == 36
    assert project_payback_months(1_000_001, 400000) == 31
    assert project_payback_months(0, 400000) == 0
    with pytest.raises(ValidationError):
        project_payback_months(1_200_000, 0)
    assert project_lifetime_saving_kg(50000, 10) == 500000
    # Savings repay capex many times over: cost floors at zero.
    assert abatement_cost_cents_per_tonne(1_200_000, 400000, 50000, 10) == 0
    # Net 4,000,000 cents over 500 lifetime tonnes is 8000/t.
    assert abatement_cost_cents_per_tonne(5_000_000, 100000, 50000, 10) == 8000
    assert abatement_cost_cents_per_tonne(2500, 0, 1000, 1) == 2500
    assert saving_share_bp(25000, 50000) == 5000
    assert saving_share_bp(10000, 30000) == 3333
    assert saving_share_bp(60000, 50000) == 12000


def test_materiality_and_discrepancy() -> None:
    assert materiality_threshold_kg(58600, 500) == 2930
    assert materiality_threshold_kg(100001, 500) == 5000
    # Exactly half a kilogram at the threshold rounds up.
    assert materiality_threshold_kg(100010, 500) == 5001
    with pytest.raises(ValidationError):
        materiality_threshold_kg(58600, 10001)
    assert discrepancy_kg(58600, 57000) == 1600
    assert discrepancy_kg(57000, 58600) == 1600
    assert discrepancy_kg(58600, 58600) == 0
    # 1600/58600 = 273.04 bp floored.
    assert discrepancy_bp(58600, 57000) == 273


def test_suggested_opinion_bands() -> None:
    assert suggested_opinion(100000, 100000, 500) == "unqualified"
    # Gap exactly at materiality is still unqualified.
    assert suggested_opinion(100000, 95000, 500) == "unqualified"
    assert suggested_opinion(100000, 94000, 500) == "qualified"
    # Gap at twice materiality is still qualified.
    assert suggested_opinion(100000, 90000, 500) == "qualified"
    assert suggested_opinion(100000, 89000, 500) == "adverse"
    assert suggested_opinion(58600, 50000, 500) == "adverse"
