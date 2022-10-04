from pathlib import Path

import pytest

from sortmark.app import open_store
from sortmark.errors import ValidationError
from sortmark.records import create_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transfer import (
    backup_database,
    export_data,
    import_data,
    read_import,
    write_export,
)


def seed(store: Store, registry: SpecRegistry) -> None:
    create_record(store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"})


def test_export_import_round_trip(store: Store, registry: SpecRegistry, tmp_path: Path) -> None:
    seed(store, registry)
    path = tmp_path / "export.json"
    size = write_export(store, registry, path)
    assert size > 0
    other = open_store(tmp_path / "other.db")
    counts = read_import(other, registry, path)
    assert counts["facilities"] == 1
    rows = list_records(other, registry, "facility")
    assert rows[0]["code"] == "MRF1"
    other.close()


def test_import_rejects_bad_payload(store: Store, registry: SpecRegistry) -> None:
    with pytest.raises(ValidationError):
        import_data(store, registry, {"format": "nope", "tables": {}})
    with pytest.raises(ValidationError, match="unknown table"):
        import_data(
            store,
            registry,
            {"format": "sortmark-export-1", "tables": {"secrets": []}},
        )


def test_export_shape(store: Store, registry: SpecRegistry) -> None:
    seed(store, registry)
    payload = export_data(store, registry)
    assert payload["format"] == "sortmark-export-1"
    tables = payload["tables"]
    assert isinstance(tables, dict)
    assert tables["facilities"][0]["city"] == "Leeds"


def test_backup_creates_file(store: Store, registry: SpecRegistry, tmp_path: Path) -> None:
    seed(store, registry)
    target = tmp_path / "backup.db"
    size = backup_database(store, target)
    assert size > 0
    restored = Store(target)
    assert restored.scalar("SELECT code FROM facilities") == "MRF1"
    restored.close()
    with pytest.raises(ValidationError, match="already exists"):
        backup_database(store, target)
