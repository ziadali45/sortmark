from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_energy import register_energy
from sortmark.energy import (
    band_charge_cents,
    consumption_delta_kwh,
    demand_charge_cents,
    load_factor_bp,
    period_days,
    standing_charge_cents,
)
from sortmark.errors import ValidationError
from sortmark.schema_energy import ENERGY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    if "energy-meter" not in reg.names():
        register_energy(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "energy.db")
    opened.migrate((*all_migrations(), *ENERGY_MIGRATIONS))
    yield opened
    opened.close()


def test_consumption_delta_and_rollover_exact() -> None:
    assert consumption_delta_kwh(1000, 2500) == 1500
    assert consumption_delta_kwh(2500, 2500) == 0
    # Five-dial register wraps at 100000: 100 to the wrap + 1400.
    assert consumption_delta_kwh(99900, 1400, rollover_modulus_kwh=100000) == 1500
    assert consumption_delta_kwh(99999, 0, rollover_modulus_kwh=100000) == 1
    # Current-transformer multiplier scales the delta.
    assert consumption_delta_kwh(100, 160, multiplier=40) == 2400
    assert consumption_delta_kwh(99900, 1400, rollover_modulus_kwh=100000,
                                 multiplier=2) == 3000
    with pytest.raises(ValidationError):
        consumption_delta_kwh(2500, 1000)
    with pytest.raises(ValidationError):
        consumption_delta_kwh(100000, 10, rollover_modulus_kwh=100000)
    with pytest.raises(ValidationError):
        consumption_delta_kwh(10, 100000, rollover_modulus_kwh=100000)
    with pytest.raises(ValidationError):
        consumption_delta_kwh(-1, 10)
    with pytest.raises(ValidationError):
        consumption_delta_kwh(10, 20, multiplier=0)


def test_period_days_and_standing_charge_exact() -> None:
    assert period_days("2027-01-01", "2027-01-31") == 31
    assert period_days("2027-01-15", "2027-01-15") == 1
    assert period_days("2028-02-01", "2028-02-29") == 29
    with pytest.raises(ValidationError):
        period_days("2027-01-31", "2027-01-01")
    assert standing_charge_cents(31, 450) == 13950
    assert standing_charge_cents(0, 450) == 0
    with pytest.raises(ValidationError):
        standing_charge_cents(-1, 450)


def test_band_charge_exact_cents() -> None:
    charge = band_charge_cents(1500, band1_limit_kwh=1000,
                               band1_millicents_per_kwh=24375,
                               band2_millicents_per_kwh=18750)
    assert charge.band1_kwh == 1000
    assert charge.band2_kwh == 500
    # 1000*24.375 + 500*18.750 = 24375 + 9375 = 33750 cents.
    assert charge.energy_cents == 33750
    below = band_charge_cents(400, band1_limit_kwh=1000,
                              band1_millicents_per_kwh=24375,
                              band2_millicents_per_kwh=18750)
    assert (below.band1_kwh, below.band2_kwh) == (400, 0)
    assert below.energy_cents == 9750
    # Zero limit prices everything at band 2.
    flat = band_charge_cents(100, band1_limit_kwh=0,
                             band1_millicents_per_kwh=24375,
                             band2_millicents_per_kwh=18750)
    assert (flat.band1_kwh, flat.band2_kwh, flat.energy_cents) == (0, 100, 1875)
    # Half-up once: 1 kWh at 24.375c is 24c; 2 kWh is 48.75 -> 49.
    one = band_charge_cents(1, band1_limit_kwh=1000,
                            band1_millicents_per_kwh=24375,
                            band2_millicents_per_kwh=18750)
    two = band_charge_cents(2, band1_limit_kwh=1000,
                            band1_millicents_per_kwh=24375,
                            band2_millicents_per_kwh=18750)
    assert one.energy_cents == 24
    assert two.energy_cents == 49
    with pytest.raises(ValidationError):
        band_charge_cents(-1, band1_limit_kwh=1000,
                          band1_millicents_per_kwh=24375,
                          band2_millicents_per_kwh=18750)


def test_demand_charge_and_load_factor_exact() -> None:
    # 400 contracted at 1200 = 480000; 60 excess at 1.5x = 108000.
    assert demand_charge_cents(460, contracted_kw=400,
                               demand_cents_per_kw=1200) == (588000, 60)
    assert demand_charge_cents(400, contracted_kw=400,
                               demand_cents_per_kw=1200) == (480000, 0)
    assert demand_charge_cents(250, contracted_kw=400,
                               demand_cents_per_kw=1200) == (300000, 0)
    assert demand_charge_cents(0, contracted_kw=400,
                               demand_cents_per_kw=1200) == (0, 0)
    # Excess at par: 60 * 1200 = 72000 on top of 480000.
    assert demand_charge_cents(460, contracted_kw=400, demand_cents_per_kw=1200,
                               excess_demand_bp=10000) == (552000, 60)
    with pytest.raises(ValidationError):
        demand_charge_cents(-1, contracted_kw=400, demand_cents_per_kw=1200)
    # 1500 kWh over 744 h at 460 kW peak: 1500/342240 = 43 bp.
    assert load_factor_bp(1500, peak_kw=460, hours=744) == 43
    assert load_factor_bp(4600, peak_kw=460, hours=10) == 10000
    assert load_factor_bp(1500, peak_kw=0, hours=744) == 0
    assert load_factor_bp(1500, peak_kw=460, hours=0) == 0
