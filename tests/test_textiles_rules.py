"""Textile pure rules: composition, wear bands, yields, targets."""

import pytest

from sortmark.textiles import (
    average_item_grams,
    composition_total_bp,
    contamination_kg,
    dominant_fibre,
    fibre_kg,
    net_kg_after_contamination,
    output_share_bp,
    over_contamination_limit,
    rag_waste_kg,
    rag_yield_bp,
    recovered_kg,
    require_composition,
    reuse_grade_for_wear,
    sorting_residue_kg,
    sorting_yield_bp,
    target_attainment_bp,
    target_shortfall_kg,
    target_standing,
    throughput_kg_per_hour,
    value_per_item_cents,
    weekly_rate_kg,
)
from sortmark.validation import ValidationError


def test_composition_must_sum_to_whole() -> None:
    assert composition_total_bp(6000, 2500, 1000, 500) == 10000
    assert require_composition(6000, 2500, 1000, 500) == 10000
    assert require_composition(10000, 0, 0, 0) == 10000
    with pytest.raises(ValidationError):
        require_composition(6000, 2500, 1000, 499)
    with pytest.raises(ValidationError):
        require_composition(6000, 2500, 1000, 501)
    with pytest.raises(ValidationError):
        composition_total_bp(10001, 0, 0, 0)
    with pytest.raises(ValidationError):
        composition_total_bp(-1, 5000, 5000, 1)


def test_dominant_fibre_and_fibre_kg() -> None:
    assert dominant_fibre(6000, 2500, 1000, 500) == "cotton"
    assert dominant_fibre(1000, 7000, 1000, 1000) == "polyester"
    assert dominant_fibre(2500, 2500, 2500, 2500) == "cotton"
    assert dominant_fibre(0, 0, 0, 10000) == "other"
    assert fibre_kg(1800, 6000) == 1080
    assert fibre_kg(1800, 500) == 90
    assert fibre_kg(333, 3333) == 111
    assert fibre_kg(0, 6000) == 0


def test_net_kg_rounds_half_up_once() -> None:
    assert net_kg_after_contamination(2000, 1000) == 1800
    assert net_kg_after_contamination(1001, 333) == 968
    assert net_kg_after_contamination(1000, 0) == 1000
    assert net_kg_after_contamination(1000, 10000) == 0
    assert contamination_kg(2000, 1000) == 200
    assert contamination_kg(1001, 333) == 33
    assert over_contamination_limit(1500, 1500) is False
    assert over_contamination_limit(1501, 1500) is True
    assert over_contamination_limit(0, 0) is False


def test_reuse_grade_bands_belong_to_better_grade() -> None:
    assert reuse_grade_for_wear(0) == "premium"
    assert reuse_grade_for_wear(2000) == "premium"
    assert reuse_grade_for_wear(2001) == "standard"
    assert reuse_grade_for_wear(4500) == "standard"
    assert reuse_grade_for_wear(4501) == "export"
    assert reuse_grade_for_wear(7000) == "export"
    assert reuse_grade_for_wear(7001) == "downgrade"
    assert reuse_grade_for_wear(10000) == "downgrade"
    with pytest.raises(ValidationError):
        reuse_grade_for_wear(10001)


def test_item_averages_round_half_up() -> None:
    assert average_item_grams(480, 1200) == 400
    assert average_item_grams(100, 333) == 300
    assert value_per_item_cents(86400, 1200) == 72
    assert value_per_item_cents(100, 3) == 33
    with pytest.raises(ValidationError):
        average_item_grams(100, 0)


def test_sorting_yield_residue_and_throughput() -> None:
    assert recovered_kg(600, 500, 400) == 1500
    assert sorting_residue_kg(1700, 600, 500, 400) == 200
    assert sorting_residue_kg(1500, 600, 500, 400) == 0
    assert sorting_yield_bp(1700, 600, 500, 400) == 8823
    assert sorting_yield_bp(1500, 600, 500, 400) == 10000
    assert output_share_bp(600, 1700) == 3529
    assert output_share_bp(0, 1700) == 0
    assert throughput_kg_per_hour(1700, 240) == 425
    assert throughput_kg_per_hour(100, 7) == 857
    with pytest.raises(ValidationError):
        sorting_residue_kg(1000, 600, 500, 400)
    with pytest.raises(ValidationError):
        throughput_kg_per_hour(100, 0)


def test_rag_yield_and_waste() -> None:
    assert rag_waste_kg(500, 430) == 70
    assert rag_yield_bp(500, 430) == 8600
    assert rag_yield_bp(3, 1) == 3333
    assert rag_yield_bp(500, 500) == 10000
    with pytest.raises(ValidationError):
        rag_waste_kg(500, 501)
    with pytest.raises(ValidationError):
        rag_yield_bp(0, 0)


def test_target_attainment_standing_and_weekly_rate() -> None:
    assert target_attainment_bp(500000, 500000) == 10000
    assert target_attainment_bp(123456, 500000) == 2469
    assert target_attainment_bp(600000, 500000) == 12000
    assert target_shortfall_kg(123456, 500000) == 376544
    assert target_shortfall_kg(600000, 500000) == 0
    assert target_standing(500000, 500000) == "met"
    assert target_standing(0, 500000) == "not_started"
    assert target_standing(250000, 500000) == "on_track"
    assert target_standing(249999, 500000) == "behind"
    assert weekly_rate_kg(500000, 365) == 9589
    assert weekly_rate_kg(700, 7) == 700
