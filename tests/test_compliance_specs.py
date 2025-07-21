"""Compliance specs, migrations and record behaviour."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_compliance import COMPLIANCE_SPECS, register_compliance
from sortmark.errors import ValidationError
from sortmark.records import create_record
from sortmark.schema_compliance import COMPLIANCE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def compliance_registry() -> SpecRegistry:
    registry = build_registry()
    if "accreditation" not in registry.names():
        register_compliance(registry)
    return registry


def compliance_store(path: Path) -> Store:
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in COMPLIANCE_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return compliance_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = compliance_store(tmp_path / "compliance.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "FAC-C1", "name": "Compliance Yard", "city": "Leeds"},
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    party = create_record(
        store,
        registry,
        "party",
        {"code": "PROD-1", "name": "Producer One", "kind": "buyer"},
    )
    return {
        "facility_id": int(facility["id"]),
        "material_id": int(material["id"]),
        "party_id": int(party["id"]),
    }


def seed_accreditation(store: Store, registry: SpecRegistry, facility_id: int) -> int:
    row = create_record(
        store,
        registry,
        "accreditation",
        {
            "code": "ACC-1",
            "facility_id": facility_id,
            "scheme": "packaging",
            "reference": "REG-2026-1",
            "issued_on": "2026-01-01",
            "expires_on": "2027-01-01",
            "annual_limit_kg": 100_000,
        },
    )
    return int(row["id"])


def test_compliance_specs_register_eight_entities() -> None:
    names = [spec.name for spec in COMPLIANCE_SPECS]
    assert names == [
        "accreditation",
        "evidence-note",
        "producer-return",
        "return-line",
        "regulatory-submission",
        "permit-return",
        "obligation",
        "regulator-visit",
    ]
    tables = [spec.table for spec in COMPLIANCE_SPECS]
    assert tables == [
        "accreditations",
        "evidence_notes",
        "producer_returns",
        "return_lines",
        "regulatory_submissions",
        "permit_returns",
        "obligations",
        "regulator_visits",
    ]


def test_compliance_migration_versions(store: Store) -> None:
    assert [version for version, _ in COMPLIANCE_MIGRATIONS] == [63, 64, 65]
    applied = store.applied_migrations()
    assert applied[62:65] == [63, 64, 65]
    assert applied[-1] == 104


def test_accreditation_defaults_and_choices(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    row = create_record(
        store,
        registry,
        "accreditation",
        {
            "code": "ACC-9",
            "facility_id": base["facility_id"],
            "reference": "REG-9",
            "issued_on": "2026-02-01",
            "expires_on": "2027-02-01",
        },
    )
    assert row["scheme"] == "packaging"
    assert row["annual_limit_kg"] == 0
    assert row["issued_kg"] == 0
    assert row["status"] == "active"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "accreditation",
            {
                "code": "ACC-BAD",
                "facility_id": base["facility_id"],
                "scheme": "unknown",
                "reference": "REG-X",
                "issued_on": "2026-02-01",
                "expires_on": "2027-02-01",
            },
        )


def test_evidence_return_and_line_specs(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    accreditation_id = seed_accreditation(store, registry, base["facility_id"])
    note = create_record(
        store,
        registry,
        "evidence-note",
        {
            "code": "EV-1",
            "accreditation_id": accreditation_id,
            "material_id": base["material_id"],
            "party_id": base["party_id"],
            "issued_on": "2026-03-01",
            "quantity_kg": 10_000,
            "price_cents_per_tonne": 25_000,
        },
    )
    assert note["remaining_kg"] == 0
    assert note["status"] == "issued"
    ret = create_record(
        store,
        registry,
        "producer-return",
        {
            "code": "RET-1",
            "party_id": base["party_id"],
            "period_start": "2026-01-01",
            "period_end": "2026-03-31",
        },
    )
    assert ret["declared_kg"] == 0
    assert ret["status"] == "draft"
    line = create_record(
        store,
        registry,
        "return-line",
        {
            "code": "RET-1-PET",
            "return_id": int(ret["id"]),
            "material_id": base["material_id"],
            "declared_kg": 12_000,
        },
    )
    assert line["evidenced_kg"] == 0
    assert line["shortfall_kg"] == 0


def test_submission_permit_obligation_visit_specs(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    submission = create_record(
        store,
        registry,
        "regulatory-submission",
        {
            "code": "SUB-1",
            "facility_id": base["facility_id"],
            "period": "2026-Q1",
            "due_on": "2026-04-30",
        },
    )
    assert submission["kind"] == "quarterly_return"
    assert submission["submitted_on"] == ""
    assert submission["status"] == "draft"
    permit = create_record(
        store,
        registry,
        "permit-return",
        {
            "code": "PER-1",
            "facility_id": base["facility_id"],
            "permit_ref": "EPR-1",
            "period_start": "2026-01-01",
            "period_end": "2026-03-31",
            "tonnes_kg": 500_000,
        },
    )
    assert permit["breaches"] == 0
    assert permit["status"] == "draft"
    obligation = create_record(
        store,
        registry,
        "obligation",
        {
            "code": "OBL-1",
            "party_id": base["party_id"],
            "material_id": base["material_id"],
            "obligation_kg": 50_000,
            "deadline_on": "2026-12-31",
        },
    )
    assert obligation["fulfilled_kg"] == 0
    assert obligation["status"] == "open"
    visit = create_record(
        store,
        registry,
        "regulator-visit",
        {
            "code": "VIS-1",
            "facility_id": base["facility_id"],
            "visited_on": "2026-05-01",
            "inspector": "A. Inspector",
        },
    )
    assert visit["findings"] == 0
    assert visit["major_findings"] == 0
    assert visit["status"] == "scheduled"
