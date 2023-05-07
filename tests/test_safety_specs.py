from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_safety import SAFETY_SPECS, register_safety
from sortmark.records import create_record
from sortmark.schema_safety import SAFETY_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    register_safety(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "safety.db")
    opened.migrate((*all_migrations(), *SAFETY_MIGRATIONS))
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Two facilities, two users, a party, two machines, an incident."""
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    other = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF2", "name": "South Plant", "city": "Hull"},
    )
    facility_id = int(str(facility["id"]))
    user = create_record(
        store,
        registry,
        "user",
        {
            "code": "OP1",
            "name": "Omar Operator",
            "email": "omar@example.com",
            "facility_id": facility_id,
        },
    )
    transition_record(store, registry, "user", int(str(user["id"])), "active")
    assessor = create_record(
        store,
        registry,
        "user",
        {
            "code": "SAFE1",
            "name": "Sara Safety",
            "email": "sara@example.com",
            "facility_id": facility_id,
        },
    )
    transition_record(store, registry, "user", int(str(assessor["id"])), "active")
    party = create_record(
        store,
        registry,
        "party",
        {"code": "CONT1", "name": "FixIt Contractors", "kind": "supplier"},
    )
    equipment = create_record(
        store,
        registry,
        "equipment",
        {
            "code": "BALER1",
            "facility_id": facility_id,
            "name": "Main baler",
            "kind": "baler",
            "installed_on": "2024-03-01",
        },
    )
    other_equipment = create_record(
        store,
        registry,
        "equipment",
        {
            "code": "SHRED1",
            "facility_id": int(str(other["id"])),
            "name": "South shredder",
            "kind": "shredder",
            "installed_on": "2024-06-15",
        },
    )
    incident = create_record(
        store,
        registry,
        "incident",
        {
            "code": "INC1",
            "facility_id": facility_id,
            "title": "Bale wire snap",
            "severity": "major",
            "reported_on": "2026-12-20",
        },
    )
    return {
        "facility_id": facility_id,
        "other_facility_id": int(str(other["id"])),
        "user_id": int(str(user["id"])),
        "assessor_id": int(str(assessor["id"])),
        "party_id": int(str(party["id"])),
        "equipment_id": int(str(equipment["id"])),
        "other_equipment_id": int(str(other_equipment["id"])),
        "incident_id": int(str(incident["id"])),
    }


def test_safety_specs_register_nine_entities(registry: SpecRegistry) -> None:
    names = tuple(spec.name for spec in SAFETY_SPECS)
    assert names == (
        "safety-permit",
        "incident-action",
        "risk-assessment",
        "hazard",
        "ppe-issue",
        "lockout-tagout",
        "safety-inspection",
        "safety-drill",
        "safety-training",
    )
    for spec in SAFETY_SPECS:
        assert registry.get(spec.name) is spec
        assert spec.status_field == "status"
        assert spec.code_field == "code"
    tables = tuple(spec.table for spec in SAFETY_SPECS)
    assert tables == (
        "safety_permits",
        "incident_actions",
        "risk_assessments",
        "hazards",
        "ppe_issues",
        "lockout_tagouts",
        "safety_inspections",
        "safety_drills",
        "safety_trainings",
    )


def test_safety_migrations_own_versions_24_to_26(store: Store) -> None:
    assert tuple(version for version, _ in SAFETY_MIGRATIONS) == (24, 25, 26)
    applied = store.applied_migrations()
    assert applied[-3:] == [24, 25, 26]
    tables = store.table_names()
    for table in (
        "safety_permits",
        "incident_actions",
        "risk_assessments",
        "hazards",
        "ppe_issues",
        "lockout_tagouts",
        "safety_inspections",
        "safety_drills",
        "safety_trainings",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []
    # Re-running migrations is a no-op.
    assert store.migrate((*all_migrations(), *SAFETY_MIGRATIONS)) == []
