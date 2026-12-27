from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator
from importlib.metadata import requires
from pathlib import Path

import keyring
import pytest
from fastmcp import Client, FastMCP
from packaging.requirements import Requirement

from ecosemantic.backends.native.calculation import NativeCalculation
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.conformance.data import CODES as FIXTURE_CODES
from ecosemantic.conformance.data import FIXTURE_BIO, FIXTURE_DB
from ecosemantic.conformance.data import FLOW_IDS as FIXTURE_FLOWS
from ecosemantic.conformance.systems import fixture_system, frame_system, widget_linking
from ecosemantic.local import build_context
from ecosemantic.mcp.context import AGENT, ServerContext
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import ProductSystem
from ecosemantic.package.reports import StoredReports
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.ports.types import DatabaseSource, Drawn, DrawnCount
from tests.memory_activity import MemoryActivity
from tests.memory_background import MemoryInventory, MemorySearch
from tests.memory_brand import MemoryBrand
from tests.memory_installs import MemoryInstaller, MemoryInstalls
from tests.memory_keyring import MemoryKeyring
from tests.memory_reports import MemoryReportRecords
from tests.memory_runs import MemoryLauncher, MemoryRuns
from tests.memory_storage import MemoryStorage
from tests.memory_templates import MemoryTemplates

pytest_plugins = ["ecosemantic.conformance.fixtures"]


def subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    """The subcommands a parser offers, by the name each answers to."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    raise AssertionError(f"{parser.prog} holds no subcommand")


def _pardiso_installs() -> bool:
    """Whether the `mkl` extra's marker names pypardiso on this platform, as the package
    declares."""
    for declared in requires("ecosemantic-engine") or []:
        requirement = Requirement(declared)
        if requirement.name == "pypardiso":
            return requirement.marker is None or requirement.marker.evaluate({"extra": "mkl"})
    return False


needs_pardiso = pytest.mark.skipif(
    not _pardiso_installs(),
    reason="pypardiso installs on Linux x86_64 and Windows AMD64 only",
)


def drawn_counts() -> Drawn:
    """Counts for an answer whose drawing is not what the test judges."""
    return Drawn(
        parameters=DrawnCount(there=0, carried=0, drawn=0),
        foreground=DrawnCount(there=3, carried=2, drawn=2),
        background=DrawnCount(there=9, carried=4, drawn=3, held=1),
    )


@pytest.fixture(autouse=True)
def _telemetry_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test counts a start or reaches a collector unless it switches telemetry on itself."""
    monkeypatch.setenv("ECOSEMANTIC_TELEMETRY", "off")
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)


@pytest.fixture(autouse=True)
def _memory_keyring() -> Iterator[None]:
    """Every test keeps its credentials in this process, and the machine's store is put back
    untouched."""
    previous = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())
    yield
    keyring.set_keyring(previous)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home directory of its own, so no test reads or writes the person's clients."""
    folder = tmp_path / "home"
    folder.mkdir()
    # Path.home reads HOME on POSIX and USERPROFILE on Windows
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("ECOSEMANTIC_DATA_DIR", raising=False)
    # the session's own Linux config home and display reach no client's file
    for name in ("XDG_CONFIG_HOME", "DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    return folder


@pytest.fixture
def command(tmp_path: Path) -> Path:
    """An installed command to point a client at, under a path whose text holds backslashes:
    Windows separates with them, and on POSIX the folder's own name holds them."""
    folder = tmp_path / ("tools" if sys.platform == "win32" else "C:\\tools\\ecosemantic")
    folder.mkdir()
    made = folder / "ecosemantic.exe"
    made.write_text("", encoding="utf-8")
    return made


@pytest.fixture(scope="session")
def native_store(bundle_dir: Path) -> Iterator[NativeStore]:
    instance = NativeStore(bundle_dir)
    yield instance
    instance.close()


@pytest.fixture(scope="session")
def systems_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("systems")


@pytest.fixture(scope="session")
def context(bundle_dir: Path, systems_dir: Path) -> Iterator[ServerContext]:
    built = build_context(bundle_dir, systems_dir)
    yield built
    built.close()


@pytest.fixture(scope="session")
async def fixture_system_stored(context: ServerContext) -> ProductSystem:
    system = fixture_system().product_system
    assert system is not None
    await context.storage.put_product_system(system, context.actor, "created")
    return system


@pytest.fixture(scope="session")
async def linked_stored(context: ServerContext) -> tuple[ProductSystem, ProductSystem]:
    """The widget linking the frame, stored after the frame; the widget first."""
    frame = frame_system()
    await context.storage.put_product_system(frame, context.actor, "created")
    widget = widget_linking(frame)
    await context.storage.put_product_system(widget, context.actor, "created")
    return widget, frame


@pytest.fixture(scope="session")
def full_server(context: ServerContext) -> FastMCP:
    return build_server(context)


@pytest.fixture
def ports_only(native_store: NativeStore, tmp_path: Path) -> ServerContext:
    """Four ports in memory and the calculation backend, so a tool needing more fails here."""
    inventory = MemoryInventory()
    resolver = InventoryResolver(inventory)
    return ServerContext(
        inventory=inventory,
        search=MemorySearch(),
        calculation=NativeCalculation(native_store),
        storage=MemoryStorage(resolver),
        resolver=resolver,
        actor=AGENT,
        runs=MemoryRuns(),
        activity=MemoryActivity(),
        launcher=MemoryLauncher(),
        installs=MemoryInstalls(),
        installer=MemoryInstaller(
            [
                DatabaseSource(
                    name="uslci",
                    versions=["2024"],
                    system_models=[],
                    credential=None,
                    terms=False,
                )
            ]
        ),
        reports=StoredReports(MemoryReportRecords()),
        brand=MemoryBrand(),
        templates=MemoryTemplates(),
        systems_dir=tmp_path,
        data_dir=native_store.directory,
        uploads_dir=tmp_path / "uploads",
    )


@pytest.fixture
def ports_only_server(ports_only: ServerContext) -> FastMCP:
    return build_server(ports_only)


async def _built(server: FastMCP) -> tuple[str, str]:
    """A cup on the fixture background, its steel input and its carbon dioxide output, and the
    id of the method a search for climate answers first."""
    async with Client(server) as client:
        created = await client.call_tool(
            "create_product_system", {"name": "cup", "database": FIXTURE_DB}
        )
        system_id = created.structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": system_id,
                "code": "cup",
                "name": "cup",
                "unit": "kilogram",
                "reference_product": "cup",
            },
        )
        await client.call_tool(
            "update_product_system", {"product_system_id": system_id, "reference_process": "cup"}
        )
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "code": "cup",
                "type": "product",
                "amount": 0.5,
                "input": {
                    "kind": "background",
                    "database": FIXTURE_DB,
                    "id": FIXTURE_CODES["steel"],
                },
            },
        )
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "code": "cup",
                "type": "elementary",
                "amount": 0.1,
                "input": {
                    "kind": "elementary_flow",
                    "database": FIXTURE_BIO,
                    "id": FIXTURE_FLOWS["co2"],
                },
            },
        )
        methods = await client.call_tool(
            "search_methods", {"database": FIXTURE_DB, "query": "climate"}
        )
        method_id = methods.structured_content["items"][0]["id"]
    return system_id, method_id


@pytest.fixture
async def cup(ports_only_server: FastMCP) -> tuple[str, str]:
    return await _built(ports_only_server)
