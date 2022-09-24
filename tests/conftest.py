from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import build_registry, open_store
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = open_store(tmp_path / "plant.db")
    yield opened
    opened.close()


@pytest.fixture()
def registry() -> SpecRegistry:
    return build_registry()
