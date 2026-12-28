"""The package a release inventory is read as, whether served as a `.zolca` or a `.zip`."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

from ecosemantic.databases.uslci.inventory import package_of
from ecosemantic.errors import Invalid

FIXTURES = Path(__file__).resolve().parents[1] / "zolca" / "fixtures"


def test_a_zolca_is_exported_to_a_package_in_the_work_directory(tmp_path: Path) -> None:
    zolca = tmp_path / "uslci.zolca"
    shutil.copyfile(FIXTURES / "openlca.zip", zolca)
    work = tmp_path / "work"

    package = package_of(zolca, work)

    assert package == work / "uslci.zip"
    assert package.is_file()
    with zipfile.ZipFile(package) as archive:
        assert "olca-schema.json" in archive.namelist()


def test_a_zip_is_read_as_it_is(tmp_path: Path) -> None:
    archive = tmp_path / "uslci.zip"
    archive.write_bytes(b"a package")

    assert package_of(archive, tmp_path / "work") == archive
    assert not (tmp_path / "work").exists()


def test_another_suffix_is_invalid_naming_the_file(tmp_path: Path) -> None:
    inventory = tmp_path / "uslci.tar.gz"
    inventory.write_bytes(b"neither format")

    with pytest.raises(Invalid) as refused:
        package_of(inventory, tmp_path / "work")

    assert "uslci.tar.gz" in str(refused.value)
