"""Regression tests for verified interim-grade findings."""

import json
import logging
from pathlib import Path

import pytest

from sortmark.app import build_registry
from sortmark.cli import main
from sortmark.errors import IntegrityError, TransitionError, ValidationError
from sortmark.lab_reports import _turnaround
from sortmark.records import create_record
from sortmark.reports import status_counts
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transfer import import_data
from sortmark.transitions import transition_record, update_record


def test_status_counts_rejects_unknown_table_with_typed_error(store: Store) -> None:
    with pytest.raises(ValidationError, match="unknown status table"):
        status_counts(store, "users; DROP TABLE users")
    with pytest.raises(ValidationError, match="unknown status table"):
        status_counts(store, "audit_log")


def test_turnaround_rejects_non_allowlisted_column(store: Store) -> None:
    with pytest.raises(ValidationError, match="unknown turnaround column"):
        _turnaround(store, "material_id; DROP TABLE lab_samples")
    assert _turnaround(store, "material_id") == []
    assert _turnaround(store, "facility_id") == []


def test_status_counts_covers_new_domain_tables(store: Store) -> None:
    assert status_counts(store, "settlements") == []
    assert status_counts(store, "gate_passes") == []
    assert status_counts(store, "residue_loads") == []


def test_status_counts_registry_covers_all_status_tables(
    store: Store, registry: SpecRegistry
) -> None:
    # Tables outside the static core set work via the registry.
    assert status_counts(store, "plastic_bales", registry) == []
    assert status_counts(store, "paper_bales", registry) == []
    assert status_counts(store, "device_intakes", registry) == []
    with pytest.raises(ValidationError, match="unknown status table"):
        status_counts(store, "audit_log", registry)


def test_update_cannot_bypass_status_machine(store: Store, registry: SpecRegistry) -> None:
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North", "city": "Leeds"},
    )
    facility_id = int(str(facility["id"]))
    with pytest.raises(TransitionError, match="via transition"):
        update_record(store, registry, "facility", facility_id, {"status": "closed"})
    renamed = update_record(store, registry, "facility", facility_id, {"name": "North 2"})
    assert renamed["name"] == "North 2"
    assert renamed["status"] == "active"
    closed = transition_record(store, registry, "facility", facility_id, "closed")
    assert closed["status"] == "closed"
    assert build_registry().names()[0] == "facility"


def test_import_rejects_caller_supplied_columns(store: Store, registry: SpecRegistry) -> None:
    payload: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {
                    "id": 1,
                    "code": "MRF1",
                    "name": "North",
                    "city": "Leeds",
                    "status": "active",
                    "evil_column": "x",
                }
            ]
        },
    }
    with pytest.raises(ValidationError, match="unknown column"):
        import_data(store, registry, payload)


def test_import_runs_field_validators(store: Store, registry: SpecRegistry) -> None:
    payload: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {
                    "id": 1,
                    "code": "not a code!",
                    "name": "North",
                    "city": "Leeds",
                    "status": "active",
                }
            ]
        },
    }
    with pytest.raises(ValidationError, match="code must match"):
        import_data(store, registry, payload)
    good: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {
                    "id": 7,
                    "code": "mrf7",
                    "name": " South ",
                    "city": "Hull",
                    "permit_ref": "",
                    "status": "active",
                    "created_at": "2026-12-25 10:00:00",
                }
            ]
        },
    }
    assert import_data(store, registry, good) == {"facilities": 1}
    row = store.query_one("SELECT code, name FROM facilities WHERE id = 7")
    assert row == {"code": "MRF7", "name": "South"}


def test_import_rejects_unvalidated_created_at(store: Store, registry: SpecRegistry) -> None:
    payload: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {
                    "id": 3,
                    "code": "MRF3",
                    "name": "East",
                    "city": "York",
                    "status": "active",
                    "created_at": "yesterday-ish",
                }
            ]
        },
    }
    with pytest.raises(ValidationError, match="created_at"):
        import_data(store, registry, payload)
    assert store.query("SELECT id FROM facilities") == []


def test_import_fk_violation_rolls_back(store: Store, registry: SpecRegistry) -> None:
    create_record(store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"})
    payload: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {"id": 2, "code": "MRF2", "name": "South", "city": "Hull", "status": "active"}
            ],
            "sorting_lines": [
                {
                    "id": 1,
                    "code": "L1",
                    "facility_id": 999,
                    "name": "Line 1",
                    "capacity_kg_per_hour": 500,
                    "status": "running",
                }
            ],
        },
    }
    with pytest.raises(IntegrityError, match="foreign key"):
        import_data(store, registry, payload)
    # The whole import rolled back: original facility intact, no line.
    assert store.query("SELECT code FROM facilities ORDER BY id") == [{"code": "MRF1"}]
    assert store.query("SELECT id FROM sorting_lines") == []
    assert store.foreign_key_violations() == []


def test_cli_actor_reaches_audit_and_errors_are_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    db = tmp_path / "plant.db"
    argv = ["--db", str(db), "--actor", "ada"]
    assert main([*argv, "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                *argv,
                "facility",
                "add",
                "--code",
                "MRF1",
                "--name",
                "North",
                "--city",
                "Leeds",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert json.loads(captured.out)["code"] == "MRF1"
    log_events = [json.loads(record.getMessage()) for record in caplog.records]
    completed = [event for event in log_events if event["event"] == "command_completed"]
    assert completed[-1]["command"] == "facility"
    assert completed[-1]["actor"] == "ada"
    assert completed[-1]["level"] == "info"
    assert main([*argv, "audit"]) == 0
    audit = json.loads(capsys.readouterr().out)
    actors = {event["actor"] for event in audit["events"]}
    assert actors == {"ada"}
    assert main([*argv, "status-counts", "nope"]) == 1
    err_lines = capsys.readouterr().err.splitlines()
    payload = json.loads(err_lines[-1])
    assert payload["error"] == "validation_error"
    assert "unknown status table" in payload["message"]


def test_as_user_enforces_role_permissions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "plant.db"
    base = ["--db", str(db)]
    assert main([*base, "init"]) == 0
    assert (
        main([*base, "facility", "add", "--code", "MRF1", "--name", "North", "--city", "Leeds"])
        == 0
    )
    assert (
        main(
            [
                *base,
                "role",
                "add",
                "--code",
                "GATE",
                "--name",
                "Gate keeper",
                "--permissions",
                "gate.issue,report.view",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *base,
                "user",
                "add",
                "--code",
                "ADA",
                "--name",
                "Ada",
                "--email",
                "ada@example.com",
                "--facility-id",
                "1",
            ]
        )
        == 0
    )
    assert main([*base, "user", "transition", "1", "active"]) == 0
    assert (
        main([*base, "assign-role", "--user-id", "1", "--role-id", "1", "--on", "2026-12-25"]) == 0
    )
    assert (
        main(
            [
                *base,
                "gate-pass",
                "add",
                "--code",
                "GP1",
                "--facility-id",
                "1",
                "--holder-name",
                "Sam",
                "--purpose",
                "delivery",
                "--valid-from",
                "2026-12-26",
                "--valid-to",
                "2026-12-27",
            ]
        )
        == 0
    )
    capsys.readouterr()
    as_user = [*base, "--as-user", "1"]
    assert main([*as_user, "issue-gate-pass", "--pass-id", "1", "--on", "2026-12-26"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "issued"
    assert main([*as_user, "health"]) == 0
    capsys.readouterr()
    denied = main(
        [*as_user, "facility", "add", "--code", "MRF2", "--name", "South", "--city", "Hull"]
    )
    assert denied == 1
    payload = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert payload == {
        "error": "not_authorized",
        "message": "user 1 lacks permission record.write",
    }
    assert main([*as_user, "facility", "list"]) == 1
    capsys.readouterr()
    assert main([*base, "--as-user", "999", "health"]) == 1
    capsys.readouterr()


def test_env_defaults_for_db_and_actor(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = tmp_path / "env.db"
    monkeypatch.setenv("SORTMARK_DB", str(db))
    monkeypatch.setenv("SORTMARK_ACTOR", "env-actor")
    assert main(["init"]) == 0
    capsys.readouterr()
    assert main(["facility", "add", "--code", "MRF1", "--name", "North", "--city", "Leeds"]) == 0
    capsys.readouterr()
    assert main(["audit"]) == 0
    audit = json.loads(capsys.readouterr().out)
    assert {event["actor"] for event in audit["events"]} == {"env-actor"}
    assert db.exists()
