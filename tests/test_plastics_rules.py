"""Plastics pure rules: grading, sampling, wash, flake, extrusion."""

import pytest

from sortmark.plastics import (
    bale_grade_for_contamination,
    bale_grade_share_bp,
    bale_value_cents,
    contamination_kg,
    dry_flake_kg,
    effective_bale_price_cents_per_kg,
    extrusion_scrap_kg,
    extrusion_yield_bp,
    fines_share_bp,
    flake_value_cents,
    flake_waste_kg,
    flake_yield_bp,
    net_kg_after_contamination,
    over_contamination_limit,
    sample_contamination_bp,
    sample_verdict,
    stage_recovery_bp,
    throughput_kg_per_hour,
    wash_loss_bp,
    wash_loss_kg,
    wash_yield_bp,
)
from sortmark.validation import ValidationError


def test_net_kg_rounds_half_up_once() -> None:
    assert net_kg_after_contamination(1000, 800) == 920
    assert net_kg_after_contamination(1001, 333) == 968
    assert net_kg_after_contamination(1000, 0) == 1000
    assert net_kg_after_contamination(1000, 10000) == 0
    assert contamination_kg(1000, 800) == 80
    assert contamination_kg(1001, 333) == 33
    assert over_contamination_limit(800, 800) is False
    assert over_contamination_limit(801, 800) is True
    assert over_contamination_limit(0, 0) is False
    with pytest.raises(ValidationError):
        net_kg_after_contamination(1000, 10001)


def test_bale_grade_bands_belong_to_better_grade() -> None:
    assert bale_grade_for_contamination(0) == "premium"
    assert bale_grade_for_contamination(300) == "premium"
    assert bale_grade_for_contamination(301) == "standard"
    assert bale_grade_for_contamination(800) == "standard"
    assert bale_grade_for_contamination(801) == "downgrade"
    assert bale_grade_for_contamination(1500) == "downgrade"
    assert bale_grade_for_contamination(1501) == "reject"
    assert bale_grade_for_contamination(10000) == "reject"
    with pytest.raises(ValidationError):
        bale_grade_for_contamination(-1)


def test_bale_value_applies_grade_share_once() -> None:
    assert bale_grade_share_bp("premium") == 10000
    assert bale_grade_share_bp("standard") == 9000
    assert bale_grade_share_bp("downgrade") == 7000
    assert bale_grade_share_bp("reject") == 0
    assert bale_value_cents(920, 35, "standard") == 28980
    assert bale_value_cents(920, 35, "premium") == 32200
    assert bale_value_cents(920, 35, "reject") == 0
    assert effective_bale_price_cents_per_kg(35, "standard") == 32
    assert effective_bale_price_cents_per_kg(35, "downgrade") == 25
    with pytest.raises(ValidationError):
        bale_grade_share_bp("export")


def test_sample_bp_floors_and_verdict_bands() -> None:
    assert sample_contamination_bp(1000, 37) == 370
    assert sample_contamination_bp(1000, 80) == 800
    assert sample_contamination_bp(3, 1) == 3333
    assert sample_contamination_bp(1000, 0) == 0
    assert sample_verdict(800, 800) == "pass"
    assert sample_verdict(801, 800) == "marginal"
    assert sample_verdict(1300, 800) == "marginal"
    assert sample_verdict(1301, 800) == "fail"
    with pytest.raises(ValidationError):
        sample_contamination_bp(100, 101)
    with pytest.raises(ValidationError):
        sample_contamination_bp(0, 0)


def test_wash_loss_yield_and_throughput() -> None:
    assert wash_loss_kg(900, 810) == 90
    assert wash_loss_kg(900, 900) == 0
    assert wash_loss_bp(900, 810) == 1000
    assert wash_loss_bp(3, 2) == 3333
    assert wash_yield_bp(900, 810) == 9000
    assert throughput_kg_per_hour(900, 180) == 300
    assert throughput_kg_per_hour(100, 7) == 857
    with pytest.raises(ValidationError):
        wash_loss_kg(900, 901)
    with pytest.raises(ValidationError):
        throughput_kg_per_hour(100, 0)


def test_flake_yield_waste_dry_weight_and_value() -> None:
    assert flake_waste_kg(810, 700, 60) == 50
    assert flake_waste_kg(760, 700, 60) == 0
    assert flake_yield_bp(810, 700) == 8641
    assert fines_share_bp(810, 60) == 740
    assert dry_flake_kg(700, 200) == 686
    assert dry_flake_kg(333, 333) == 322
    assert flake_value_cents(700, 55) == 38500
    with pytest.raises(ValidationError):
        flake_waste_kg(810, 760, 60)
    with pytest.raises(ValidationError):
        flake_yield_bp(0, 0)


def test_extrusion_yield_scrap_and_stage_recovery() -> None:
    assert extrusion_scrap_kg(700, 630) == 70
    assert extrusion_yield_bp(700, 630) == 9000
    assert extrusion_yield_bp(3, 1) == 3333
    assert stage_recovery_bp(630, 1000) == 6300
    assert stage_recovery_bp(920, 1000) == 9200
    with pytest.raises(ValidationError):
        extrusion_scrap_kg(700, 701)
    with pytest.raises(ValidationError):
        stage_recovery_bp(1001, 1000)
