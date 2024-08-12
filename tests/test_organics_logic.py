"""Organics exact rules and transactional operations."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.errors import ConflictError, ValidationError
from sortmark.organics import (
    accept_feedstock,
    activate_windrow,
    advance_dispatch,
    biogas_energy_kwh,
    biogas_verdict,
    blend_cn_x100,
    blend_moisture_bp,
    book_dispatch,
    cancel_dispatch,
    cn_ratio_x100,
    cn_verdict,
    days_to_full,
    digestate_fill_bp,
    digestate_headroom_litres,
    digestate_solids_kg,
    digestate_standing,
    dispatch_net_cents,
    dispatch_total_cents,
    dry_matter_kg,
    empty_digestate,
    expected_phase,
    feedstock_verdict,
    fill_digestate,
    flare_required,
    form_windrow,
    mass_loss_bp,
    mass_loss_kg,
    mature_windrow,
    maturity_grade,
    maturity_points,
    methane_m3,
    moisture_verdict,
    nutrient_kg,
    record_biogas_reading,
    record_quality_test,
    record_screening,
    record_turning,
    screening_balance_kg,
    screening_shares_bp,
    start_curing,
    temperature_compliant,
    temperature_verdict,
    turning_standing,
    water_kg,
    water_to_add_litres,
    windrow_age_days,
    woodchip_needed_kg,
)
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "organics-logic.db")
    opened.migrate(all_migrations())
    yield opened
    opened.close()


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_party(store: Store, registry: SpecRegistry) -> int:
    party = create_record(
        store, registry, "party", {"code": "FARM1", "name": "Hill Farm", "kind": "buyer"}
    )
    return row_int(party, "id")


def seed_batch(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    code: str,
    *,
    wet_kg: int = 12000,
    moisture_bp: int = 7200,
    carbon_bp: int = 4200,
    nitrogen_bp: int = 210,
    contamination_bp: int = 120,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "feedstock-batch",
        {
            "code": code,
            "facility_id": facility_id,
            "label": f"Batch {code}",
            "kind": "food_waste",
            "received_on": "2026-03-02",
            "wet_kg": wet_kg,
            "moisture_bp": moisture_bp,
            "carbon_bp": carbon_bp,
            "nitrogen_bp": nitrogen_bp,
            "contamination_bp": contamination_bp,
        },
    )


def test_dry_matter_and_water_exact() -> None:
    assert dry_matter_kg(12000, 7200) == 3360
    assert water_kg(12000, 7200) == 8640
    assert dry_matter_kg(10001, 3333) == 6668
    assert dry_matter_kg(0, 9000) == 0
    assert dry_matter_kg(5000, 0) == 5000
    with pytest.raises(ValidationError):
        dry_matter_kg(5000, 10001)


def test_moisture_verdict_bands() -> None:
    assert moisture_verdict(3499) == "dry"
    assert moisture_verdict(3500) == "lean"
    assert moisture_verdict(4499) == "lean"
    assert moisture_verdict(4500) == "ideal"
    assert moisture_verdict(6000) == "ideal"
    assert moisture_verdict(6001) == "wet"
    assert moisture_verdict(7000) == "wet"
    assert moisture_verdict(7001) == "saturated"


def test_cn_ratio_and_verdict_bands() -> None:
    assert cn_ratio_x100(4200, 210) == 2000
    assert cn_ratio_x100(4500, 150) == 3000
    assert cn_ratio_x100(4800, 80) == 6000
    assert cn_verdict(1999) == "nitrogen_rich"
    assert cn_verdict(2000) == "lean"
    assert cn_verdict(2500) == "ideal"
    assert cn_verdict(3500) == "ideal"
    assert cn_verdict(3501) == "carbon_heavy"
    assert cn_verdict(4500) == "carbon_heavy"
    assert cn_verdict(4501) == "stalled"
    with pytest.raises(ValidationError):
        cn_ratio_x100(4200, 0)


def test_blend_moisture_and_cn_exact() -> None:
    assert blend_moisture_bp(((12000, 7200), (8000, 3200))) == 5600
    assert blend_moisture_bp(((10000, 8000), (5000, 3000))) == 6333
    assert blend_cn_x100(((12000, 4200, 210), (8000, 4800, 80))) == 2810
    assert blend_cn_x100(((10000, 4500, 150),)) == 3000
    with pytest.raises(ValidationError):
        blend_moisture_bp(())
    with pytest.raises(ValidationError):
        blend_cn_x100(((10000, 4500, 0),))


def test_feedstock_verdict_and_woodchip() -> None:
    assert feedstock_verdict(120, 7200) == "accept"
    assert feedstock_verdict(200, 7200) == "accept"
    assert feedstock_verdict(201, 7200) == "quarantine"
    assert feedstock_verdict(500, 5500) == "quarantine"
    assert feedstock_verdict(501, 5500) == "reject"
    assert feedstock_verdict(100, 8500) == "quarantine"
    assert feedstock_verdict(100, 8501) == "reject"
    assert feedstock_verdict(100, 1999) == "quarantine"
    assert woodchip_needed_kg(10000, 8000) == 10000
    assert woodchip_needed_kg(12000, 7200) == 8160
    assert woodchip_needed_kg(12000, 5500) == 0
    assert woodchip_needed_kg(12000, 4000) == 0


def test_temperature_bands_and_compliance() -> None:
    assert temperature_verdict(349) == "cold"
    assert temperature_verdict(350) == "warming"
    assert temperature_verdict(449) == "warming"
    assert temperature_verdict(450) == "active"
    assert temperature_verdict(549) == "active"
    assert temperature_verdict(550) == "sanitising"
    assert temperature_verdict(700) == "sanitising"
    assert temperature_verdict(701) == "hot"
    assert temperature_verdict(750) == "hot"
    assert temperature_verdict(751) == "overheating"
    assert temperature_compliant(620) is True
    assert temperature_compliant(549) is False
    assert temperature_compliant(720) is False


def test_turning_age_phase_and_mass_loss() -> None:
    assert turning_standing("2026-03-03", "2026-03-05") == "ok"
    assert turning_standing("2026-03-03", "2026-03-06") == "due"
    assert turning_standing("2026-03-03", "2026-03-07") == "overdue"
    assert windrow_age_days("2026-03-03", "2026-03-31") == 28
    assert windrow_age_days("2026-03-03", "2026-04-28") == 56
    assert expected_phase(2) == "forming"
    assert expected_phase(3) == "active"
    assert expected_phase(27) == "active"
    assert expected_phase(28) == "curing"
    assert expected_phase(55) == "curing"
    assert expected_phase(56) == "mature"
    assert mass_loss_kg(40000, 26000) == 14000
    assert mass_loss_bp(40000, 26000) == 3500
    assert mass_loss_bp(40000, 42000) == -500
    assert water_to_add_litres(10000, 4000) == 3333
    assert water_to_add_litres(10000, 5500) == 0
    assert water_to_add_litres(26000, 3500) == 11556


def test_screening_shares_exact() -> None:
    assert screening_balance_kg(20000, 13000, 5000, 1200) == 800
    assert screening_shares_bp(20000, 13000, 5000, 1200) == {
        "fine_bp": 6500,
        "oversize_bp": 2500,
        "reject_bp": 600,
        "loss_bp": 400,
        "loss_kg": 800,
    }
    assert screening_shares_bp(10000, 10000, 0, 0)["fine_bp"] == 10000
    with pytest.raises(ValidationError):
        screening_shares_bp(10000, 8000, 3000, 0)


def test_maturity_points_and_grades() -> None:
    assert maturity_points(4000, 3500, 8500, 8) == 6
    assert maturity_points(4000, 3500, 6500, 6) == 4
    assert maturity_points(6000, 2000, 5000, 4) == 0
    assert maturity_grade(4000, 3500, 8500, 8, "pass") == "premium"
    assert maturity_grade(4000, 3500, 6500, 6, "pass") == "standard"
    assert maturity_grade(4500, 2000, 5000, 4, "pass") == "soil_conditioner"
    assert maturity_grade(6000, 2000, 5000, 4, "pass") == "mulch"
    assert maturity_grade(4000, 3500, 8500, 8, "fail") == "reject"
    assert maturity_grade(4000, 3500, 8500, 8, "pending") == "untested"
    with pytest.raises(ValidationError):
        maturity_points(4000, 3500, 8500, 11)


def test_dispatch_pricing_exact() -> None:
    assert dispatch_total_cents(12500, 2400, "premium") == 37500
    assert dispatch_total_cents(10000, 2400, "standard") == 24000
    assert dispatch_total_cents(10000, 2400, "soil_conditioner") == 18000
    assert dispatch_total_cents(10000, 2400, "mulch") == 12000
    assert dispatch_total_cents(333, 2400, "standard") == 799
    assert dispatch_net_cents(37500, 4200, 200) == 32550
    assert dispatch_net_cents(24000, 0, 0) == 24000
    with pytest.raises(ValidationError):
        dispatch_total_cents(10000, 2400, "gold")


def test_digestate_and_biogas_rules() -> None:
    assert digestate_fill_bp(50000, 38000) == 7600
    assert digestate_standing(50000, 0) == "empty"
    assert digestate_standing(50000, 5000) == "low"
    assert digestate_standing(50000, 38000) == "ok"
    assert digestate_standing(50000, 47500) == "full"
    assert digestate_headroom_litres(50000, 38000) == 12000
    assert digestate_solids_kg(38000, 450) == 1710
    assert nutrient_kg(38000, 80) == 304
    assert days_to_full(50000, 38000, 1500) == 8
    assert methane_m3(1200, 5800) == 696
    assert biogas_energy_kwh(1200, 5800) == 6960
    assert biogas_verdict(5800, 3900) == "good"
    assert biogas_verdict(5499, 4000) == "fair"
    assert biogas_verdict(4499, 5000) == "poor"
    assert biogas_verdict(3499, 6000) == "flare_only"
    assert flare_required(3400, 12) is True
    assert flare_required(5800, 31) is True
    assert flare_required(5800, 30) is False
    with pytest.raises(ValidationError):
        biogas_verdict(6000, 4001)


def test_accept_feedstock_gate_outcomes(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    good = seed_batch(store, registry, facility_id, "FB-1")
    result = accept_feedstock(store, registry, row_int(good, "id"))
    assert result["verdict"] == "accept"
    assert result["dry_matter_kg"] == 3360
    assert result["cn_ratio_x100"] == 2000
    batch = result["batch"]
    assert isinstance(batch, dict)
    assert batch["status"] == "accepted"
    dirty = seed_batch(store, registry, facility_id, "FB-2", contamination_bp=900)
    rejected = accept_feedstock(store, registry, row_int(dirty, "id"))
    assert rejected["verdict"] == "reject"
    wet = seed_batch(store, registry, facility_id, "FB-3", moisture_bp=7800)
    held = accept_feedstock(store, registry, row_int(wet, "id"))
    assert held["verdict"] == "quarantine"
    with pytest.raises(ConflictError):
        accept_feedstock(store, registry, row_int(good, "id"))


def test_form_windrow_consumes_accepted_batches(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    first = seed_batch(store, registry, facility_id, "FB-1")
    second = seed_batch(
        store,
        registry,
        facility_id,
        "FB-2",
        wet_kg=8000,
        moisture_bp=3200,
        carbon_bp=4800,
        nitrogen_bp=80,
    )
    for batch in (first, second):
        accept_feedstock(store, registry, row_int(batch, "id"))
    result = form_windrow(
        store,
        registry,
        code="W-1",
        facility_id=facility_id,
        label="Pad A row 1",
        formed_on="2026-03-03",
        batch_ids=(row_int(first, "id"), row_int(second, "id")),
        length_m=60,
    )
    assert result["initial_kg"] == 20000
    assert result["blend_moisture_bp"] == 5600
    assert result["moisture_verdict"] == "ideal"
    assert result["blend_cn_x100"] == 2810
    assert result["cn_verdict"] == "ideal"
    assert result["batches_consumed"] == 2
    for batch in (first, second):
        stored = get_record(store, registry, "feedstock-batch", row_int(batch, "id"))
        assert stored["status"] == "consumed"
    windrow = result["windrow"]
    assert isinstance(windrow, dict)
    assert windrow["status"] == "forming"
    active = activate_windrow(store, registry, row_int(windrow, "id"))
    assert active["status"] == "active"


def test_form_windrow_rolls_back_on_unaccepted_batch(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    accepted = seed_batch(store, registry, facility_id, "FB-1")
    pending = seed_batch(store, registry, facility_id, "FB-2", wet_kg=8000)
    accept_feedstock(store, registry, row_int(accepted, "id"))
    with pytest.raises(ConflictError):
        form_windrow(
            store,
            registry,
            code="W-9",
            facility_id=facility_id,
            label="Pad A row 9",
            formed_on="2026-03-03",
            batch_ids=(row_int(accepted, "id"), row_int(pending, "id")),
        )
    assert list_records(store, registry, "windrow") == []
    stored = get_record(store, registry, "feedstock-batch", row_int(accepted, "id"))
    assert stored["status"] == "accepted"
    with pytest.raises(ValidationError):
        form_windrow(
            store,
            registry,
            code="W-10",
            facility_id=facility_id,
            label="Empty row",
            formed_on="2026-03-03",
            batch_ids=(),
        )


def seed_windrow(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "W-1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "windrow",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "Pad A row 1",
            "formed_on": "2026-03-03",
            "initial_kg": 40000,
            "current_kg": 40000,
            "length_m": 60,
        },
    )


def advance_windrow(store: Store, registry: SpecRegistry, windrow_id: int, *targets: str) -> None:
    for target in targets:
        transition_record(store, registry, "windrow", windrow_id, target)


def test_record_turning_waters_and_reports(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    windrow_id = row_int(seed_windrow(store, registry, facility_id), "id")
    with pytest.raises(ConflictError):
        record_turning(
            store,
            registry,
            windrow_id,
            code="T-0",
            turned_on="2026-03-06",
            operator="Jo",
            temp_before_c_x10=620,
            temp_after_c_x10=540,
            moisture_bp=5600,
        )
    advance_windrow(store, registry, windrow_id, "active")
    result = record_turning(
        store,
        registry,
        windrow_id,
        code="T-1",
        turned_on="2026-03-06",
        operator="Jo",
        temp_before_c_x10=620,
        temp_after_c_x10=540,
        moisture_bp=5600,
        water_added_litres=800,
    )
    assert result["temperature_verdict"] == "sanitising"
    assert result["compliant"] is True
    assert result["moisture_verdict"] == "ideal"
    assert result["mass_loss_bp"] == -200
    stored = get_record(store, registry, "windrow", windrow_id)
    assert row_int(stored, "current_kg") == 40800


def test_curing_and_maturity_age_gates(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    windrow_id = row_int(seed_windrow(store, registry, facility_id), "id")
    advance_windrow(store, registry, windrow_id, "active")
    with pytest.raises(ConflictError):
        start_curing(store, registry, windrow_id, on_date="2026-03-30")
    curing = start_curing(store, registry, windrow_id, on_date="2026-03-31")
    assert curing["age_days"] == 28
    assert curing["expected_phase"] == "curing"
    with pytest.raises(ConflictError):
        mature_windrow(store, registry, windrow_id, on_date="2026-04-27")
    mature = mature_windrow(store, registry, windrow_id, on_date="2026-04-28")
    assert mature["age_days"] == 56
    windrow = mature["windrow"]
    assert isinstance(windrow, dict)
    assert windrow["status"] == "mature"


def test_quality_test_grades_and_pathogen_return(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    windrow_id = row_int(seed_windrow(store, registry, facility_id), "id")
    advance_windrow(store, registry, windrow_id, "active", "curing", "mature")
    passed = record_quality_test(
        store,
        registry,
        windrow_id,
        code="Q-1",
        tested_on="2026-04-28",
        tester="Lab",
        moisture_bp=4000,
        organic_matter_bp=3500,
        germination_bp=8500,
        stability_index=8,
        pathogen_result="pass",
    )
    assert passed["grade"] == "premium"
    assert passed["points"] == 6
    assert passed["windrow_status"] == "mature"
    failed = record_quality_test(
        store,
        registry,
        windrow_id,
        code="Q-2",
        tested_on="2026-04-29",
        tester="Lab",
        moisture_bp=4000,
        organic_matter_bp=3500,
        germination_bp=8500,
        stability_index=8,
        pathogen_result="fail",
    )
    assert failed["grade"] == "reject"
    assert failed["windrow_status"] == "curing"
    stored = get_record(store, registry, "windrow", windrow_id)
    assert stored["status"] == "curing"


def test_record_screening_restates_windrow(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    windrow_id = row_int(seed_windrow(store, registry, facility_id), "id")
    advance_windrow(store, registry, windrow_id, "active", "curing", "mature")
    with pytest.raises(ConflictError):
        record_screening(
            store,
            registry,
            windrow_id,
            code="S-0",
            screened_on="2026-05-01",
            operator="Jo",
            input_kg=41000,
            fine_kg=30000,
            oversize_kg=8000,
            reject_kg=1000,
        )
    result = record_screening(
        store,
        registry,
        windrow_id,
        code="S-1",
        screened_on="2026-05-01",
        operator="Jo",
        input_kg=20000,
        fine_kg=13000,
        oversize_kg=5000,
        reject_kg=1200,
    )
    assert result["remaining_kg"] == 38000
    shares = result["shares"]
    assert isinstance(shares, dict)
    assert shares["fine_bp"] == 6500
    stored = get_record(store, registry, "windrow", windrow_id)
    assert stored["status"] == "screened"
    assert row_int(stored, "current_kg") == 38000


def seed_digestate_tank(
    store: Store, registry: SpecRegistry, facility_id: int
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "digestate-tank",
        {
            "code": "DT-1",
            "facility_id": facility_id,
            "label": "Digestate store",
            "capacity_litres": 50000,
            "current_litres": 38000,
            "solids_bp": 450,
            "emptied_on": "2026-02-15",
        },
    )


def test_digestate_fill_and_empty(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    tank_id = row_int(seed_digestate_tank(store, registry, facility_id), "id")
    filled = fill_digestate(store, registry, tank_id, litres=2000)
    assert filled["fill_bp"] == 8000
    assert filled["standing"] == "ok"
    with pytest.raises(ConflictError):
        fill_digestate(store, registry, tank_id, litres=10001)
    emptied = empty_digestate(store, registry, tank_id, emptied_on="2026-03-10", litres=10000)
    assert emptied["drawn_litres"] == 10000
    assert emptied["solids_kg"] == 450
    stored = get_record(store, registry, "digestate-tank", tank_id)
    assert row_int(stored, "current_litres") == 30000
    assert stored["emptied_on"] == "2026-03-10"
    whole = empty_digestate(store, registry, tank_id, emptied_on="2026-03-12")
    assert whole["drawn_litres"] == 30000
    assert whole["solids_kg"] == 1350


def test_record_biogas_reading_energy(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    tank_id = row_int(seed_digestate_tank(store, registry, facility_id), "id")
    result = record_biogas_reading(
        store,
        registry,
        code="BG-1",
        facility_id=facility_id,
        read_on="2026-03-06",
        reader="Jo",
        methane_bp=5800,
        co2_bp=3900,
        flow_m3=1200,
        pressure_mbar=12,
        digestate_tank_id=tank_id,
    )
    assert result["verdict"] == "good"
    assert result["methane_m3"] == 696
    assert result["energy_kwh"] == 6960
    assert result["flare_required"] is False
    weak = record_biogas_reading(
        store,
        registry,
        code="BG-2",
        facility_id=facility_id,
        read_on="2026-03-07",
        reader="Jo",
        methane_bp=3200,
        co2_bp=6100,
        flow_m3=800,
    )
    assert weak["verdict"] == "flare_only"
    assert weak["flare_required"] is True
    assert weak["energy_kwh"] == 2560


def test_book_advance_and_cancel_dispatch(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    party_id = seed_party(store, registry)
    windrow_id = row_int(seed_windrow(store, registry, facility_id), "id")
    advance_windrow(store, registry, windrow_id, "active", "curing", "mature", "screened")
    booked = book_dispatch(
        store,
        registry,
        code="CD-1",
        facility_id=facility_id,
        party_id=party_id,
        dispatched_on="2026-05-03",
        kg=12500,
        grade="premium",
        price_cents_per_tonne=2400,
        windrow_id=windrow_id,
    )
    assert booked["total_cents"] == 37500
    stored = get_record(store, registry, "windrow", windrow_id)
    assert row_int(stored, "current_kg") == 27500
    dispatch = booked["dispatch"]
    assert isinstance(dispatch, dict)
    dispatch_id = row_int(dispatch, "id")
    loaded = advance_dispatch(store, registry, dispatch_id, to_status="loaded")
    assert loaded["total_cents"] == 37500
    cancelled = cancel_dispatch(store, registry, dispatch_id)
    restored = get_record(store, registry, "windrow", windrow_id)
    assert row_int(restored, "current_kg") == 40000
    cancelled_row = cancelled["dispatch"]
    assert isinstance(cancelled_row, dict)
    assert cancelled_row["status"] == "cancelled"
    with pytest.raises(ConflictError):
        book_dispatch(
            store,
            registry,
            code="CD-2",
            facility_id=facility_id,
            party_id=party_id,
            dispatched_on="2026-05-04",
            kg=40001,
            grade="standard",
            price_cents_per_tonne=2400,
            windrow_id=windrow_id,
        )
    assert [row["code"] for row in list_records(store, registry, "compost-dispatch")] == ["CD-1"]
