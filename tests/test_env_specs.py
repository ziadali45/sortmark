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


def test_residue_load_lifecycle_and_refs(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_facility_party(store, env_registry)
    site = make_site(store, env_registry, ids["operator_id"])
    load = create_record(
        store,
        env_registry,
        "residue-load",
        {
            "code": "RES1",
            "facility_id": ids["facility_id"],
            "disposal_site_id": int(str(site["id"])),
            "material_id": ids["material_id"],
            "party_id": ids["haulier_id"],
            "gross_kg": 24000,
            "tare_kg": 14000,
            "dispatched_on": "2026-12-25",
        },
    )
    assert load["status"] == "planned"
    assert load["net_kg"] == 0
    assert load["cost_cents"] == 0
    assert load["accepted_on"] == ""
    load_id = int(str(load["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, env_registry, "residue-load", load_id, "accepted")
    transition_record(store, env_registry, "residue-load", load_id, "dispatched")
    rejected = transition_record(store, env_registry, "residue-load", load_id, "rejected")
    assert rejected["status"] == "rejected"
    replanned = transition_record(store, env_registry, "residue-load", load_id, "planned")
    assert replanned["status"] == "planned"
    with pytest.raises(ValidationError, match="references missing disposal-site"):
        create_record(
            store,
            env_registry,
            "residue-load",
            {
                "code": "RES2",
                "facility_id": ids["facility_id"],
                "disposal_site_id": 999,
                "gross_kg": 1000,
                "tare_kg": 500,
                "dispatched_on": "2026-12-25",
            },
        )


def test_emission_reading_defaults(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_facility_party(store, env_registry)
    reading = create_record(
        store,
        env_registry,
        "emission-reading",
        {
            "code": "EM1",
            "facility_id": ids["facility_id"],
            "parameter": "dust",
            "value_milli": 4200,
            "limit_milli": 5000,
            "source": "stack-a",
            "measured_on": "2026-12-25",
        },
    )
    assert reading["classification"] == "unclassified"
    assert reading["status"] == "recorded"
    with pytest.raises(ValidationError, match="limit_milli must be at least 1"):
        create_record(
            store,
            env_registry,
            "emission-reading",
            {
                "code": "EM2",
                "facility_id": ids["facility_id"],
                "parameter": "dust",
                "value_milli": 1,
                "limit_milli": 0,
                "measured_on": "2026-12-25",
            },
        )
    with pytest.raises(ValidationError, match="parameter must be one of"):
        create_record(
            store,
            env_registry,
            "emission-reading",
            {
                "code": "EM3",
                "facility_id": ids["facility_id"],
                "parameter": "lead",
                "value_milli": 1,
                "limit_milli": 5,
                "measured_on": "2026-12-25",
            },
        )


def test_effluent_and_noise_defaults(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_facility_party(store, env_registry)
    sample = create_record(
        store,
        env_registry,
        "effluent-sample",
        {
            "code": "EFF1",
            "facility_id": ids["facility_id"],
            "parameter": "cod",
            "value_milli": 90000,
            "limit_milli": 125000,
            "sample_point": "outfall-1",
            "sampled_on": "2026-12-25",
        },
    )
    assert sample["status"] == "recorded"
    assert sample["retest_due_on"] == ""
    noise = create_record(
        store,
        env_registry,
        "noise-reading",
        {
            "code": "NOISE1",
            "facility_id": ids["facility_id"],
            "location": "north boundary",
            "decibel_tenths": 685,
            "measured_on": "2026-12-25",
        },
    )
    assert noise["limit_tenths"] == 700
    assert noise["period"] == "day"
    assert noise["status"] == "recorded"


def test_permit_condition_cycle(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_facility_party(store, env_registry)
    condition = create_record(
        store,
        env_registry,
        "permit-condition",
        {
            "code": "PC1",
            "facility_id": ids["facility_id"],
            "title": "Quarterly stack test",
            "category": "emissions",
            "due_on": "2027-01-15",
            "frequency_days": 90,
        },
    )
    assert condition["status"] == "open"
    assert condition["last_done_on"] == ""
    condition_id = int(str(condition["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, env_registry, "permit-condition", condition_id, "overdue")
    transition_record(store, env_registry, "permit-condition", condition_id, "due")
    transition_record(store, env_registry, "permit-condition", condition_id, "overdue")
    met = transition_record(store, env_registry, "permit-condition", condition_id, "met")
    assert met["status"] == "met"
    reopened = transition_record(store, env_registry, "permit-condition", condition_id, "open")
    assert reopened["status"] == "open"
    waived = transition_record(store, env_registry, "permit-condition", condition_id, "waived")
    assert waived["status"] == "waived"
    with pytest.raises(TransitionError):
        transition_record(store, env_registry, "permit-condition", condition_id, "open")


def test_env_audit_rows_written(store: Store, env_registry: SpecRegistry) -> None:
    ids = seed_facility_party(store, env_registry)
    site = make_site(store, env_registry, ids["operator_id"])
    transition_record(
        store, env_registry, "disposal-site", int(str(site["id"])), "suspended", actor="env-test"
    )
    rows = store.query(
        "SELECT action, actor FROM audit_log WHERE entity = 'disposal-site' ORDER BY id"
    )
    assert [row["action"] for row in rows] == ["create", "transition"]
    assert rows[1]["actor"] == "env-test"
