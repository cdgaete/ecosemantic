from __future__ import annotations

import pytest

from ecosemantic.conformance.brand import BrandConformance
from ecosemantic.ports.brand import BrandPort
from tests.memory_brand import MemoryBrand


class TestMemoryBrand(BrandConformance):
    @pytest.fixture
    def brand(self) -> MemoryBrand:
        return MemoryBrand()

    def test_satisfies_the_port(self, brand: MemoryBrand) -> None:
        assert isinstance(brand, BrandPort)
