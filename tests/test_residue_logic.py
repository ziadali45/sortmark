import pytest

from sortmark.app import build_registry
from sortmark.domain_env import register_env
from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record
from sortmark.residue import (
    accept_residue_load,
    dispatch_residue_load,
    disposal_cost,
    disposal_cost_cents,
    diversion_from_residue_bp,
    diversion_rate_bp,
    plan_residue_load,
    reject_residue_load,
    residue_net_kg,
    residue_share_bp,
    site_day_kg,
    weight_charge_cents,
)
from sortmark.schema_env import ENV_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def env_registry(store: Store) -> SpecRegistry:
    registry = build_registry()
    register_env(registry)
    store.migrate(ENV_MIGRATIONS)
    return registry


def seed(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    operator = create_record(
        store, registry, "party", {"code": "TIPCO", "name": "Tip Co", "kind": "supplier"}
    )
    site = create_record(
        store,
        registry,
        "disposal-site",
        {
            "code": "LANDFILL1",
            "name": "East Landfill",
            "kind": "landfill",
            "party_id": int(str(operator["id"])),
            "rate_cents_per_tonne": 8500,
            "gate_fee_cents": 2500,
            "tax_bp": 2000,
            "capacity_kg_per_day": 25000,
        },
    )
    return {
        "facility_id": int(str(facility["id"])),
        "operator_id": int(str(operator["id"])),
        "site_id": int(str(site["id"])),
    }


def plan(
    store: Store,
    registry: SpecRegistry,
    ids: dict[str, int],
    code: str,
    gross_kg: int,
    dispatched_on: str = "2026-12-25",
) -> dict[str, object]:
    return plan_residue_load(
        store,
        registry,
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "disposal_site_id": ids["site_id"],
            "gross_kg": gross_kg,
            "tare_kg": 14000,
            "dispatched_on": dispatched_on,
        },
    )


def test_weight_charge_exact_and_half_up() -> None:
    assert weight_charge_cents(10000, 8500) == 85000
    assert weight_charge_cents(1, 500) == 1  # half a cent rounds up
    assert weight_charge_cents(1, 499) == 0
    assert weight_charge_cents(0, 8500) == 0
    assert weight_charge_cents(333, 8500) == 2831  # 2830.5 rounds up
    with pytest.raises(ValidationError):
        weight_charge_cents(-1, 8500)
    with pytest.raises(ValidationError):
        weight_charge_cents(100, -5)


def test_disposal_cost_breakdown_exact() -> None:
    cost = disposal_cost(10000, rate_cents_per_tonne=8500, gate_fee_cents=2500, tax_bp=2000)
    assert cost.weight_cents == 85000
    assert cost.gate_fee_cents == 2500
    assert cost.tax_cents == 17500  # 20% of 87500
    assert cost.total_cents == 105000
    assert (
        disposal_cost_cents(10000, rate_cents_per_tonne=8500, gate_fee_cents=2500, tax_bp=2000)
        == 105000
    )


def test_disposal_cost_tax_half_up_and_zero() -> None:
    # Subtotal 1 cent at 50% tax: 0.5 cent rounds up to 1.
    cost = disposal_cost(0, rate_cents_per_tonne=0, gate_fee_cents=1, tax_bp=5000)
    assert cost.tax_cents == 1
    assert cost.total_cents == 2
    free = disposal_cost(5000, rate_cents_per_tonne=0, gate_fee_cents=0, tax_bp=0)
    assert free.total_cents == 0
    with pytest.raises(ValidationError):
        disposal_cost(100, rate_cents_per_tonne=1, gate_fee_cents=0, tax_bp=10001)
    with pytest.raises(ValidationError):
        disposal_cost(100, rate_cents_per_tonne=1, gate_fee_cents=-1, tax_bp=0)


def test_diversion_rate_bp_exact_floor() -> None:
    assert diversion_rate_bp(7500, 10000) == 7500
    assert diversion_rate_bp(10000, 10000) == 10000
    assert diversion_rate_bp(0, 10000) == 0
    assert diversion_rate_bp(1, 3) == 3333  # floored, never overstates
    assert diversion_rate_bp(2, 3) == 6666
    assert diversion_rate_bp(0, 0) == 0
    with pytest.raises(ValidationError):
        diversion_rate_bp(10001, 10000)
    with pytest.raises(ValidationError):
        diversion_rate_bp(-1, 10000)


def test_residue_share_and_implied_diversion() -> None:
    assert residue_share_bp(2500, 10000) == 2500
    assert residue_share_bp(1, 3) == 3333
    assert residue_share_bp(500, 0) == 0
    assert diversion_from_residue_bp(2500, 10000) == 7500
    assert diversion_from_residue_bp(10000, 10000) == 0
    assert diversion_from_residue_bp(12000, 10000) == 0  # clamped, not negative
    assert diversion_from_residue_bp(0, 0) == 0
    # Share plus diversion can lose at most the floored remainder.
    assert residue_share_bp(1, 3) + diversion_from_residue_bp(1, 3) == 9999


def test_residue_net_kg() -> None:
    assert residue_net_kg(24000, 14000) == 10000
    with pytest.raises(ValidationError):
        residue_net_kg(14000, 14000)
    with pytest.raises(ValidationError):
        residue_net_kg(13000, 14000)


def test_plan_prices_from_site_rates(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed(store, env_registry)
    load = plan(store, env_registry, ids, "RES1", 24000)
    assert load["net_kg"] == 10000
    assert load["cost_cents"] == 105000
    assert load["status"] == "planned"
    with pytest.raises(ValidationError):
        plan(store, env_registry, ids, "RES2", 14000)


def test_dispatch_accept_flow(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed(store, env_registry)
    load = plan(store, env_registry, ids, "RES1", 24000)
    load_id = int(str(load["id"]))
    dispatched = dispatch_residue_load(store, env_registry, load_id)
    assert dispatched["status"] == "dispatched"
    assert site_day_kg(store, ids["site_id"], "2026-12-25") == 10000
    with pytest.raises(ValidationError, match="before dispatched_on"):
        accept_residue_load(store, env_registry, load_id, accepted_on="2026-12-24")
    accepted = accept_residue_load(store, env_registry, load_id, accepted_on="2026-12-26")
    assert accepted["status"] == "accepted"
    assert accepted["accepted_on"] == "2026-12-26"
    assert site_day_kg(store, ids["site_id"], "2026-12-25") == 10000
    with pytest.raises(TransitionError):
        dispatch_residue_load(store, env_registry, load_id)


def test_dispatch_capacity_enforced(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed(store, env_registry)
    first = plan(store, env_registry, ids, "RES1", 34000)  # net 20000
    dispatch_residue_load(store, env_registry, int(str(first["id"])))
    second = plan(store, env_registry, ids, "RES2", 20000)  # net 6000, cap 25000
    with pytest.raises(ConflictError, match="daily capacity 25000"):
        dispatch_residue_load(store, env_registry, int(str(second["id"])))
    # A different day has its own capacity budget.
    third = plan(store, env_registry, ids, "RES3", 20000, dispatched_on="2026-12-26")
    assert dispatch_residue_load(store, env_registry, int(str(third["id"])))["status"] == (
        "dispatched"
    )
    assert site_day_kg(store, ids["site_id"], "2026-12-26") == 6000


def test_dispatch_blocked_when_site_suspended(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed(store, env_registry)
    load = plan(store, env_registry, ids, "RES1", 24000)
    transition_record(store, env_registry, "disposal-site", ids["site_id"], "suspended")
    with pytest.raises(ConflictError, match="is suspended"):
        dispatch_residue_load(store, env_registry, int(str(load["id"])))


def test_reject_then_replan(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed(store, env_registry)
    load = plan(store, env_registry, ids, "RES1", 24000)
    load_id = int(str(load["id"]))
    dispatch_residue_load(store, env_registry, load_id)
    rejected = reject_residue_load(store, env_registry, load_id)
    assert rejected["status"] == "rejected"
    assert site_day_kg(store, ids["site_id"], "2026-12-25") == 0
    replanned = transition_record(store, env_registry, "residue-load", load_id, "planned")
    assert replanned["status"] == "planned"
    assert dispatch_residue_load(store, env_registry, load_id)["status"] == "dispatched"
