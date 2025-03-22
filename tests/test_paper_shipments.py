"""Paper shipment dispatch, delivery, void and reject removal."""

from typing import cast

import pytest

from paper_seed import seed_base, seed_fibre_lot
from sortmark.errors import ConflictError
from sortmark.paper_dispatch import (
    deliver_paper_shipment,
    dispatch_paper_shipment,
    remove_reject_load,
    void_paper_shipment,
)
from sortmark.records import get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def test_dispatch_prices_by_grade_and_draws_stock(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    result = dispatch_paper_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        fibre_lot_id=row_int(lot, "id"),
        buyer="Board Mill",
        shipped_on="2026-02-04",
        net_g=10000000,
        moisture_bp=1200,
        prohibitives_bp=200,
        haul_cents=5000,
    )
    shipment = cast(dict[str, object], result["shipment"])
    updated_lot = cast(dict[str, object], result["fibre_lot"])
    price = cast(dict[str, int], result["price"])
    assert price["billable_g"] == 9777778
    assert price["gross_cents"] == 117333
    assert price["deduction_cents"] == 1173
    assert price["net_cents"] == 111160
    assert shipment["status"] == "dispatched"
    assert shipment["price_cents_per_tonne"] == 12000
    assert shipment["net_cents"] == 111160
    assert updated_lot["stock_g"] == 7000000
    assert updated_lot["dry_g"] == 6300000
    assert updated_lot["status"] == "available"


def test_dispatch_override_price_and_deplete_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    result = dispatch_paper_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        fibre_lot_id=row_int(lot, "id"),
        buyer="Board Mill",
        shipped_on="2026-02-04",
        net_g=17000000,
        moisture_bp=1000,
        price_cents_per_tonne=15000,
    )
    shipment = cast(dict[str, object], result["shipment"])
    updated_lot = cast(dict[str, object], result["fibre_lot"])
    assert shipment["gross_cents"] == 255000
    assert shipment["net_cents"] == 255000
    assert updated_lot["stock_g"] == 0
    assert updated_lot["status"] == "depleted"
    with pytest.raises(ConflictError):
        dispatch_paper_shipment(
            store,
            registry,
            code="SHP-2",
            facility_id=facility_id,
            fibre_lot_id=row_int(lot, "id"),
            buyer="Board Mill",
            shipped_on="2026-02-05",
            net_g=1,
            moisture_bp=1000,
        )


def test_dispatch_beyond_stock_rolls_back(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    with pytest.raises(ConflictError):
        dispatch_paper_shipment(
            store,
            registry,
            code="SHP-X",
            facility_id=facility_id,
            fibre_lot_id=row_int(lot, "id"),
            buyer="Board Mill",
            shipped_on="2026-02-04",
            net_g=17000001,
            moisture_bp=1000,
        )
    assert list_records(store, registry, "paper-shipment") == []
    unchanged = get_record(store, registry, "fibre-lot", row_int(lot, "id"))
    assert unchanged["stock_g"] == 17000000


def dispatch_ten_tonnes(store: Store, registry: SpecRegistry, facility_id: int, lot_id: int) -> int:
    result = dispatch_paper_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        fibre_lot_id=lot_id,
        buyer="Board Mill",
        shipped_on="2026-02-04",
        net_g=10000000,
        moisture_bp=1000,
    )
    shipment = cast(dict[str, object], result["shipment"])
    return row_int(shipment, "id")


def test_deliver_shipment_is_final(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    shipment_id = dispatch_ten_tonnes(store, registry, facility_id, row_int(lot, "id"))
    result = deliver_paper_shipment(store, registry, shipment_id)
    delivered = cast(dict[str, object], result["shipment"])
    assert delivered["status"] == "delivered"
    assert result["net_cents"] == 120000
    with pytest.raises(ConflictError):
        deliver_paper_shipment(store, registry, shipment_id)
    with pytest.raises(ConflictError):
        void_paper_shipment(store, registry, shipment_id)


def test_void_shipment_returns_stock(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    result = dispatch_paper_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        fibre_lot_id=row_int(lot, "id"),
        buyer="Board Mill",
        shipped_on="2026-02-04",
        net_g=17000000,
        moisture_bp=1000,
    )
    shipment = cast(dict[str, object], result["shipment"])
    voided = void_paper_shipment(store, registry, row_int(shipment, "id"))
    voided_shipment = cast(dict[str, object], voided["shipment"])
    restored_lot = cast(dict[str, object], voided["fibre_lot"])
    assert voided_shipment["status"] == "void"
    assert restored_lot["stock_g"] == 17000000
    assert restored_lot["dry_g"] == 15300000
    assert restored_lot["status"] == "available"


def test_remove_reject_load(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    seed_fibre_lot(store, registry, facility_id, grade_id)
    rejects = list_records(store, registry, "reject-load")
    assert len(rejects) == 1
    result = remove_reject_load(store, registry, row_int(rejects[0], "id"))
    removed = cast(dict[str, object], result["reject_load"])
    assert removed["status"] == "removed"
    assert result["disposal_cents"] == 16000
    with pytest.raises(ConflictError):
        remove_reject_load(store, registry, row_int(rejects[0], "id"))
