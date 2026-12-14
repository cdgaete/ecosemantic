from __future__ import annotations

from pathlib import Path

import pytest

from ecosemantic.backends.filesystem.brand import BRAND_DIR, BRAND_FILE, FilesystemBrand
from ecosemantic.conformance.brand import PNG, BrandConformance
from ecosemantic.errors import Unavailable
from ecosemantic.ports.brand import BrandPort


class TestFilesystemBrand(BrandConformance):
    @pytest.fixture
    def brand(self, tmp_path: Path) -> FilesystemBrand:
        return FilesystemBrand(tmp_path)

    def test_satisfies_the_port(self, brand: FilesystemBrand) -> None:
        assert isinstance(brand, BrandPort)


async def test_the_record_and_its_logo_land_under_the_brand_directory(tmp_path: Path) -> None:
    brand = FilesystemBrand(tmp_path)
    await brand.set_logo(PNG)
    assert (tmp_path / BRAND_DIR / BRAND_FILE).is_file()
    assert (tmp_path / BRAND_DIR / "logo.png").read_bytes() == PNG


async def test_a_record_whose_logo_file_is_gone_is_unavailable(tmp_path: Path) -> None:
    brand = FilesystemBrand(tmp_path)
    await brand.set_logo(PNG)
    (tmp_path / BRAND_DIR / "logo.png").unlink()
    with pytest.raises(Unavailable):
        await brand.logo()
