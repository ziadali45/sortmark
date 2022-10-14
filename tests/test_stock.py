import pytest

from sortmark.errors import ValidationError
from sortmark.records import create_record
from sortmark.specs import SpecRegistry
from sortmark.stock import (
    contract_active_on,
    run_summary,
    run_yield_bp,
    stock_balance_kg,
)
from sortmark.store import Store
from sortmark.transitions import transition_record


def seed(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "N", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET", "category": "plastic"},
    )
    line = create_record(
        store,
        registry,
        "line",
        {
            "code": "L1",
            "facility_id": int(str(facility["id"])),
            "name": "Line 1",
            "capacity_kg_per_hour": 5000,
        },
    )
    return {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "line_id": int(str(line["id"])),
    }


def test_stock_balance_signed_sum(store: Store, registry: SpecRegistry) -> None:
    ids = seed(store, registry)
    for code, kind, kg in (
        ("MOV1", "inbound", 12000),
        ("MOV2", "shipped", -9000),
        ("MOV3", "residue", -1500),
    ):
        create_record(
            store,
            registry,
            "movement",
            {
                "code": code,
                "facility_id": ids["facility_id"],
                "material_id": ids["material_id"],
                "kind": kind,
                "kg": kg,
                "moved_on": "2026-12-25",
            },
        )
    assert stock_balance_kg(store, ids["facility_id"], ids["material_id"]) == 1500


def test_run_yield_exact() -> None:
    assert run_yield_bp(12000, 9000) == 7500
    assert run_yield_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        run_yield_bp(100, 101)


def test_run_summary(store: Store, registry: SpecRegistry) -> None:
    ids = seed(store, registry)
    run = create_record(
        store,
        registry,
        "run",
        {
            "code": "RUN1",
            "line_id": ids["line_id"],
            "shift_date": "2026-12-25",
            "input_kg": 12000,
            "output_kg": 9000,
            "residue_kg": 2400,
            "downtime_minutes": 35,
        },
    )
    summary = run_summary(store, registry, int(str(run["id"])))
    assert summary["unaccounted_kg"] == 600
    assert summary["yield_bp"] == 7500
    assert summary["downtime_minutes"] == 35


def test_contract_active_window(store: Store, registry: SpecRegistry) -> None:
    ids = seed(store, registry)
    party = create_record(
        store, registry, "party", {"code": "BUYER1", "name": "Repro", "kind": "buyer"}
    )
    contract = create_record(
        store,
        registry,
        "contract",
        {
            "code": "CON1",
            "party_id": int(str(party["id"])),
            "material_id": ids["material_id"],
            "price_cents_per_tonne": 12000,
            "starts_on": "2026-01-01",
            "ends_on": "2026-12-31",
        },
    )
    assert contract_active_on(contract, "2026-06-01") is False  # still draft
    active = transition_record(store, registry, "contract", int(str(contract["id"])), "active")
    assert contract_active_on(active, "2026-06-01") is True
    assert contract_active_on(active, "2027-01-01") is False
