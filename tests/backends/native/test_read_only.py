from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ecosemantic.backends.native.calculation import NativeCalculation
from ecosemantic.backends.native.inventory import NativeInventory
from ecosemantic.backends.native.search import NativeSearch
from ecosemantic.backends.native.store import NativeStore, point
from ecosemantic.conformance.background import served_build
from ecosemantic.conformance.calculation import GWP_METHOD, WIDGET
from ecosemantic.conformance.data import FIXTURE_DB
from ecosemantic.conformance.systems import fixture_system
from ecosemantic.errors import NotFound


@pytest.fixture
def data_dir(tmp_path: Path, bundle_dir: Path) -> Path:
    """A copy of the fixture data directory, which a store may be made read-only over."""
    copy = tmp_path / "data"
    shutil.copytree(bundle_dir, copy)
    return copy


def snapshot(root: Path) -> dict[str, int]:
    """Every path under a directory, the directory itself among them, with its modification
    time."""
    paths = (root, *root.rglob("*"))
    return {str(path.relative_to(root)): path.stat().st_mtime_ns for path in paths}


def deny_writes(root: Path) -> None:
    """Take the write bit off a directory and everything under it."""
    for path in (root, *root.rglob("*")):
        path.chmod(path.stat().st_mode & ~0o222)


def allow_writes(root: Path) -> None:
    """Put the write bit back, so the test's temporary directory is removed."""
    for path in (root, *root.rglob("*")):
        path.chmod(path.stat().st_mode | 0o200)


async def test_a_read_only_store_serves_from_a_directory_it_cannot_write(data_dir: Path) -> None:
    unnamed = data_dir / "databases" / FIXTURE_DB / "builds" / "a-build-nothing-names"
    unnamed.mkdir()
    (unnamed / "kept.txt").write_text("", encoding="utf-8")
    before = snapshot(data_dir)
    deny_writes(data_dir)
    store = NativeStore(data_dir, read_only=True)
    try:
        score = await NativeCalculation(store).score(fixture_system(), WIDGET, GWP_METHOD)
    finally:
        store.close()
        allow_writes(data_dir)
    assert score.value == pytest.approx(4.158)
    assert snapshot(data_dir) == before


async def test_thread_time_rises_with_a_solve(data_dir: Path) -> None:
    store = NativeStore(data_dir, read_only=True)
    try:
        before = store.thread_time()
        await NativeCalculation(store).score(fixture_system(), WIDGET, GWP_METHOD)
        assert store.thread_time() > before
    finally:
        store.close()


async def test_a_read_only_store_reads_its_registry_once(data_dir: Path, tmp_path: Path) -> None:
    set_aside = tmp_path / "looped"
    shutil.move(str(data_dir / "databases" / "looped"), set_aside)
    read_only = NativeStore(data_dir, read_only=True)
    writing = NativeStore(data_dir)
    shutil.move(str(set_aside), data_dir / "databases" / "looped")
    try:
        assert [database.name for database in read_only.databases()] == [FIXTURE_DB]
        with pytest.raises(NotFound, match="no database 'looped'"):
            await NativeInventory(read_only).get_database("looped")
        assert sorted(database.name for database in writing.databases()) == [FIXTURE_DB, "looped"]
    finally:
        writing.close()
        read_only.close()


async def test_a_read_only_store_opens_the_build_it_read(data_dir: Path) -> None:
    database_dir = data_dir / "databases" / FIXTURE_DB
    first = served_build(database_dir)
    second = first.parent / "a-second-build"
    shutil.copytree(first, second)
    store = NativeStore(data_dir, read_only=True)
    try:
        point(database_dir, second.name)
        assert await NativeSearch(store).processes(FIXTURE_DB, "steel")
        score = await NativeCalculation(store).score(fixture_system(), WIDGET, GWP_METHOD)
        assert score.value == pytest.approx(4.158)
        assert store.path_of(FIXTURE_DB) == first
    finally:
        store.close()
