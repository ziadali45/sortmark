"""CLI domain commands for people, environment and commercial areas."""

import json
from pathlib import Path

import pytest

from sortmark.cli import main


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> object:
    assert main(["--db", str(db), *argv]) == 0
    return json.loads(capsys.readouterr().out)


def seed_plant(capsys: pytest.CaptureFixture[str], db: Path) -> None:
    invoke(capsys, db, "init")
    invoke(
        capsys,
        db,
        "facility",
        "add",
        "--code",
        "MRF1",
        "--name",
        "North Plant",
        "--city",
        "Leeds",
    )


def test_assign_role_and_authorize_via_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "plant.db"
    seed_plant(capsys, db)
    role = invoke(
        capsys,
        db,
        "role",
        "add",
        "--code",
        "GATE",
        "--name",
        "Gate keeper",
        "--permissions",
        "gate.issue,report.view",
    )
    assert isinstance(role, dict)
    assert role["permissions"] == "gate.issue,report.view"
    user = invoke(
        capsys,
        db,
        "user",
        "add",
        "--code",
        "ADA",
        "--name",
        "Ada Lovelace",
        "--email",
        "ada@example.com",
        "--facility-id",
        "1",
    )
    assert isinstance(user, dict)
    assert user["status"] == "invited"
    invoke(capsys, db, "user", "transition", "1", "active")
    denied = invoke(capsys, db, "authorize", "--user-id", "1", "--permission", "gate.issue")
    assert denied == {"user_id": 1, "permission": "gate.issue", "allowed": False}
    assigned = invoke(
        capsys,
        db,
        "assign-role",
        "--user-id",
        "1",
        "--role-id",
        "1",
        "--on",
        "2026-12-25",
    )
    assert isinstance(assigned, dict)
    assert assigned["user_id"] == 1
    assert assigned["role_id"] == 1
    assert assigned["assigned_on"] == "2026-12-25"
    assert assigned["revoked_on"] == ""
    allowed = invoke(capsys, db, "authorize", "--user-id", "1", "--permission", "gate.issue")
    assert allowed == {"user_id": 1, "permission": "gate.issue", "allowed": True}
    headcount = invoke(capsys, db, "headcount")
    assert isinstance(headcount, dict)
    rows = headcount["rows"]
    assert isinstance(rows, list)
    assert rows[0]["role_code"] == "GATE"
    assert rows[0]["assigned_users"] == 1
    assert rows[0]["active_users"] == 1
    invoke(
        capsys,
        db,
        "revoke-role",
        "--user-id",
        "1",
        "--role-id",
        "1",
        "--on",
        "2026-12-26",
    )
    denied_again = invoke(capsys, db, "authorize", "--user-id", "1", "--permission", "gate.issue")
    assert denied_again == {"user_id": 1, "permission": "gate.issue", "allowed": False}


def test_report_commands_on_empty_plant(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    seed_plant(capsys, db)
    assert invoke(capsys, db, "expire-passes", "--on", "2026-12-25") == {"expired": []}
    assert invoke(capsys, db, "overdue-passes", "--on", "2026-12-25") == {"passes": []}
    visitors = invoke(capsys, db, "overdue-visitors", "--now", "2026-12-25T18:00:00")
    assert visitors == {"visitors": []}
    assert invoke(capsys, db, "diversion") == {"rows": []}
    assert invoke(capsys, db, "permit-due", "--on", "2026-12-25") == {"conditions": []}
    assert invoke(capsys, db, "settlements-report") == {"rows": []}
    ageing = invoke(capsys, db, "receivables-ageing", "--as-of", "2026-12-25")
    assert isinstance(ageing, dict)
    assert sum(ageing.values()) == 0
    assert set(ageing) == {"current", "1_30", "31_60", "61_90", "over_90", "total"}
