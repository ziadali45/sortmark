"""Glass shipment dispatch, delivery, void and target closing."""

import pytest

from glass_seed import seed_base, seed_bunker
from sortmark.audit import audit_trail
from sortmark.domain_people import PERMISSIONS
from sortmark.errors import ConflictError
from sortmark.glass_dispatch import (
    close_glass_target,
    deliver_cullet_shipment,
    dispatch_cullet_shipment,
    void_cullet_shipment,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record


def stocked_bunker(store: Store, registry: SpecRegistry) -> tuple[int, int]:
    facility_id, _, bunker_id = seed_base(store, registry)
    update_record(store, registry, "cullet-bunker", bunker_id, {"stock_kg": 17000})
    return facility_id, bunker_id


def dispatch(
    store: Store, registry: SpecRegistry, facility_id: int, bunker_id: int
) -> dict[str, object]:
    return dispatch_cullet_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        bunker_id=bunker_id,
        buyer="Flint Glass Co",
        grade="flint",
        shipped_on="2026-02-04",
        net_kg=10000,
        price_cents_per_tonne=4500,
        contamination_bp=300,
        haul_cents=2000,
        actor="ruth",
    )


def test_glass_write_permission_is_registered() -> None:
    assert "glass.write" in PERMISSIONS
    assert PERMISSIONS.count("glass.write") == 1


def test_dispatch_prices_and_draws_stock(store: Store, registry: SpecRegistry) -> None:
    facility_id, bunker_id = stocked_bunker(store, registry)
    result = dispatch(store, registry, facility_id, bunker_id)
    assert result["price"] == {
        "gross_cents": 45000,
        "deduction_cents": 900,
        "haul_cents": 2000,
        "net_cents": 42100,
    }
    shipment = result["shipment"]
    assert isinstance(shipment, dict)
    assert shipment["status"] == "dispatched"
    assert shipment["gross_cents"] == 45000
    assert shipment["deduction_cents"] == 900
    assert shipment["net_cents"] == 42100
    bunker = result["bunker"]
    assert isinstance(bunker, dict)
    assert bunker["stock_kg"] == 7000
    trail = audit_trail(store, entity="cullet-shipment")
    assert [(row["action"], row["actor"]) for row in trail] == [("create", "ruth")]


def test_dispatch_refuses_overdraw_and_wrong_grade(store: Store, registry: SpecRegistry) -> None:
    facility_id, bunker_id = stocked_bunker(store, registry)
    with pytest.raises(ConflictError):
        dispatch_cullet_shipment(
            store,
            registry,
            code="SHP-X",
            facility_id=facility_id,
            bunker_id=bunker_id,
            buyer="Flint Glass Co",
            grade="flint",
            shipped_on="2026-02-04",
            net_kg=17001,
            price_cents_per_tonne=4500,
        )
    green = seed_bunker(store, registry, facility_id, code="BNK-GRN", colour="green", stock_kg=5000)
    with pytest.raises(ConflictError):
        dispatch_cullet_shipment(
            store,
            registry,
            code="SHP-Y",
            facility_id=facility_id,
            bunker_id=row_int(green, "id"),
            buyer="Flint Glass Co",
            grade="flint",
            shipped_on="2026-02-04",
            net_kg=1000,
            price_cents_per_tonne=4500,
        )
    bunker = get_record(store, registry, "cullet-bunker", bunker_id)
    assert bunker["stock_kg"] == 17000


def test_deliver_is_final_and_void_returns_stock(store: Store, registry: SpecRegistry) -> None:
    facility_id, bunker_id = stocked_bunker(store, registry)
    shipment = dispatch(store, registry, facility_id, bunker_id)["shipment"]
    assert isinstance(shipment, dict)
    shipment_id = row_int(shipment, "id")
    result = void_cullet_shipment(store, registry, shipment_id)
    voided = result["shipment"]
    assert isinstance(voided, dict)
    assert voided["status"] == "void"
    bunker = result["bunker"]
    assert isinstance(bunker, dict)
    assert bunker["stock_kg"] == 17000
    with pytest.raises(ConflictError):
        deliver_cullet_shipment(store, registry, shipment_id)
    second = dispatch_cullet_shipment(
        store,
        registry,
        code="SHP-2",
        facility_id=facility_id,
        bunker_id=bunker_id,
        buyer="Flint Glass Co",
        grade="flint",
        shipped_on="2026-02-05",
        net_kg=10000,
        price_cents_per_tonne=4500,
        contamination_bp=300,
        haul_cents=2000,
    )["shipment"]
    assert isinstance(second, dict)
    delivered = deliver_cullet_shipment(store, registry, row_int(second, "id"))
    assert delivered["net_cents"] == 42100
    record = delivered["shipment"]
    assert isinstance(record, dict)
    assert record["status"] == "delivered"
    with pytest.raises(ConflictError):
        void_cullet_shipment(store, registry, row_int(second, "id"))
    bunker = get_record(store, registry, "cullet-bunker", bunker_id)
    assert bunker["stock_kg"] == 7000


def test_close_glass_target_met_and_missed(store: Store, registry: SpecRegistry) -> None:
    facility_id, _, _ = seed_base(store, registry)
    target = create_record(
        store,
        registry,
        "glass-target",
        {
            "code": "GT-1",
            "facility_id": facility_id,
            "period_start": "2026-02-01",
            "target_bp": 8000,
        },
    )
    result = close_glass_target(
        store, registry, row_int(target, "id"), inbound_kg=10000, recovered_kg=9000
    )
    assert result["outcome"] == "met"
    assert result["recovery_bp"] == 9000
    assert result["attainment_bp"] == 11250
    assert result["shortfall_kg"] == 0
    closed = result["target"]
    assert isinstance(closed, dict)
    assert closed["status"] == "met"
    assert closed["recovered_kg"] == 9000
    with pytest.raises(ConflictError):
        close_glass_target(
            store, registry, row_int(target, "id"), inbound_kg=10000, recovered_kg=9000
        )
    second = create_record(
        store,
        registry,
        "glass-target",
        {
            "code": "GT-2",
            "facility_id": facility_id,
            "period_start": "2026-03-01",
            "target_bp": 8000,
        },
    )
    missed = close_glass_target(
        store, registry, row_int(second, "id"), inbound_kg=10000, recovered_kg=7000
    )
    assert missed["outcome"] == "missed"
    assert missed["recovery_bp"] == 7000
    assert missed["attainment_bp"] == 8750
    assert missed["shortfall_kg"] == 1000
