"""Shared seeding for carbon tests: facility, factors, inventory.

Each helper writes through the record engine or a domain
operation and moves status through transitions, exactly as the
CLI would, so tests start from states the system can reach.
"""

from sortmark.carbon import purchase_offset_credit
from sortmark.records import create_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def seed_facility(store: Store, registry: SpecRegistry, code: str = "MRF1") -> int:
    facility = create_record(
        store, registry, "facility", {"code": code, "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_factor(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str = "DIESEL",
    scope: str = "scope1",
    category: str = "diesel",
    unit: str = "litre",
    factor_milli: int = 2680,
    valid_from: str = "2026-01-01",
    valid_to: str = "",
    facility_id: int | None = None,
    activate: bool = True,
) -> int:
    values: dict[str, object] = {
        "code": code,
        "label": f"{category} factor",
        "scope": scope,
        "category": category,
        "unit": unit,
        "factor_milli_kg_per_unit": factor_milli,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "source": "published table",
    }
    if facility_id is not None:
        values["facility_id"] = facility_id
    factor = create_record(store, registry, "emission-factor", values)
    factor_id = row_int(factor, "id")
    if activate:
        transition_record(store, registry, "emission-factor", factor_id, "active")
    return factor_id


def seed_inventory(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "INV2026",
    period_start: str = "2026-01-01",
    period_days: int = 365,
    open_it: bool = True,
) -> int:
    inventory = create_record(
        store,
        registry,
        "ghg-inventory",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "2026 inventory",
            "period_start": period_start,
            "period_days": period_days,
            "base_year": 2025,
        },
    )
    inventory_id = row_int(inventory, "id")
    if open_it:
        transition_record(store, registry, "ghg-inventory", inventory_id, "open")
    return inventory_id


def seed_credit(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "OFF1",
    quantity_kg: int = 100000,
    price_cents_per_tonne: int = 2500,
    expires_on: str = "",
) -> int:
    result = purchase_offset_credit(
        store,
        registry,
        code=code,
        facility_id=facility_id,
        label="Woodland credits",
        registry_name="Registry A",
        vintage_year=2025,
        quantity_kg=quantity_kg,
        price_cents_per_tonne=price_cents_per_tonne,
        purchased_on="2026-02-01",
        expires_on=expires_on,
    )
    credit = result["credit"]
    if not isinstance(credit, dict):
        raise TypeError("credit result must be a record")
    return row_int(credit, "id")


def seed_project(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "LED1",
    expected_kg: int = 50000,
    capex_cents: int = 1200000,
    annual_saving_cents: int = 400000,
    activate: bool = True,
) -> int:
    project = create_record(
        store,
        registry,
        "reduction-project",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "LED retrofit",
            "kind": "energy_efficiency",
            "starts_on": "2026-03-01",
            "expected_annual_saving_kg": expected_kg,
            "capex_cents": capex_cents,
            "annual_saving_cents": annual_saving_cents,
            "lifetime_years": 10,
        },
    )
    project_id = row_int(project, "id")
    if activate:
        transition_record(store, registry, "reduction-project", project_id, "approved")
        transition_record(store, registry, "reduction-project", project_id, "active")
    return project_id
