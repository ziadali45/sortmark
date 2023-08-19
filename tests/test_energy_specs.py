from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_energy import ENERGY_SPECS, register_energy
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_energy import ENERGY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    # Local registration, guarded so the suite still passes once
    # the energy specs are wired into build_registry centrally.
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


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    return row_int(facility, "id")


def seed_meter(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "MTR1"
) -> dict[str, object]:
    return create_record(
        store, registry, "energy-meter",
        {"code": code, "facility_id": facility_id, "utility": "electricity",
         "name": "Main incomer", "serial_ref": "SN-100",
         "rollover_modulus_kwh": 100000, "multiplier": 1,
         "contracted_kw": 400, "installed_on": "2026-12-01"},
    )


def seed_tariff(
    store: Store, registry: SpecRegistry, facility_id: int, code: str = "TAR1"
) -> dict[str, object]:
    return create_record(
        store, registry, "utility-tariff",
        {"code": code, "facility_id": facility_id, "utility": "electricity",
         "name": "Grid 2027", "starts_on": "2027-01-01", "ends_on": "2027-12-31",
         "band1_limit_kwh": 1000, "band1_millicents_per_kwh": 24375,
         "band2_millicents_per_kwh": 18750,
         "standing_charge_cents_per_day": 450, "demand_cents_per_kw": 1200,
         "excess_demand_bp": 15000, "tax_bp": 500},
    )


def seed_bill(
    store: Store, registry: SpecRegistry, meter_id: int, tariff_id: int,
    code: str = "BILL1", billed_cents: int = 670000,
) -> dict[str, object]:
    return create_record(
        store, registry, "utility-bill",
        {"code": code, "meter_id": meter_id, "tariff_id": tariff_id,
         "period_start": "2027-01-01", "period_end": "2027-01-31",
         "due_on": "2027-02-14", "billed_kwh": 1520,
         "billed_cents": billed_cents, "peak_kw": 460},
    )


def test_energy_specs_register_without_duplicates(registry: SpecRegistry) -> None:
    names = [spec.name for spec in ENERGY_SPECS]
    assert names == [
        "energy-meter", "meter-reading", "utility-tariff", "utility-bill",
        "energy-allocation", "demand-event", "renewable-certificate",
        "carbon-entry", "energy-target",
    ]
    for name in names:
        assert registry.names().count(name) == 1
    with pytest.raises(ValueError, match="duplicate entity spec energy-meter"):
        register_energy(registry)


def test_energy_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in ENERGY_MIGRATIONS] == [33, 34, 35]
    applied = store.applied_migrations()
    for version in (33, 34, 35):
        assert applied.count(version) == 1
    assert store.migrate(ENERGY_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "energy_meters", "meter_readings", "utility_tariffs", "utility_bills",
        "energy_allocations", "demand_events", "renewable_certificates",
        "carbon_entries", "energy_targets",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_meter_defaults_transitions_and_validation(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    assert meter["status"] == "active"
    assert meter["contracted_kw"] == 400
    assert get_by_code(store, registry, "energy-meter", "mtr1")["id"] == meter["id"]
    faulty = transition_record(store, registry, "energy-meter",
                               row_int(meter, "id"), "faulty")
    assert faulty["status"] == "faulty"
    back = transition_record(store, registry, "energy-meter",
                             row_int(meter, "id"), "active")
    assert back["status"] == "active"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "energy-meter",
                          row_int(meter, "id"), "active")
    with pytest.raises(TransitionError):
        update_record(store, registry, "energy-meter", row_int(meter, "id"),
                      {"status": "retired"})
    with pytest.raises(ConflictError):
        seed_meter(store, registry, facility_id)
    with pytest.raises(ValidationError):
        create_record(store, registry, "energy-meter",
                      {"code": "MTR2", "facility_id": facility_id,
                       "utility": "steam", "name": "Bad",
                       "installed_on": "2027-01-01"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "energy-meter",
                      {"code": "MTR3", "facility_id": 9999,
                       "name": "Orphan", "installed_on": "2027-01-01"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "energy-meter",
                      {"code": "MTR4", "facility_id": facility_id,
                       "name": "Zero multiplier", "multiplier": 0,
                       "installed_on": "2027-01-01"})


def test_reading_and_tariff_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    reading = create_record(
        store, registry, "meter-reading",
        {"code": "RD1", "meter_id": row_int(meter, "id"),
         "read_on": "2027-01-31", "register_kwh": 1400,
         "previous_register_kwh": 99900, "consumption_kwh": 1500},
    )
    assert reading["status"] == "recorded"
    assert reading["kind"] == "actual"
    verified = transition_record(store, registry, "meter-reading",
                                 row_int(reading, "id"), "verified")
    assert verified["status"] == "verified"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "meter-reading",
                          row_int(reading, "id"), "recorded")
    tariff = seed_tariff(store, registry, facility_id)
    assert tariff["status"] == "draft"
    assert tariff["excess_demand_bp"] == 15000
    assert tariff["tax_bp"] == 500
    active = transition_record(store, registry, "utility-tariff",
                               row_int(tariff, "id"), "active")
    assert active["status"] == "active"
    with pytest.raises(ValidationError):
        create_record(store, registry, "utility-tariff",
                      {"code": "TAR2", "facility_id": facility_id,
                       "name": "Bad tax", "starts_on": "2027-01-01",
                       "ends_on": "2027-12-31", "tax_bp": 10001})


def test_bill_spec_lifecycle(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    meter = seed_meter(store, registry, facility_id)
    tariff = seed_tariff(store, registry, facility_id)
    bill = seed_bill(store, registry, row_int(meter, "id"), row_int(tariff, "id"))
    assert bill["status"] == "received"
    assert bill["metered_kwh"] == 0
    assert bill["variance_cents"] == 0
    for target in ("disputed", "reconciled", "approved", "paid"):
        bill = transition_record(store, registry, "utility-bill",
                                 row_int(bill, "id"), target)
        assert bill["status"] == target
    with pytest.raises(TransitionError):
        transition_record(store, registry, "utility-bill",
                          row_int(bill, "id"), "approved")
    bills = list_records(store, registry, "utility-bill",
                         filters={"status": "paid"})
    assert [row["code"] for row in bills] == ["BILL1"]
    with pytest.raises(ValidationError):
        seed_bill(store, registry, row_int(meter, "id"), row_int(tariff, "id"),
                  code="BILL2", billed_cents=-1)


def test_allocation_and_demand_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    line = create_record(store, registry, "line",
                         {"code": "LINE1", "facility_id": facility_id,
                          "name": "Optical sort", "capacity_kg_per_hour": 5000})
    meter = seed_meter(store, registry, facility_id)
    tariff = seed_tariff(store, registry, facility_id)
    bill = seed_bill(store, registry, row_int(meter, "id"), row_int(tariff, "id"))
    allocation = create_record(
        store, registry, "energy-allocation",
        {"code": "AL1", "bill_id": row_int(bill, "id"),
         "line_id": row_int(line, "id"), "cost_centre": "sorting",
         "weight": 3, "share_bp": 5000, "allocated_kwh": 750,
         "allocated_cents": 335000},
    )
    assert allocation["status"] == "draft"
    posted = transition_record(store, registry, "energy-allocation",
                               row_int(allocation, "id"), "posted")
    assert posted["status"] == "posted"
    unlinked = create_record(
        store, registry, "energy-allocation",
        {"code": "AL2", "bill_id": row_int(bill, "id"),
         "cost_centre": "baling", "weight": 2},
    )
    assert unlinked["line_id"] is None
    event = create_record(
        store, registry, "demand-event",
        {"code": "DE1", "meter_id": row_int(meter, "id"),
         "occurred_on": "2027-01-15", "peak_kw": 460,
         "contracted_kw": 400, "excess_kw": 60,
         "duration_minutes": 30, "charge_cents": 108000},
    )
    assert event["status"] == "recorded"
    waived = transition_record(store, registry, "demand-event",
                               row_int(event, "id"), "waived")
    assert waived["status"] == "waived"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "demand-event",
                          row_int(event, "id"), "verified")


def test_certificate_and_carbon_specs(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    cert = create_record(
        store, registry, "renewable-certificate",
        {"code": "CERT1", "facility_id": facility_id,
         "scheme": "guarantee_of_origin", "vintage_year": 2026,
         "quantity_kwh": 2000, "issued_on": "2027-01-05",
         "expires_on": "2027-12-31"},
    )
    assert cert["status"] == "held"
    assert cert["retired_kwh"] == 0
    assert cert["retired_on"] == ""
    retired = transition_record(store, registry, "renewable-certificate",
                                row_int(cert, "id"), "retired")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "renewable-certificate",
                          row_int(cert, "id"), "held")
    with pytest.raises(ValidationError):
        create_record(store, registry, "renewable-certificate",
                      {"code": "CERT2", "facility_id": facility_id,
                       "scheme": "carbon_credit", "quantity_kwh": 100,
                       "issued_on": "2027-01-05", "expires_on": "2027-12-31"})
    entry = create_record(
        store, registry, "carbon-entry",
        {"code": "CO1", "facility_id": facility_id,
         "period_start": "2027-01-01", "period_end": "2027-01-31",
         "energy_kwh": 1500, "processed_kg": 250000,
         "emission_factor_g_per_kwh": 207, "co2_grams": 310500,
         "intensity_g_per_tonne": 1242},
    )
    assert entry["status"] == "draft"
    posted = transition_record(store, registry, "carbon-entry",
                               row_int(entry, "id"), "posted")
    assert posted["status"] == "posted"
    entries = list_records(store, registry, "carbon-entry",
                           filters={"facility_id": facility_id})
    assert [row["code"] for row in entries] == ["CO1"]
