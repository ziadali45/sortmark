from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_energy import register_energy
from sortmark.energy import (
    activate_tariff,
    allocate_largest_remainder,
    band_charge_cents,
    bill_variance,
    carbon_figures,
    certificate_coverage_bp,
    certificate_remaining_kwh,
    consumption_delta_kwh,
    cost_per_tonne_cents,
    demand_charge_cents,
    expected_bill_cents,
    load_factor_bp,
    metered_kwh,
    period_days,
    reconcile_bill,
    record_reading,
    share_bp_of_weights,
    standing_charge_cents,
    verify_reading,
)
from sortmark.energy_reports import (
    AllocationShare,
    allocate_bill,
    approve_bill,
    evaluate_energy_target,
    pay_bill,
    post_carbon_entry,
    record_demand_event,
    replace_meter,
    retire_certificate,
    sweep_expired_certificates,
    void_bill_allocations,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_energy_specs import seed_bill, seed_facility, seed_meter, seed_tariff


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    if "energy-meter" not in reg.names():
        register_energy(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "energy.db")
    opened.migrate(all_migrations())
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
    assert consumption_delta_kwh(99900, 1400, rollover_modulus_kwh=100000, multiplier=2) == 3000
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
    charge = band_charge_cents(
        1500, band1_limit_kwh=1000, band1_millicents_per_kwh=24375, band2_millicents_per_kwh=18750
    )
    assert charge.band1_kwh == 1000
    assert charge.band2_kwh == 500
    # 1000*24.375 + 500*18.750 = 24375 + 9375 = 33750 cents.
    assert charge.energy_cents == 33750
    below = band_charge_cents(
        400, band1_limit_kwh=1000, band1_millicents_per_kwh=24375, band2_millicents_per_kwh=18750
    )
    assert (below.band1_kwh, below.band2_kwh) == (400, 0)
    assert below.energy_cents == 9750
    # Zero limit prices everything at band 2.
    flat = band_charge_cents(
        100, band1_limit_kwh=0, band1_millicents_per_kwh=24375, band2_millicents_per_kwh=18750
    )
    assert (flat.band1_kwh, flat.band2_kwh, flat.energy_cents) == (0, 100, 1875)
    # Half-up once: 1 kWh at 24.375c is 24c; 2 kWh is 48.75 -> 49.
    one = band_charge_cents(
        1, band1_limit_kwh=1000, band1_millicents_per_kwh=24375, band2_millicents_per_kwh=18750
    )
    two = band_charge_cents(
        2, band1_limit_kwh=1000, band1_millicents_per_kwh=24375, band2_millicents_per_kwh=18750
    )
    assert one.energy_cents == 24
    assert two.energy_cents == 49
    with pytest.raises(ValidationError):
        band_charge_cents(
            -1, band1_limit_kwh=1000, band1_millicents_per_kwh=24375, band2_millicents_per_kwh=18750
        )


def test_demand_charge_and_load_factor_exact() -> None:
    # 400 contracted at 1200 = 480000; 60 excess at 1.5x = 108000.
    assert demand_charge_cents(460, contracted_kw=400, demand_cents_per_kw=1200) == (588000, 60)
    assert demand_charge_cents(400, contracted_kw=400, demand_cents_per_kw=1200) == (480000, 0)
    assert demand_charge_cents(250, contracted_kw=400, demand_cents_per_kw=1200) == (300000, 0)
    assert demand_charge_cents(0, contracted_kw=400, demand_cents_per_kw=1200) == (0, 0)
    # Excess at par: 60 * 1200 = 72000 on top of 480000.
    assert demand_charge_cents(
        460, contracted_kw=400, demand_cents_per_kw=1200, excess_demand_bp=10000
    ) == (552000, 60)
    with pytest.raises(ValidationError):
        demand_charge_cents(-1, contracted_kw=400, demand_cents_per_kw=1200)
    # 1500 kWh over 744 h at 460 kW peak: 1500/342240 = 43 bp.
    assert load_factor_bp(1500, peak_kw=460, hours=744) == 43
    assert load_factor_bp(4600, peak_kw=460, hours=10) == 10000
    assert load_factor_bp(1500, peak_kw=0, hours=744) == 0
    assert load_factor_bp(1500, peak_kw=460, hours=0) == 0


def test_expected_bill_and_variance_exact() -> None:
    expected = expected_bill_cents(
        kwh=1500,
        days=31,
        peak_kw=460,
        contracted_kw=400,
        band1_limit_kwh=1000,
        band1_millicents_per_kwh=24375,
        band2_millicents_per_kwh=18750,
        standing_charge_cents_per_day=450,
        demand_cents_per_kw=1200,
        excess_demand_bp=15000,
        tax_bp=500,
    )
    assert expected.energy_cents == 33750
    assert expected.standing_cents == 13950
    assert expected.demand_cents == 588000
    assert expected.excess_kw == 60
    # Pre-tax 635700; 5% tax is 31785; total 667485.
    assert expected.tax_cents == 31785
    assert expected.total_cents == 667485
    # Billed 670000 is 2515 over: 2515/667485 = 37.68 bp -> 38.
    assert bill_variance(670000, 667485) == (2515, 38)
    assert bill_variance(667485, 667485) == (0, 0)
    assert bill_variance(600000, 667485) == (-67485, -1011)
    assert bill_variance(0, 0) == (0, 0)
    assert bill_variance(5000, 0) == (5000, 10000)
    with pytest.raises(ValidationError):
        expected_bill_cents(
            kwh=1500,
            days=31,
            peak_kw=460,
            contracted_kw=400,
            band1_limit_kwh=1000,
            band1_millicents_per_kwh=24375,
            band2_millicents_per_kwh=18750,
            standing_charge_cents_per_day=450,
            demand_cents_per_kw=1200,
            excess_demand_bp=15000,
            tax_bp=10001,
        )


def test_allocate_largest_remainder_sums_exactly() -> None:
    # 670000 by 3:2:1; the leftover cent goes to the largest
    # remainder (the weight-1 share), not the largest share.
    parts = allocate_largest_remainder(670000, (3, 2, 1))
    assert parts == (335000, 223333, 111667)
    assert sum(parts) == 670000
    assert allocate_largest_remainder(1500, (3, 2, 1)) == (750, 500, 250)
    assert allocate_largest_remainder(100, (1, 1, 1)) == (34, 33, 33)
    assert allocate_largest_remainder(101, (1, 1, 1)) == (34, 34, 33)
    assert allocate_largest_remainder(1000, (0, 3, 1)) == (0, 750, 250)
    assert allocate_largest_remainder(0, (3, 2, 1)) == (0, 0, 0)
    assert allocate_largest_remainder(7, (1,)) == (7,)
    shares = share_bp_of_weights((3, 2, 1))
    assert shares == (5000, 3333, 1667)
    assert sum(shares) == 10000
    assert share_bp_of_weights((1, 1, 1)) == (3334, 3333, 3333)
    with pytest.raises(ValidationError):
        allocate_largest_remainder(100, ())
    with pytest.raises(ValidationError):
        allocate_largest_remainder(100, (0, 0))
    with pytest.raises(ValidationError):
        allocate_largest_remainder(100, (1, -1))
    with pytest.raises(ValidationError):
        allocate_largest_remainder(-100, (1, 1))


def test_certificate_and_carbon_figures_exact() -> None:
    assert certificate_remaining_kwh(2000, 1500) == 500
    assert certificate_remaining_kwh(2000, 2000) == 0
    with pytest.raises(ValidationError):
        certificate_remaining_kwh(2000, 2001)
    assert certificate_coverage_bp(1500, 1500) == 10000
    assert certificate_coverage_bp(750, 1500) == 5000
    assert certificate_coverage_bp(1000, 1500) == 6666
    assert certificate_coverage_bp(1500, 0) == 0
    figures = carbon_figures(energy_kwh=1500, processed_kg=250000, emission_factor_g_per_kwh=207)
    assert figures.co2_grams == 310500
    assert figures.co2_kg == 311
    assert figures.intensity_g_per_tonne == 1242
    assert figures.milli_kwh_per_tonne == 6000
    idle = carbon_figures(energy_kwh=1500, processed_kg=0, emission_factor_g_per_kwh=207)
    assert idle.co2_grams == 310500
    assert idle.intensity_g_per_tonne == 0
    assert idle.milli_kwh_per_tonne == 0
    assert cost_per_tonne_cents(670000, 250000) == 2680
    assert cost_per_tonne_cents(670000, 0) == 0
    with pytest.raises(ValidationError):
        carbon_figures(energy_kwh=-1, processed_kg=250000, emission_factor_g_per_kwh=207)


def seed_january(
    store: Store, registry: SpecRegistry, billed_cents: int = 670000
) -> dict[str, int]:
    """Facility, meter, active tariff, verified January readings, bill."""
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    tariff = seed_tariff(store, registry, facility_id)
    activate_tariff(store, registry, row_int(tariff, "id"))
    baseline = record_reading(
        store,
        registry,
        code="RD0",
        meter_id=row_int(meter, "id"),
        read_on="2027-01-01",
        register_kwh=99900,
    )
    january = record_reading(
        store,
        registry,
        code="RD1",
        meter_id=row_int(meter, "id"),
        read_on="2027-01-31",
        register_kwh=1400,
    )
    verify_reading(store, registry, row_int(baseline, "id"))
    verify_reading(store, registry, row_int(january, "id"))
    bill = seed_bill(
        store, registry, row_int(meter, "id"), row_int(tariff, "id"), billed_cents=billed_cents
    )
    return {
        "facility_id": facility_id,
        "meter_id": row_int(meter, "id"),
        "tariff_id": row_int(tariff, "id"),
        "bill_id": row_int(bill, "id"),
        "reading_id": row_int(january, "id"),
    }


def test_record_reading_rollover_and_guards(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry)
    reading = get_record(store, registry, "meter-reading", ids["reading_id"])
    assert reading["previous_register_kwh"] == 99900
    assert reading["consumption_kwh"] == 1500
    assert reading["status"] == "verified"
    assert (
        metered_kwh(
            store, registry, ids["meter_id"], period_start="2027-01-01", period_end="2027-01-31"
        )
        == 1500
    )
    assert (
        metered_kwh(
            store, registry, ids["meter_id"], period_start="2027-02-01", period_end="2027-02-28"
        )
        == 0
    )
    with pytest.raises(ConflictError):
        record_reading(
            store,
            registry,
            code="RD2",
            meter_id=ids["meter_id"],
            read_on="2027-01-31",
            register_kwh=1500,
        )
    with pytest.raises(ConflictError):
        record_reading(
            store,
            registry,
            code="RD3",
            meter_id=ids["meter_id"],
            read_on="2026-11-30",
            register_kwh=99000,
        )
    with pytest.raises(ValidationError):
        record_reading(
            store,
            registry,
            code="RD4",
            meter_id=ids["meter_id"],
            read_on="2027-02-28",
            register_kwh=100000,
        )
    with pytest.raises(ConflictError):
        verify_reading(store, registry, ids["reading_id"])
    transition_record(store, registry, "energy-meter", ids["meter_id"], "faulty")
    with pytest.raises(ConflictError):
        record_reading(
            store,
            registry,
            code="RD5",
            meter_id=ids["meter_id"],
            read_on="2027-02-28",
            register_kwh=2900,
        )


def test_activate_tariff_retires_previous(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    first = seed_tariff(store, registry, facility_id, code="TAR1")
    second = seed_tariff(store, registry, facility_id, code="TAR2")
    activate_tariff(store, registry, row_int(first, "id"))
    activated = activate_tariff(store, registry, row_int(second, "id"))
    assert activated["status"] == "active"
    retired = get_record(store, registry, "utility-tariff", row_int(first, "id"))
    assert retired["status"] == "retired"
    with pytest.raises(ConflictError):
        activate_tariff(store, registry, row_int(second, "id"))


def test_reconcile_bill_within_tolerance(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry)
    bill = reconcile_bill(store, registry, ids["bill_id"])
    assert bill["status"] == "reconciled"
    assert bill["metered_kwh"] == 1500
    assert bill["expected_cents"] == 667485
    assert bill["variance_cents"] == 2515
    assert bill["variance_bp"] == 38
    with pytest.raises(ConflictError):
        reconcile_bill(store, registry, ids["bill_id"])


def test_reconcile_bill_disputes_variance(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry, billed_cents=800000)
    bill = reconcile_bill(store, registry, ids["bill_id"])
    assert bill["status"] == "disputed"
    assert bill["expected_cents"] == 667485
    assert bill["variance_cents"] == 132515
    # Re-reconciling a disputed bill at a wider tolerance settles it.
    settled = reconcile_bill(store, registry, ids["bill_id"], tolerance_bp=2500)
    assert settled["status"] == "reconciled"
    assert settled["variance_bp"] == 1985


def test_allocate_approve_pay_bill_exact(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry)
    with pytest.raises(ConflictError):
        approve_bill(store, registry, ids["bill_id"])
    reconcile_bill(store, registry, ids["bill_id"])
    shares = (
        AllocationShare(code="AL1", cost_centre="sorting", weight=3),
        AllocationShare(code="AL2", cost_centre="baling", weight=2),
        AllocationShare(code="AL3", cost_centre="yard", weight=1),
    )
    allocations = allocate_bill(store, registry, ids["bill_id"], shares)
    assert [row["allocated_cents"] for row in allocations] == [335000, 223333, 111667]
    assert [row["allocated_kwh"] for row in allocations] == [750, 500, 250]
    assert [row["share_bp"] for row in allocations] == [5000, 3333, 1667]
    assert all(row["status"] == "posted" for row in allocations)
    with pytest.raises(ConflictError):
        allocate_bill(store, registry, ids["bill_id"], shares)
    with pytest.raises(ConflictError):
        pay_bill(store, registry, ids["bill_id"])
    approved = approve_bill(store, registry, ids["bill_id"])
    assert approved["status"] == "approved"
    paid = pay_bill(store, registry, ids["bill_id"])
    assert paid["status"] == "paid"


def test_allocate_bill_rolls_back(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry)
    reconcile_bill(store, registry, ids["bill_id"])
    shares = (
        AllocationShare(code="AL1", cost_centre="sorting", weight=3),
        AllocationShare(code="AL1", cost_centre="baling", weight=2),
    )
    with pytest.raises(ConflictError):
        allocate_bill(store, registry, ids["bill_id"], shares)
    # The first allocation rolled back with the second.
    assert list_records(store, registry, "energy-allocation") == []
    with pytest.raises(ValidationError):
        allocate_bill(store, registry, ids["bill_id"], ())
    duplicate_centres = (
        AllocationShare(code="AL1", cost_centre="sorting", weight=3),
        AllocationShare(code="AL2", cost_centre="sorting", weight=2),
    )
    with pytest.raises(ValidationError):
        allocate_bill(store, registry, ids["bill_id"], duplicate_centres)
    assert list_records(store, registry, "energy-allocation") == []


def test_demand_event_and_certificate_retirement(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry)
    event = record_demand_event(
        store,
        registry,
        code="DE1",
        meter_id=ids["meter_id"],
        occurred_on="2027-01-15",
        peak_kw=460,
        duration_minutes=30,
        demand_cents_per_kw=1200,
    )
    assert event["contracted_kw"] == 400
    assert event["excess_kw"] == 60
    assert event["charge_cents"] == 108000
    calm = record_demand_event(
        store,
        registry,
        code="DE2",
        meter_id=ids["meter_id"],
        occurred_on="2027-01-16",
        peak_kw=380,
        demand_cents_per_kw=1200,
    )
    assert calm["excess_kw"] == 0
    assert calm["charge_cents"] == 0
    cert = create_record(
        store,
        registry,
        "renewable-certificate",
        {
            "code": "CERT1",
            "facility_id": ids["facility_id"],
            "quantity_kwh": 2000,
            "issued_on": "2027-01-05",
            "expires_on": "2027-12-31",
        },
    )
    partial = retire_certificate(
        store, registry, row_int(cert, "id"), kwh=1500, retired_on="2027-02-01"
    )
    assert partial["status"] == "held"
    assert partial["retired_kwh"] == 1500
    with pytest.raises(ConflictError):
        retire_certificate(store, registry, row_int(cert, "id"), kwh=501, retired_on="2027-02-02")
    full = retire_certificate(
        store, registry, row_int(cert, "id"), kwh=500, retired_on="2027-02-03"
    )
    assert full["status"] == "retired"
    assert full["retired_kwh"] == 2000
    with pytest.raises(ConflictError):
        retire_certificate(store, registry, row_int(cert, "id"), kwh=1, retired_on="2027-02-04")


def test_carbon_sweep_and_replace_meter(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry)
    entry = post_carbon_entry(
        store,
        registry,
        code="CO1",
        facility_id=ids["facility_id"],
        period_start="2027-01-01",
        period_end="2027-01-31",
        energy_kwh=1500,
        processed_kg=250000,
        emission_factor_g_per_kwh=207,
    )
    assert entry["status"] == "posted"
    assert entry["co2_grams"] == 310500
    assert entry["intensity_g_per_tonne"] == 1242
    stale = create_record(
        store,
        registry,
        "renewable-certificate",
        {
            "code": "CERT9",
            "facility_id": ids["facility_id"],
            "quantity_kwh": 500,
            "issued_on": "2026-01-05",
            "expires_on": "2026-12-31",
        },
    )
    with pytest.raises(ConflictError):
        retire_certificate(store, registry, row_int(stale, "id"), kwh=100, retired_on="2027-01-10")
    swept = sweep_expired_certificates(store, registry, on_date="2027-01-10")
    assert swept == {"on_date": "2027-01-10", "expired": 1, "codes": ["CERT9"]}
    again = sweep_expired_certificates(store, registry, on_date="2027-01-11")
    assert again["expired"] == 0
    with pytest.raises(ConflictError):
        replace_meter(
            store,
            registry,
            ids["meter_id"],
            code="MTR1",
            name="Duplicate",
            installed_on="2027-02-01",
        )
    # Rollback: the original meter is still active after the clash.
    original = get_record(store, registry, "energy-meter", ids["meter_id"])
    assert original["status"] == "active"
    replacement = replace_meter(
        store,
        registry,
        ids["meter_id"],
        code="MTR2",
        name="Main incomer 2",
        installed_on="2027-02-01",
        serial_ref="SN-200",
    )
    assert replacement["status"] == "active"
    assert replacement["contracted_kw"] == 400
    assert replacement["rollover_modulus_kwh"] == 100000
    retired = get_record(store, registry, "energy-meter", ids["meter_id"])
    assert retired["status"] == "retired"


def test_evaluate_target_and_void_allocations(store: Store, registry: SpecRegistry) -> None:
    ids = seed_january(store, registry)
    target = create_record(
        store,
        registry,
        "energy-target",
        {
            "code": "TGT1",
            "facility_id": ids["facility_id"],
            "utility": "electricity",
            "period_start": "2027-01-01",
            "period_end": "2027-01-31",
            "target_kwh": 1600,
        },
    )
    evaluated = evaluate_energy_target(store, registry, row_int(target, "id"))
    assert evaluated["status"] == "met"
    assert evaluated["actual_kwh"] == 1500
    assert evaluated["variance_kwh"] == -100
    assert evaluated["variance_bp"] == -625
    stretch = create_record(
        store,
        registry,
        "energy-target",
        {
            "code": "TGT2",
            "facility_id": ids["facility_id"],
            "utility": "electricity",
            "period_start": "2027-01-01",
            "period_end": "2027-01-31",
            "target_kwh": 1200,
        },
    )
    missed = evaluate_energy_target(store, registry, row_int(stretch, "id"))
    assert missed["status"] == "missed"
    assert missed["variance_kwh"] == 300
    assert missed["variance_bp"] == 2500
    reconcile_bill(store, registry, ids["bill_id"])
    allocate_bill(
        store,
        registry,
        ids["bill_id"],
        (AllocationShare(code="AL1", cost_centre="sorting", weight=1),),
    )
    voided = void_bill_allocations(store, registry, ids["bill_id"])
    assert voided == {"bill_id": ids["bill_id"], "voided": 1, "codes": ["AL1"]}
    again = allocate_bill(
        store,
        registry,
        ids["bill_id"],
        (AllocationShare(code="AL2", cost_centre="baling", weight=1),),
    )
    assert again[0]["allocated_cents"] == 670000
    approve_bill(store, registry, ids["bill_id"])
    pay_bill(store, registry, ids["bill_id"])
    with pytest.raises(ConflictError):
        void_bill_allocations(store, registry, ids["bill_id"])
