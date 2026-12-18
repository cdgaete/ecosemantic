import json
import shutil
import sys
from pathlib import Path

import pytest

from ecosemantic.backends.native.install import install
from ecosemantic.backends.native.inventory import NativeInventory
from ecosemantic.backends.native.search import NativeSearch
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.backends.native.store import served_build as served_build_id
from ecosemantic.conformance.background import fixture_bundle, served_build
from ecosemantic.conformance.data import CODES, FIXTURE_BIO, FIXTURE_DB, LOOP_DB
from ecosemantic.errors import Invalid, NotFound, Unavailable
from ecosemantic.package.background import read_background


def test_an_empty_data_directory_serves_nothing(tmp_path: Path) -> None:
    store = NativeStore(tmp_path)
    assert store.databases() == []
    store.close()


def test_the_store_serves_every_installed_database_by_name(native_store: NativeStore) -> None:
    assert [d.name for d in native_store.databases()] == [FIXTURE_DB, LOOP_DB]
    assert native_store.technosphere_of(FIXTURE_BIO) == FIXTURE_DB
    assert native_store.owner_of_elementary_flows(FIXTURE_BIO) == FIXTURE_DB
    assert native_store.bundle_of(FIXTURE_DB).is_file()
    assert CODES["steel"] in native_store.native_ids(FIXTURE_DB)


def test_names_the_store_does_not_serve_are_not_found(native_store: NativeStore) -> None:
    with pytest.raises(NotFound, match="holds the elementary flows of 'fixture'; name 'fixture'"):
        native_store.registered(FIXTURE_BIO)
    with pytest.raises(NotFound, match="no database 'nowhere'; this store serves"):
        native_store.registered("nowhere")
    with pytest.raises(NotFound, match="this store serves \\['fixture', 'looped'\\]"):
        native_store.technosphere_of("nowhere")
    with pytest.raises(NotFound, match="uses the elementary flows 'nowhere'"):
        native_store.owner_of_elementary_flows("nowhere")


def test_a_database_the_store_does_not_serve_is_named_with_those_it_serves(
    native_store: NativeStore,
) -> None:
    message = "no database 'nowhere'; this store serves ['fixture', 'looped']"
    with pytest.raises(NotFound) as registered:
        native_store.registered("nowhere")
    with pytest.raises(NotFound) as technosphere:
        native_store.technosphere_of("nowhere")
    with pytest.raises(NotFound) as flows:
        native_store.owner_of_elementary_flows("nowhere")
    assert str(registered.value) == message
    assert str(technosphere.value) == message
    assert str(flows.value) == "no database uses the elementary flows 'nowhere'"
    for refusal in (registered, technosphere, flows):
        assert "under" not in str(refusal.value)
        assert str(native_store.directory) not in str(refusal.value)


def test_a_calculation_is_loaded_once_per_database(native_store: NativeStore) -> None:
    first = native_store.call(FIXTURE_DB, lambda: native_store.calculation(FIXTURE_DB))
    again = native_store.call(FIXTURE_DB, lambda: native_store.calculation(FIXTURE_DB))
    assert first is again and first.solver.name == "superlu"


def test_a_calculation_stands_on_the_background_the_store_loads(native_store: NativeStore) -> None:
    background = native_store.call(FIXTURE_DB, lambda: native_store.background(FIXTURE_DB))
    calculation = native_store.call(FIXTURE_DB, lambda: native_store.calculation(FIXTURE_DB))
    again = native_store.call(FIXTURE_DB, lambda: native_store.background(FIXTURE_DB))
    assert calculation.background is background is again


def test_two_stores_read_one_catalog_at_once(bundle_dir: Path, native_store: NativeStore) -> None:
    other = NativeStore(bundle_dir)
    assert other.native_ids(FIXTURE_DB) == native_store.native_ids(FIXTURE_DB)
    other.close()


def test_a_directory_whose_name_starts_with_a_dot_is_not_read(
    tmp_path: Path, bundle_dir: Path
) -> None:
    shutil.copytree(
        bundle_dir / "databases" / "fixture", tmp_path / "databases" / ".fixture.partial-x"
    )
    assert NativeStore(tmp_path).databases() == []


def test_an_entry_of_format_3_is_refused_with_its_remedy(tmp_path: Path, bundle_dir: Path) -> None:
    target = tmp_path / "databases" / "fixture"
    shutil.copytree(bundle_dir / "databases" / "fixture", target)
    build = served_build(target)
    entry = json.loads((build / "entry.json").read_text(encoding="utf-8"))
    held = {"format": 3, "database": entry["database"], "bundle": entry["bundle"]}
    (build / "entry.json").write_text(json.dumps(held), encoding="utf-8")
    with pytest.raises(Unavailable, match="entry format 3; this store reads format 6") as raised:
        NativeStore(tmp_path)
    assert raised.value.hint == (
        "install the database again: `ecosemantic setup <source> --replace` for a source,"
        " `ecosemantic setup openlca --package <package> --replace` for a package, or"
        " `install_database` with `replace`"
    )


async def test_a_database_saved_at_format_1_names_the_format_on_every_read(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    sources = tmp_path / "sources"
    sources.mkdir()
    bundle = fixture_bundle(sources)
    install(
        data,
        read_background(bundle, FIXTURE_DB, foreground=frozenset()),
        bundle,
        version="1",
        system_model="unit process",
    )
    opened = NativeStore(data)
    try:
        manifest = opened.path_of(FIXTURE_DB) / "background" / "background.json"
        written = json.loads(manifest.read_text(encoding="utf-8"))
        manifest.write_text(json.dumps(written | {"format": 1}), encoding="utf-8")
    finally:
        opened.close()
    store = NativeStore(data)
    try:
        with pytest.raises(Invalid, match="format 1.*format 2"):
            await NativeInventory(store).list_methods(FIXTURE_DB)
        with pytest.raises(Invalid, match="format 1.*format 2"):
            await NativeSearch(store).methods(FIXTURE_DB, "water")
    finally:
        store.close()


def test_a_store_under_pardiso_without_pypardiso_is_refused_when_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a module table entry of None makes `import pypardiso` raise ImportError
    monkeypatch.setitem(sys.modules, "pypardiso", None)
    with pytest.raises(Unavailable, match="pypardiso"):
        NativeStore(tmp_path, solver="pardiso")


def test_the_pointer_read_retries_a_refused_open(
    tmp_path: Path, bundle_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "databases" / "fixture"
    shutil.copytree(bundle_dir / "databases" / "fixture", target)
    build_id = (target / "current").read_text(encoding="utf-8").strip()
    real_read = Path.read_bytes
    attempts = 0

    def flaky(self: Path) -> bytes:
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise PermissionError("held")
        return real_read(self)

    monkeypatch.setattr(Path, "read_bytes", flaky)
    assert served_build_id(target) == build_id
    assert attempts == 3
