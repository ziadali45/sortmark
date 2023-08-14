from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_energy import ENERGY_SPECS, register_energy
from sortmark.records import create_record, row_int
from sortmark.schema_energy import ENERGY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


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
        "carbon-entry",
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
        "carbon_entries",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
