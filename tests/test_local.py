from __future__ import annotations

import sys
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest

from ecosemantic.backends.filesystem.activity import FilesystemActivity
from ecosemantic.backends.filesystem.brand import FilesystemBrand
from ecosemantic.backends.filesystem.installs import FilesystemInstalls, uploads_dir
from ecosemantic.backends.filesystem.reports import FilesystemReportRecords
from ecosemantic.backends.filesystem.runs import FilesystemRuns
from ecosemantic.backends.filesystem.systems import FilesystemSystemRecords
from ecosemantic.backends.filesystem.templates import TEMPLATES_DIR, FilesystemTemplates
from ecosemantic.compute.parameters import materialize
from ecosemantic.conformance.calculation import GWP_METHOD, WIDGET
from ecosemantic.conformance.data import CODES, FIXTURE_DB
from ecosemantic.conformance.systems import fixture_system
from ecosemantic.conformance.templates import TEMPLATE, committed, template_of
from ecosemantic.engine.solver import DEFAULT_SOLVER
from ecosemantic.errors import Unavailable
from ecosemantic.installs.supervisor import LocalInstaller
from ecosemantic.local import (
    DATA_DIR,
    bound_context,
    build_context,
    database_ports,
    default_directories,
)
from ecosemantic.mcp.context import ServerContext
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.refs import BackgroundRef
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.ports.types import System
from ecosemantic.runs.supervisor import LocalLauncher
from tests.memory_templates import MemoryTemplates


@pytest.fixture
def clean(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "home"
    monkeypatch.delenv(DATA_DIR, raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)
    return tmp_path


def test_linux_takes_the_xdg_data_home(clean: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(clean / "share"))
    data, systems = default_directories()
    assert data == clean / "share" / "ecosemantic" / "data"
    assert systems == clean / "share" / "ecosemantic" / "systems"
    assert not data.exists() and not systems.exists()


def test_linux_without_the_xdg_data_home_takes_the_home_s_share(
    clean: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    data, systems = default_directories()
    assert data == clean / "home" / ".local" / "share" / "ecosemantic" / "data"
    assert systems == clean / "home" / ".local" / "share" / "ecosemantic" / "systems"


def test_macos_takes_application_support(clean: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    data, systems = default_directories()
    assert data == clean / "home" / "Library" / "Application Support" / "ecosemantic" / "data"
    assert systems.parent == data.parent


def test_windows_takes_the_local_app_data(clean: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(clean / "local"))
    data, systems = default_directories()
    assert data == clean / "local" / "ecosemantic" / "data"
    assert systems == clean / "local" / "ecosemantic" / "systems"


def test_windows_without_the_local_app_data_is_unavailable(
    clean: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    with pytest.raises(Unavailable, match="LOCALAPPDATA"):
        default_directories()


def test_the_variable_names_the_data_directory(
    clean: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv(DATA_DIR, str(clean / "elsewhere"))
    data, systems = default_directories()
    assert data == clean / "elsewhere"
    assert systems == clean / "home" / ".local" / "share" / "ecosemantic" / "systems"


def test_building_a_context_removes_the_lock_files_of_ids_the_directories_do_not_hold(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    systems = tmp_path / "systems"
    (data / "installs" / "uploads").mkdir(parents=True)
    (systems / "runs").mkdir(parents=True)
    (systems / "templates").mkdir(parents=True)
    orphans = [
        systems / f"{uuid.uuid4()}.lock",
        systems / "runs" / f"{uuid.uuid4()}.lock",
        systems / "templates" / f"{uuid.uuid4()}.lock",
        data / "installs" / f"{uuid.uuid4()}.lock",
    ]
    for lock in orphans:
        lock.write_text("", encoding="utf-8")

    context = build_context(data, systems, environ={})
    try:
        assert [lock for lock in orphans if lock.exists()] == []
    finally:
        context.close()


def test_build_context_holds_the_accounts_the_environment_names(
    bundle_dir: Path, tmp_path: Path
) -> None:
    systems = tmp_path / "systems"
    systems.mkdir()
    context = build_context(
        bundle_dir,
        systems,
        environ={"EI_USERNAME": "me", "EI_PASSWORD": "hunter2", "NEXUS_USERNAME": "only-a-name"},
    )
    try:
        assert set(context.credentials) == {"ecoinvent"}
        account = context.credentials["ecoinvent"]
        assert account.username == "me"
        assert account.password.get_secret_value() == "hunter2"
        assert isinstance(context.installs, FilesystemInstalls)
        assert isinstance(context.installer, LocalInstaller)
        assert isinstance(context.brand, FilesystemBrand)
    finally:
        context.close()


async def test_a_context_bound_from_a_folder_keeps_the_brand_under_the_systems_directory(
    bundle_dir: Path, tmp_path: Path
) -> None:
    systems = tmp_path / "systems"
    systems.mkdir()
    context = bound(bundle_dir, systems)
    try:
        held = await context.brand.set_identity("Kimel Tech SpA", "#112233", "#445566")
        assert (systems / "brand" / "brand.json").is_file()
        assert await FilesystemBrand(systems).get() == held
    finally:
        context.close()


async def test_a_context_bound_from_a_folder_keeps_templates_under_the_systems_directory(
    bundle_dir: Path, tmp_path: Path
) -> None:
    systems = tmp_path / "systems"
    systems.mkdir()
    context = build_context(bundle_dir, systems)
    try:
        assert isinstance(context.templates, FilesystemTemplates)
        record = committed(template_of())
        await context.templates.commit(record, base=None)
        assert (systems / TEMPLATES_DIR / str(TEMPLATE) / "template.json").is_file()
        assert await FilesystemTemplates(systems).get(TEMPLATE) == record
    finally:
        context.close()


def bound(
    bundle_dir: Path, systems: Path, released: Callable[[], None] | None = None
) -> ServerContext:
    """A context over the ports one store of a data directory serves and the folder stores."""
    ports = database_ports(bundle_dir)
    return bound_context(
        FilesystemSystemRecords(systems),
        FilesystemRuns(systems),
        FilesystemActivity(systems),
        ports.inventory,
        ports.search,
        ports.calculation,
        LocalLauncher(systems, bundle_dir, systems, DEFAULT_SOLVER),
        FilesystemInstalls(bundle_dir),
        LocalInstaller(bundle_dir),
        systems,
        bundle_dir,
        uploads_dir(bundle_dir),
        reports=FilesystemReportRecords(systems),
        brand=FilesystemBrand(systems),
        templates=MemoryTemplates(),
        release=ports.close if released is None else released,
    )


async def created_calculated_and_listed(context: ServerContext) -> tuple[list[uuid.UUID], float]:
    """Store the fixture widget in a context, score it and list what the store holds."""
    system = fixture_system().product_system
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_version(system.id, content_hash(system))
    score = await context.calculation.score(
        System(database=stored.database.name, product_system=materialize(stored)),
        WIDGET,
        GWP_METHOD,
    )
    return [summary.id for summary in await context.storage.list_product_systems()], score.value


async def test_build_context_is_database_ports_then_bound_context(
    bundle_dir: Path, tmp_path: Path
) -> None:
    made = tmp_path / "bound"
    made.mkdir()
    one = bound(bundle_dir, made)
    elsewhere = tmp_path / "built"
    elsewhere.mkdir()
    other = build_context(bundle_dir, elsewhere)
    try:
        one_held = await created_calculated_and_listed(one)
        other_held = await created_calculated_and_listed(other)
        assert one_held == other_held
    finally:
        other.close()
        one.close()


def test_releasing_a_bound_context_closes_its_resolver_and_calls_the_release_given(
    bundle_dir: Path, tmp_path: Path
) -> None:
    systems = tmp_path / "systems"
    systems.mkdir()
    released: list[object] = []
    held: dict[str, InventoryResolver] = {}
    context = bound(bundle_dir, systems, lambda: released.append(held["resolver"]._loop))
    resolver = context.resolver
    assert isinstance(resolver, InventoryResolver)
    held["resolver"] = resolver
    resolver.background(BackgroundRef(database=FIXTURE_DB, id=CODES["steel"]))
    assert resolver._loop is not None
    context.close()
    # the release the caller gave ran once, after the resolver this context made was closed
    assert released == [None]
