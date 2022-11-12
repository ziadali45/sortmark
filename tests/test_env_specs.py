import pytest

from sortmark.app import build_registry
from sortmark.domain_env import register_env
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, list_records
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


def seed_facility_party(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    operator = create_record(
        store, registry, "party", {"code": "TIPCO", "name": "Tip Co", "kind": "supplier"}
    )
    haulier = create_record(
        store, registry, "party", {"code": "HAUL1", "name": "Haul Ltd", "kind": "haulier"}
    )
    material = create_record(
        store, registry, "material", {"code": "RESIDUE", "name": "Residue", "category": "residue"}
    )
    return {
        "facility_id": int(str(facility["id"])),
        "operator_id": int(str(operator["id"])),
        "haulier_id": int(str(haulier["id"])),
        "material_id": int(str(material["id"])),
    }


def make_site(store: Store, registry: SpecRegistry, operator_id: int) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "disposal-site",
        {
            "code": "LANDFILL1",
            "name": "East Landfill",
            "kind": "landfill",
            "party_id": operator_id,
            "city": "York",
            "rate_cents_per_tonne": 8500,
            "gate_fee_cents": 2500,
            "tax_bp": 2000,
            "capacity_kg_per_day": 60000,
            "permit_ref": "EPR-123",
        },
    )


def test_env_migrations_apply_once(store: Store) -> None:
    assert store.migrate(ENV_MIGRATIONS) == [10, 11]
    assert store.migrate(ENV_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "disposal_sites",
        "residue_loads",
        "emission_readings",
        "effluent_samples",
        "noise_readings",
        "permit_conditions",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_env_adds_six_entities(store: Store, env_registry: SpecRegistry) -> None:
    names = env_registry.names()
    for name in (
        "disposal-site",
        "residue-load",
        "emission-reading",
        "effluent-sample",
        "noise-reading",
        "permit-condition",
    ):
        assert name in names
    with pytest.raises(ValueError, match="duplicate entity spec"):
        register_env(env_registry)


def test_disposal_site_defaults_and_transitions(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_facility_party(store, env_registry)
    site = create_record(
        store,
        env_registry,
        "disposal-site",
        {
            "code": "compost1",
            "name": "Green Compost",
            "kind": "compost",
            "party_id": ids["operator_id"],
        },
    )
    assert site["code"] == "COMPOST1"
    assert site["status"] == "active"
    assert site["rate_cents_per_tonne"] == 0
    assert site["gate_fee_cents"] == 0
    assert site["tax_bp"] == 0
    assert site["capacity_kg_per_day"] == 0
    assert site["city"] == ""
    site_id = int(str(site["id"]))
    suspended = transition_record(store, env_registry, "disposal-site", site_id, "suspended")
    assert suspended["status"] == "suspended"
    reopened = transition_record(store, env_registry, "disposal-site", site_id, "active")
    assert reopened["status"] == "active"
    closed = transition_record(store, env_registry, "disposal-site", site_id, "closed")
    assert closed["status"] == "closed"
    with pytest.raises(TransitionError):
        transition_record(store, env_registry, "disposal-site", site_id, "active")


def test_disposal_site_rejects_bad_kind_and_missing_party(
    store: Store, env_registry: SpecRegistry
) -> None:
    ids = seed_facility_party(store, env_registry)
    with pytest.raises(ValidationError, match="kind must be one of"):
        create_record(
            store,
            env_registry,
            "disposal-site",
            {
                "code": "BAD1",
                "name": "Nowhere",
                "kind": "ocean",
                "party_id": ids["operator_id"],
            },
        )
    with pytest.raises(ValidationError, match="references missing party"):
        create_record(
            store,
            env_registry,
            "disposal-site",
            {"code": "BAD2", "name": "Nowhere", "kind": "landfill", "party_id": 999},
        )
    assert list_records(store, env_registry, "disposal-site") == []
