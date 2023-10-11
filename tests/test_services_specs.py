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


def test_migration_versions_are_39_to_41() -> None:
    assert [version for version, _ in SERVICE_MIGRATIONS] == [39, 40, 41]


def test_spec_names_and_tables() -> None:
    assert [spec.name for spec in SERVICE_SPECS] == [
        "service-schedule",
        "service-visit",
        "security-patrol",
        "site-key",
        "key-loan",
        "uniform-item",
        "uniform-issue",
        "facility-inspection",
    ]
    assert [spec.table for spec in SERVICE_SPECS] == [
        "service_schedules",
        "service_visits",
        "security_patrols",
        "site_keys",
        "key_loans",
        "uniform_items",
        "uniform_issues",
        "facility_inspections",
    ]


def test_registry_registers_services_once(registry: SpecRegistry) -> None:
    names = registry.names()
    for spec in SERVICE_SPECS:
        assert names.count(spec.name) == 1


def test_tables_created(store: Store) -> None:
    tables = store.table_names()
    for spec in SERVICE_SPECS:
        assert spec.table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_schedule_defaults_and_code_lookup(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = create_record(
        store,
        registry,
        "service-schedule",
        {
            "code": "pest-monthly",
            "facility_id": ids["facility_id"],
            "area": "bale store",
            "starts_on": "2027-01-01",
            "next_due_on": "2027-01-01",
        },
    )
    assert schedule["code"] == "PEST-MONTHLY"
    assert schedule["kind"] == "cleaning"
    assert schedule["party_id"] is None
    assert schedule["frequency_days"] == 7
    assert schedule["ends_on"] == ""
    assert schedule["status"] == "active"
    found = get_by_code(store, registry, "service-schedule", "PEST-MONTHLY")
    assert found["id"] == schedule["id"]


def test_schedule_rejects_bad_kind_and_frequency(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    base = {
        "code": "BAD1",
        "facility_id": ids["facility_id"],
        "area": "yard",
        "starts_on": "2027-01-01",
        "next_due_on": "2027-01-01",
    }
    with pytest.raises(ValidationError):
        create_record(store, registry, "service-schedule", {**base, "kind": "gardening"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "service-schedule", {**base, "frequency_days": 0})
    with pytest.raises(ValidationError):
        create_record(store, registry, "service-schedule", {**base, "credit_rate_bp": 10001})
    with pytest.raises(ValidationError):
        create_record(store, registry, "service-schedule", {**base, "facility_id": 9999})
    assert list_records(store, registry, "service-schedule") == []


def seed_visit(
    store: Store, registry: SpecRegistry, schedule_id: int, code: str = "CLN-20270104"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "service-visit",
        {
            "code": code,
            "schedule_id": schedule_id,
            "due_on": "2027-01-04",
            "tasks_total": 12,
        },
    )


def test_visit_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    visit = seed_visit(store, registry, row_int(schedule, "id"))
    assert visit["status"] == "scheduled"
    assert visit["visited_on"] == ""
    assert visit["tasks_done"] == 0
    assert visit["score_bp"] == 0
    assert visit["credit_cents"] == 0
    missed = transition_record(store, registry, "service-visit", row_int(visit, "id"), "missed")
    assert missed["status"] == "missed"
    waived = transition_record(store, registry, "service-visit", row_int(visit, "id"), "waived")
    assert waived["status"] == "waived"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "service-visit", row_int(visit, "id"), "completed")


def test_status_changes_only_via_transition(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    schedule = seed_schedule(store, registry, ids)
    with pytest.raises(TransitionError):
        update_record(
            store,
            registry,
            "service-schedule",
            row_int(schedule, "id"),
            {"status": "paused"},
        )
    paused = transition_record(
        store, registry, "service-schedule", row_int(schedule, "id"), "paused"
    )
    assert paused["status"] == "paused"
    ended = transition_record(
        store, registry, "service-schedule", row_int(schedule, "id"), "ended"
    )
    assert ended["status"] == "ended"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "service-schedule", row_int(schedule, "id"), "active")


def test_patrol_key_and_loan_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    patrol = create_record(
        store,
        registry,
        "security-patrol",
        {
            "code": "PAT1",
            "facility_id": ids["facility_id"],
            "party_id": ids["party_id"],
            "route": "perimeter",
            "patrolled_on": "2027-01-04",
            "checkpoints_total": 14,
        },
    )
    assert patrol["status"] == "planned"
    assert patrol["checkpoints_hit"] == 0
    key = create_record(
        store,
        registry,
        "site-key",
        {
            "code": "KEY-GATE",
            "facility_id": ids["facility_id"],
            "label": "main gate",
            "copies_total": 3,
        },
    )
    assert key["copies_out"] == 0
    assert key["status"] == "active"
    loan = create_record(
        store,
        registry,
        "key-loan",
        {
            "code": "LOAN1",
            "key_id": row_int(key, "id"),
            "holder_name": "A. Driver",
            "loaned_on": "2027-01-04",
            "due_back_on": "2027-01-05",
        },
    )
    assert loan["status"] == "out"
    assert loan["party_id"] is None
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "key-loan",
            {
                "code": "LOAN2",
                "key_id": 9999,
                "holder_name": "Nobody",
                "loaned_on": "2027-01-04",
                "due_back_on": "2027-01-05",
            },
        )


def seed_uniform_item(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "UNI-HIVIS-M"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "uniform-item",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "garment": "hi-vis vest",
            "size": "M",
            "stock_on_hand": 20,
            "reorder_level": 5,
            "unit_cost_cents": 1250,
        },
    )


def test_uniform_and_inspection_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    item = seed_uniform_item(store, registry, ids)
    assert item["status"] == "active"
    issue = create_record(
        store,
        registry,
        "uniform-issue",
        {
            "code": "ISS1",
            "item_id": row_int(item, "id"),
            "holder_name": "J. Picker",
            "quantity": 2,
            "issued_on": "2027-01-04",
        },
    )
    assert issue["status"] == "issued"
    assert issue["returned_quantity"] == 0
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "uniform-issue",
            {
                "code": "ISS2",
                "item_id": row_int(item, "id"),
                "holder_name": "J. Picker",
                "quantity": 0,
                "issued_on": "2027-01-04",
            },
        )
    schedule = seed_schedule(store, registry, ids)
    inspection = create_record(
        store,
        registry,
        "facility-inspection",
        {
            "code": "INSP1",
            "facility_id": ids["facility_id"],
            "schedule_id": row_int(schedule, "id"),
            "area": "sorting hall",
            "inspected_on": "2027-01-10",
            "checks_total": 40,
        },
    )
    assert inspection["status"] == "planned"
    assert inspection["party_id"] is None
    assert inspection["score_bp"] == 0
    cancelled = transition_record(
        store, registry, "facility-inspection", row_int(inspection, "id"), "cancelled"
    )
    assert cancelled["status"] == "cancelled"
    with pytest.raises(TransitionError):
        transition_record(
            store, registry, "facility-inspection", row_int(inspection, "id"), "completed"
        )


def test_duplicate_code_conflicts(store: Store, registry: SpecRegistry) -> None:
    from sortmark.errors import ConflictError

    ids = seed_base(store, registry)
    seed_schedule(store, registry, ids)
    with pytest.raises(ConflictError):
        seed_schedule(store, registry, ids)
    assert len(list_records(store, registry, "service-schedule")) == 1
