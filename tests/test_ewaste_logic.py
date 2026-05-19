"""E-waste rules: exact yields, pricing, hazard bands and fees."""

import pytest

from sortmark.ewaste import (
    battery_disposal_fee_cents,
    battery_hazard_class,
    battery_risk_score,
    blend_recovery_bp,
    board_price_cents_per_kg,
    board_value_at_price_cents,
    board_value_cents,
    cable_price_cents_per_kg,
    cable_value_cents,
    copper_grams,
    damaged_share_bp,
    data_bearing_share_bp,
    destruction_discount_bp,
    destruction_fee_at_rate_cents,
    destruction_fee_cents,
    dismantle_loss_grams,
    expected_recovered_grams,
    grams_per_unit,
    hazardous_disposal_cents,
    hazardous_rate_cents_per_kg,
    intake_value_cents,
    intake_verdict,
    recovery_yield_bp,
    shipment_handling_cents,
    shipment_net_cents,
    shipment_value_per_kg_cents,
    yield_verdict,
)
from sortmark.validation import ValidationError


def test_expected_recovery_and_intake_value_exact() -> None:
    assert expected_recovered_grams(800000, "server") == 672000
    assert expected_recovered_grams(333, "phone") == 216
    assert expected_recovered_grams(350, "phone") == 228
    assert expected_recovered_grams(0, "mixed") == 0
    assert intake_value_cents(800000, "server") == 120960
    assert intake_value_cents(100000, "phone") == 27300
    assert intake_value_cents(0, "printer") == 0
    with pytest.raises(ValidationError):
        expected_recovered_grams(100, "toaster")
    with pytest.raises(ValidationError):
        intake_value_cents(-1, "server")


def test_intake_verdict_bands() -> None:
    assert intake_verdict(0, 0) == "accept"
    assert intake_verdict(1000, 1500) == "accept"
    assert intake_verdict(1001, 0) == "quarantine"
    assert intake_verdict(0, 1501) == "quarantine"
    assert intake_verdict(2500, 0) == "quarantine"
    assert intake_verdict(2501, 0) == "reject"
    with pytest.raises(ValidationError):
        intake_verdict(10001, 0)


def test_yield_verdict_and_loss_exact() -> None:
    assert recovery_yield_bp(672000, 800000) == 8400
    assert recovery_yield_bp(1, 3) == 3333
    assert recovery_yield_bp(5, 0) == 0
    assert yield_verdict(8900, "server") == "excellent"
    assert yield_verdict(8899, "server") == "on_target"
    assert yield_verdict(7900, "server") == "on_target"
    assert yield_verdict(7899, "server") == "short"
    assert dismantle_loss_grams(800000, 672000, 90000, 20000) == 18000
    assert dismantle_loss_grams(100, 60, 40) == 0
    with pytest.raises(ValidationError):
        dismantle_loss_grams(100, 60, 41)
    assert grams_per_unit(800000, 40) == 20000
    assert grams_per_unit(100, 3) == 33
    with pytest.raises(ValidationError):
        grams_per_unit(100, 0)


def test_board_grade_pricing_exact() -> None:
    assert board_price_cents_per_kg("server") == 1450
    assert board_price_cents_per_kg("peripheral") == 140
    assert board_value_cents(10000, "server", 500) == 13775
    assert board_value_cents(12000, "server", 300) == 16878
    assert board_value_cents(10000, "mixed", 10000) == 0
    assert board_value_at_price_cents(10000, 1000, 0) == 10000
    assert board_value_at_price_cents(333, 1450, 0) == 483
    with pytest.raises(ValidationError):
        board_value_cents(100, "gold", 0)
    with pytest.raises(ValidationError):
        board_value_at_price_cents(100, 100, 10001)


def test_cable_content_pricing_exact() -> None:
    assert copper_grams(30000, 5500) == 16500
    assert copper_grams(333, 5000) == 167
    assert cable_value_cents(30000, "copper", 5500, 3500) == 10230
    assert cable_value_cents(30000, "mixed", 5500, 3500) == 10230
    assert cable_value_cents(10000, "aluminium", 0, 2000) == 1160
    assert cable_value_cents(10000, "fibre", 0, 9000) == 0
    assert cable_price_cents_per_kg("copper", 5500, 3500) == 341
    assert cable_price_cents_per_kg("aluminium", 0, 2000) == 116
    with pytest.raises(ValidationError):
        cable_value_cents(10000, "copper", 7000, 3001)
    with pytest.raises(ValidationError):
        cable_value_cents(10000, "steel", 0, 0)


def test_battery_hazard_bands_exact() -> None:
    assert damaged_share_bp(4, 100) == 400
    assert damaged_share_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        damaged_share_bp(5, 4)
    assert battery_risk_score("alkaline", 0, 100, 0) == 5
    assert battery_hazard_class("alkaline", 0, 100, 0) == "low"
    assert battery_risk_score("nickel_metal_hydride", 0, 100, 2500) == 30
    assert battery_hazard_class("nickel_metal_hydride", 0, 100, 2500) == "moderate"
    assert battery_risk_score("lithium_ion", 10, 100, 5000) == 64
    assert battery_hazard_class("lithium_ion", 10, 100, 5000) == "high"
    assert battery_risk_score("lithium_ion", 0, 100, 5000) == 60
    assert battery_risk_score("lithium_polymer", 50, 100, 10000) == 95
    assert battery_hazard_class("lithium_polymer", 50, 100, 10000) == "critical"
    assert battery_hazard_class("lead_acid", 0, 10, 0) == "moderate"
    with pytest.raises(ValidationError):
        battery_hazard_class("zinc_air", 0, 10, 0)


def test_disposal_fees_exact() -> None:
    assert battery_disposal_fee_cents(45000, "high") == 14400
    assert battery_disposal_fee_cents(2500, "critical") == 1875
    assert battery_disposal_fee_cents(1000, "low") == 60
    assert hazardous_rate_cents_per_kg("crt") == 210
    assert hazardous_disposal_cents(90000, "crt") == 18900
    assert hazardous_disposal_cents(1000, "mercury_lamp") == 480
    assert hazardous_disposal_cents(333, "toner") == 40
    with pytest.raises(ValidationError):
        battery_disposal_fee_cents(100, "extreme")
    with pytest.raises(ValidationError):
        hazardous_disposal_cents(100, "asbestos")


def test_destruction_fee_discount_tiers_exact() -> None:
    assert destruction_discount_bp(99) == 0
    assert destruction_discount_bp(100) == 500
    assert destruction_discount_bp(499) == 500
    assert destruction_discount_bp(500) == 1000
    assert destruction_discount_bp(999) == 1000
    assert destruction_discount_bp(1000) == 1500
    assert destruction_fee_cents(40, "shred") == 18000
    assert destruction_fee_cents(100, "shred") == 42750
    assert destruction_fee_cents(1000, "wipe") == 552500
    assert destruction_fee_cents(0, "crush") == 0
    assert destruction_fee_at_rate_cents(100, 500) == 47500
    assert destruction_fee_at_rate_cents(10, 500) == 5000
    with pytest.raises(ValidationError):
        destruction_fee_cents(10, "burn")


def test_shipment_value_and_blends_exact() -> None:
    assert shipment_handling_cents(17000, 250) == 425
    assert shipment_net_cents(17000, 2000, 250) == 14575
    assert shipment_net_cents(1000, 2000, 0) == -1000
    assert shipment_value_per_kg_cents(17000, 12000) == 1417
    with pytest.raises(ValidationError):
        shipment_value_per_kg_cents(100, 0)
    assert blend_recovery_bp(((1000, "server"), (1000, "printer"))) == 6800
    assert blend_recovery_bp(((3000, "server"), (1000, "printer"))) == 7600
    with pytest.raises(ValidationError):
        blend_recovery_bp(())
    assert data_bearing_share_bp(40, 40) == 10000
    assert data_bearing_share_bp(1, 3) == 3333
    with pytest.raises(ValidationError):
        data_bearing_share_bp(4, 3)
