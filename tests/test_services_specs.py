from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_services import SERVICE_SPECS, register_services
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records, row_int
from sortmark.schema_services import SERVICE_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def services_registry() -> SpecRegistry:
    """App registry plus services, exactly once either way.

    Before the slice is wired into the app the specs are absent and
    registered here; after wiring they are already present and this
    must not register them a second time.
    """
    registry = build_registry()
    if "service-schedule" not in registry.names():
        register_services(registry)
    return registry


def services_store(path: Path) -> Store:
    """Store migrated with app migrations plus 39-41, exactly once."""
    opened = Store(path)
    versions = {version for version, _ in all_migrations()}
    extra = tuple(m for m in SERVICE_MIGRATIONS if m[0] not in versions)
    opened.migrate((*all_migrations(), *extra))
    return opened


@pytest.fixture()
def registry() -> SpecRegistry:
    return services_registry()


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = services_store(tmp_path / "services.db")
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """One facility and one contractor party."""
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    contractor = create_record(
        store,
        registry,
        "party",
        {"code": "CLEANCO", "name": "CleanCo Facilities", "kind": "supplier"},
    )
    return {
        "facility_id": row_int(facility, "id"),
        "party_id": row_int(contractor, "id"),
    }


def seed_schedule(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "CLN-WEEKLY"
) -> dict[str, object]:
    """Weekly cleaning, 12 tasks, fee 45000 cents, grace 1 day."""
    return create_record(
        store,
        registry,
        "service-schedule",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "kind": "cleaning",
            "area": "sorting hall",
            "frequency_days": 7,
            "starts_on": "2027-01-04",
            "next_due_on": "2027-01-04",
            "grace_days": 1,
            "tasks_per_visit": 12,
            "visit_fee_cents": 45000,
            "credit_rate_bp": 1000,
            "credit_per_day_bp": 250,
            "late_penalty_bp_per_day": 500,
        },
    )
