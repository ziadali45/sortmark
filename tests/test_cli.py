import json
from pathlib import Path

import pytest

from sortmark.cli import main


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> object:
    assert main(["--db", str(db), *argv]) == 0
    return json.loads(capsys.readouterr().out)


def test_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    init = invoke(capsys, db, "init")
    assert init == {"migrations": [*range(1, 69), 75, 76, 77]}
    facility = invoke(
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
    assert isinstance(facility, dict)
    created_at = facility.pop("created_at")
    assert isinstance(created_at, str)
    assert len(created_at) == 19
    assert facility == {
        "id": 1,
        "code": "MRF1",
        "name": "North Plant",
        "city": "Leeds",
        "permit_ref": "",
        "status": "active",
    }
    material = invoke(
        capsys,
        db,
        "material",
        "add",
        "--code",
        "PET",
        "--name",
        "PET bottles",
        "--category",
        "plastic",
    )
    assert material == {
        "id": 1,
        "code": "PET",
        "name": "PET bottles",
        "category": "plastic",
        "target_contamination_bp": 500,
        "reject_contamination_bp": 2500,
        "price_cents_per_tonne": 0,
        "status": "active",
    }
    party = invoke(
        capsys,
        db,
        "party",
        "add",
        "--code",
        "CITY",
        "--name",
        "City Council",
        "--kind",
        "council",
    )
    assert party == {
        "id": 1,
        "code": "CITY",
        "name": "City Council",
        "kind": "council",
        "contact_email": "",
        "status": "active",
    }
    load = invoke(
        capsys,
        db,
        "receive-load",
        "--code",
        "LOAD1",
        "--facility-id",
        "1",
        "--party-id",
        "1",
        "--material-id",
        "1",
        "--gross-kg",
        "26000",
        "--tare-kg",
        "14000",
        "--contamination-bp",
        "800",
        "--arrived-on",
        "2026-12-25",
    )
    assert load == {
        "id": 1,
        "code": "LOAD1",
        "facility_id": 1,
        "party_id": 1,
        "material_id": 1,
        "gross_kg": 26000,
        "tare_kg": 14000,
        "net_kg": 12000,
        "contamination_bp": 800,
        "arrived_on": "2026-12-25",
        "status": "accepted",
    }
    health = invoke(capsys, db, "health")
    assert isinstance(health, dict)
    assert health["status"] == "ok"
    assert health["integrity"] == "ok"
    assert health["foreign_key_violations"] == 0
    assert health["migrations_applied"] == [*range(1, 69), 75, 76, 77]
    balance = invoke(capsys, db, "mass-balance")
    assert balance == {
        "inbound": [{"material_id": 1, "kg": 12000, "loads": 1}],
        "baled": [],
        "shipped": [],
    }


def test_cli_error_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    assert main(["--db", str(db), "facility", "show", "99"]) == 1
    assert "not_found" in capsys.readouterr().err
