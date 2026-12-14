from __future__ import annotations

from pathlib import Path

import pytest

from ecosemantic.conformance.storage import PackageConformance, StorageConformance
from ecosemantic.model.entities import Actor, ProductSystem
from ecosemantic.ports.storage import StoragePort
from tests.memory_storage import MemoryStorage

AGENT = Actor(kind="agent", id="claude")


class TestMemoryStorage(StorageConformance):
    @pytest.fixture
    def storage(self) -> MemoryStorage:
        return MemoryStorage()

    def test_satisfies_the_port(self, storage: MemoryStorage) -> None:
        assert isinstance(storage, StoragePort)


class TestMemoryPackages(PackageConformance):
    @pytest.fixture
    def storage(self) -> MemoryStorage:
        return MemoryStorage()

    @pytest.fixture
    def other_storage(self) -> MemoryStorage:
        return MemoryStorage()


async def test_memory_storage_exports_the_package_it_holds(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    storage = MemoryStorage()
    await storage.put_product_system(product_system, AGENT, "created")
    zipped = tmp_path / "p.zip"
    await storage.export_package(product_system.id, zipped)
    assert zipped.is_file()
    assert await MemoryStorage().restore_package(zipped) == "added"
