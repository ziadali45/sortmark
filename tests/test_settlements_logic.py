import pytest

from sortmark.app import build_registry
from sortmark.domain_commercial import register_commercial
from sortmark.errors import ConflictError, ValidationError
from sortmark.pricing import (
    adjusted_price_cents_per_tonne,
    adjustment_from_index,
    apply_movement_bp,
    bp_share_cents,
    clamp_movement_bp,
    compound_movement_bp,
    index_movement_bp,
    price_for_kg,
    weighted_price_cents_per_tonne,
)
from sortmark.records import create_record
from sortmark.schema_commercial import COMMERCIAL_MIGRATIONS
from sortmark.settlements import (
    RebateTier,
    ShipmentLine,
    build_settlement,
    deduction_cents,
    delivered_kg,
    next_tier_gap_kg,
    rebate_cents,
    rebate_rate_bp,
    settlement_net_cents,
    settlement_totals,
    validate_tiers,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def test_index_movement_bp_exact() -> None:
    assert index_movement_bp(12000, 13200) == 1000
    assert index_movement_bp(12000, 10800) == -1000
    assert index_movement_bp(12000, 12000) == 0
    assert index_movement_bp(12000, 12001) == 1
    assert index_movement_bp(12000, 11999) == -1
    assert index_movement_bp(20000, 20001) == 1  # exactly half a bp, up
    assert index_movement_bp(20000, 19999) == -1  # half a bp down, magnitude up
    assert index_movement_bp(30000, 31000) == 333
    assert index_movement_bp(30000, 29000) == -333
    with pytest.raises(ValidationError):
        index_movement_bp(0, 12000)
    with pytest.raises(ValidationError):
        index_movement_bp(12000, -1)


def test_clamp_movement_caps_and_floors() -> None:
    assert clamp_movement_bp(2000, cap_bp=500) == 500
    assert clamp_movement_bp(2000, cap_bp=2500) == 2000
    assert clamp_movement_bp(-2000, floor_bp=300) == -300
    assert clamp_movement_bp(-2000, floor_bp=2500) == -2000
    assert clamp_movement_bp(2000, cap_bp=500, floor_bp=300) == 500
    assert clamp_movement_bp(-2000, cap_bp=500, floor_bp=300) == -300
    assert clamp_movement_bp(2000) == 2000
    assert clamp_movement_bp(0, cap_bp=0, floor_bp=0) == 0
    with pytest.raises(ValidationError):
        clamp_movement_bp(100, cap_bp=-1)
    with pytest.raises(ValidationError):
        clamp_movement_bp(-100, floor_bp=-1)


def test_apply_and_adjusted_price_exact() -> None:
    assert apply_movement_bp(12000, 1000) == 13200
    assert apply_movement_bp(12000, -1000) == 10800
    assert apply_movement_bp(1, 5000) == 2  # 1.5 cents rounds up
    assert apply_movement_bp(0, 5000) == 0
    assert adjusted_price_cents_per_tonne(12000, 2000, cap_bp=500) == 12600
    assert adjusted_price_cents_per_tonne(12000, -2000, floor_bp=300) == 11640
    assert adjusted_price_cents_per_tonne(12000, -5000, min_cents_per_tonne=9000) == 9000
    assert adjusted_price_cents_per_tonne(12000, 5000, max_cents_per_tonne=15000) == 15000
    assert (
        adjusted_price_cents_per_tonne(12000, 2000, cap_bp=500, max_cents_per_tonne=12500) == 12500
    )
    with pytest.raises(ValidationError):
        apply_movement_bp(12000, -10000)
    with pytest.raises(ValidationError):
        adjusted_price_cents_per_tonne(
            12000, 0, min_cents_per_tonne=13000, max_cents_per_tonne=12000
        )


def test_price_for_kg_and_bp_share_half_up() -> None:
    assert price_for_kg(12000, 13200) == 158400
    assert price_for_kg(1000, 12000) == 12000
    assert price_for_kg(1, 1500) == 2
    assert price_for_kg(1, 1499) == 1
    assert price_for_kg(333, 10000) == 3330
    assert price_for_kg(0, 12000) == 0
    assert bp_share_cents(158400, 250) == 3960
    assert bp_share_cents(1, 5000) == 1
    assert bp_share_cents(10000, 10000) == 10000
    assert bp_share_cents(10000, 0) == 0
    with pytest.raises(ValidationError):
        price_for_kg(-1, 12000)
    with pytest.raises(ValidationError):
        bp_share_cents(10000, 10001)


def test_adjustment_from_index_reports_cap() -> None:
    adj = adjustment_from_index(12000, 10000, 11500, cap_bp=1000)
    assert adj.raw_movement_bp == 1500
    assert adj.applied_movement_bp == 1000
    assert adj.adjusted_cents_per_tonne == 13200
    assert adj.change_cents_per_tonne == 1200
    assert adj.capped is True
    free = adjustment_from_index(12000, 10000, 10500)
    assert free.raw_movement_bp == 500
    assert free.adjusted_cents_per_tonne == 12600
    assert free.capped is False


def test_weighted_and_compound_exact() -> None:
    assert weighted_price_cents_per_tonne([(12000, 12000), (6000, 15000)]) == 13000
    assert weighted_price_cents_per_tonne([(1, 10001), (2, 10002)]) == 10002
    assert weighted_price_cents_per_tonne([(5000, 9000)]) == 9000
    with pytest.raises(ValidationError):
        weighted_price_cents_per_tonne([(0, 9000)])
    assert compound_movement_bp([1000, 1000]) == 2100
    assert compound_movement_bp([1000, -1000]) == -100
    assert compound_movement_bp([]) == 0
    assert compound_movement_bp([-5000]) == -5000
    with pytest.raises(ValidationError):
        compound_movement_bp([-10000])


def test_rebate_tier_boundaries() -> None:
    assert rebate_rate_bp(0) == 0
    assert rebate_rate_bp(49_999) == 0
    assert rebate_rate_bp(50_000) == 100
    assert rebate_rate_bp(99_999) == 100
    assert rebate_rate_bp(100_000) == 200
    assert rebate_rate_bp(249_999) == 200
    assert rebate_rate_bp(250_000) == 350
    assert rebate_rate_bp(10_000_000) == 350
    assert rebate_cents(744_000, 62_000) == 7_440
    assert rebate_cents(158_400, 12_000) == 0
    assert next_tier_gap_kg(0) == 50_000
    assert next_tier_gap_kg(49_999) == 1
    assert next_tier_gap_kg(50_000) == 50_000
    assert next_tier_gap_kg(250_000) is None
    with pytest.raises(ValidationError):
        rebate_rate_bp(-1)


def test_validate_tiers_rejects_bad_tables() -> None:
    good = (RebateTier(0, 0), RebateTier(10_000, 50))
    assert validate_tiers(good) == good
    assert rebate_rate_bp(10_000, good) == 50
    with pytest.raises(ValidationError):
        validate_tiers(())
    with pytest.raises(ValidationError):
        validate_tiers((RebateTier(10_000, 50), RebateTier(10_000, 60)))
    with pytest.raises(ValidationError):
        validate_tiers((RebateTier(10_000, 50), RebateTier(5_000, 60)))
    with pytest.raises(ValidationError):
        validate_tiers((RebateTier(0, 10_001),))
    with pytest.raises(ValidationError):
        validate_tiers((RebateTier(-1, 0),))


def test_deduction_and_net_exact() -> None:
    assert deduction_cents(158_400, rate_bp=250, flat_cents=600) == 4_560
    assert deduction_cents(158_400) == 0
    assert deduction_cents(0, flat_cents=250) == 250
    assert settlement_net_cents(744_000, 10_000, 7_440) == 726_560
    assert settlement_net_cents(100, 60, 40) == 0
    with pytest.raises(ConflictError):
        settlement_net_cents(100, 60, 50)
    with pytest.raises(ValidationError):
        settlement_net_cents(100, -1, 0)
    with pytest.raises(ValidationError):
        deduction_cents(100, flat_cents=-1)


def test_settlement_totals_exact() -> None:
    totals = settlement_totals(
        [ShipmentLine(kg=62_000, cents_per_tonne=12_000)], deductions_cents=10_000
    )
    assert totals.total_kg == 62_000
    assert totals.gross_cents == 744_000
    assert totals.deductions_cents == 10_000
    assert totals.rebate_rate_bp == 100
    assert totals.rebate_cents == 7_440
    assert totals.net_cents == 726_560
    multi = settlement_totals(
        [ShipmentLine(12_000, 13_200), ShipmentLine(6_000, 15_000)],
        deductions_cents=400,
    )
    assert multi.total_kg == 18_000
    assert multi.gross_cents == 248_400
    assert multi.rebate_cents == 0
    assert multi.net_cents == 248_000
    assert ShipmentLine(12_000, 13_200).gross_cents == 158_400
    with pytest.raises(ValidationError):
        settlement_totals([])
    with pytest.raises(ConflictError):
        settlement_totals([ShipmentLine(1_000, 100)], deductions_cents=101)


@pytest.fixture()
def cregistry(store: Store) -> SpecRegistry:
    registry = build_registry()
    register_commercial(registry)
    store.migrate(COMMERCIAL_MIGRATIONS)
    return registry


def seed_shipments(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    material = create_record(
        store, registry, "material", {"code": "PET", "name": "PET", "category": "plastic"}
    )
    party = create_record(
        store, registry, "party", {"code": "BUYER1", "name": "Repro", "kind": "buyer"}
    )
    ids = {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "party_id": int(str(party["id"])),
    }
    plan = (
        ("SHIP1", 40_000, "2026-12-05", True),
        ("SHIP2", 22_000, "2026-12-20", True),
        ("SHIP3", 9_999, "2026-12-21", False),
        ("SHIP4", 5_000, "2026-11-30", True),
    )
    for code, kg, shipped_on, delivered in plan:
        shipment = create_record(
            store,
            registry,
            "shipment",
            {
                "code": code,
                "facility_id": ids["facility_id"],
                "party_id": ids["party_id"],
                "material_id": ids["material_id"],
                "total_kg": kg,
                "shipped_on": shipped_on,
            },
        )
        sid = int(str(shipment["id"]))
        transition_record(store, registry, "shipment", sid, "confirmed")
        transition_record(store, registry, "shipment", sid, "dispatched")
        if delivered:
            transition_record(store, registry, "shipment", sid, "delivered")
    return ids


def test_build_settlement_from_delivered_only(store: Store, cregistry: SpecRegistry) -> None:
    ids = seed_shipments(store, cregistry)
    kg, count = delivered_kg(
        store,
        party_id=ids["party_id"],
        material_id=ids["material_id"],
        period_start="2026-12-01",
        period_end="2026-12-31",
    )
    assert (kg, count) == (62_000, 2)
    record = build_settlement(
        store,
        cregistry,
        code="SET-2026-12",
        party_id=ids["party_id"],
        material_id=ids["material_id"],
        period_start="2026-12-01",
        period_end="2026-12-31",
        base_cents_per_tonne=12_000,
        movement_bp=2000,
        cap_bp=1000,
        deduction_rate_bp=250,
        deduction_flat_cents=540,
    )
    assert record["price_cents_per_tonne"] == 13_200
    assert record["total_kg"] == 62_000
    assert record["gross_cents"] == 818_400
    assert record["deductions_cents"] == 21_000
    assert record["rebate_rate_bp"] == 100
    assert record["rebate_cents"] == 8_184
    assert record["net_cents"] == 789_216
    assert record["shipment_count"] == 2
    assert record["status"] == "draft"
    audits = store.query(
        "SELECT action FROM audit_log WHERE entity = 'settlement' AND record_id = ?",
        (record["id"],),
    )
    assert [row["action"] for row in audits] == ["create"]
    with pytest.raises(ConflictError):
        build_settlement(
            store,
            cregistry,
            code="SET-EMPTY",
            party_id=ids["party_id"],
            material_id=ids["material_id"],
            period_start="2027-02-01",
            period_end="2027-02-28",
            base_cents_per_tonne=12_000,
        )
    with pytest.raises(ValidationError):
        delivered_kg(
            store,
            party_id=ids["party_id"],
            material_id=ids["material_id"],
            period_start="2026-12-31",
            period_end="2026-12-01",
        )
