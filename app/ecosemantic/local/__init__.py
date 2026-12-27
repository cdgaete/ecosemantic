"""The local composition: one data directory and one product systems directory bound to the
server's ports, with a worker process on this machine for each run and each install, and the
accounts the environment holds."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from ecosemantic.backends.filesystem.activity import FilesystemActivity
from ecosemantic.backends.filesystem.brand import FilesystemBrand
from ecosemantic.backends.filesystem.installs import FilesystemInstalls, uploads_dir
from ecosemantic.backends.filesystem.reports import FilesystemReportRecords
from ecosemantic.backends.filesystem.runs import FilesystemRuns
from ecosemantic.backends.filesystem.systems import FilesystemSystemRecords
from ecosemantic.backends.filesystem.templates import FilesystemTemplates
from ecosemantic.backends.native.calculation import NativeCalculation
from ecosemantic.backends.native.inventory import NativeInventory
from ecosemantic.backends.native.search import NativeSearch
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.compute.accounts import held_accounts
from ecosemantic.engine.solver import DEFAULT_SOLVER, SolverName
from ecosemantic.errors import Unavailable
from ecosemantic.events import EventBus, NotifyingReports, NotifyingStorage
from ecosemantic.installs.supervisor import LocalInstaller
from ecosemantic.mcp.context import AGENT, AccountStart, ServerContext
from ecosemantic.model.entities import Actor
from ecosemantic.package.reports import StoredReports
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.package.systems import StoredSystems
from ecosemantic.ports.activity import ActivityPort
from ecosemantic.ports.brand import BrandPort
from ecosemantic.ports.calculation import CalculationPort
from ecosemantic.ports.install import InstallLauncher, InstallPort
from ecosemantic.ports.inventory import InventoryPort
from ecosemantic.ports.records import SystemRecords
from ecosemantic.ports.reports import ReportRecords
from ecosemantic.ports.run import RunLauncher, RunPort
from ecosemantic.ports.search import SearchPort
from ecosemantic.ports.templates import TemplatePort
from ecosemantic.ports.types import Account, CredentialKind
from ecosemantic.runs.supervisor import LocalLauncher

DATA_DIR = "ECOSEMANTIC_DATA_DIR"
HOME = "ecosemantic"


@dataclass(frozen=True)
class DatabasePorts:
    """The ports one store of a data directory serves, the processor seconds its worker thread has
    used, and the call that closes it."""

    inventory: InventoryPort
    search: SearchPort
    calculation: CalculationPort
    thread_time: Callable[[], float]
    close: Callable[[], None]


def database_ports(
    data_dir: Path, solver: SolverName = DEFAULT_SOLVER, *, read_only: bool = False
) -> DatabasePorts:
    """The ports of every database installed under one data directory, served by one store,
    calculating under the named solver; a read-only store serves the build it reads when it is
    built for its life, which a hosted worker's two lanes share."""
    store = NativeStore(data_dir, solver, read_only=read_only)
    return DatabasePorts(
        inventory=NativeInventory(store),
        search=NativeSearch(store),
        calculation=NativeCalculation(store),
        thread_time=store.thread_time,
        close=store.close,
    )


def default_directories() -> tuple[Path, Path]:
    """The data directory and the product systems directory a command or a workspace takes when
    it is given none: `data` and `systems` under this person's EcoSemantic directory,
    `%LOCALAPPDATA%\\ecosemantic` on Windows, `~/Library/Application Support/ecosemantic` on macOS
    and `$XDG_DATA_HOME/ecosemantic` elsewhere, `~/.local/share` standing for an unset
    `XDG_DATA_HOME`; `ECOSEMANTIC_DATA_DIR` names the data directory instead. The caller makes
    the one it takes when it is missing."""
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise Unavailable("LOCALAPPDATA is unset", "pass --data-dir and --systems-dir")
        base = Path(local)
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    named = os.environ.get(DATA_DIR)
    data = Path(named) if named else base / HOME / "data"
    return data, base / HOME / "systems"


def defaulted(path: Path | None, default: Path) -> Path:
    """The path given, or the default, made when it is missing."""
    if path is not None:
        return path
    default.mkdir(parents=True, exist_ok=True)
    return default


def _directory(path: Path, name: str) -> Path:
    if not path.is_dir():
        raise FileNotFoundError(f"{name} {str(path)!r} does not exist")
    return path


def _released() -> None:
    """Nothing beyond what this context holds is released."""
    return None


def bound_context(
    records: SystemRecords,
    runs: RunPort,
    activity: ActivityPort,
    inventory: InventoryPort,
    search: SearchPort,
    calculation: CalculationPort,
    launcher: RunLauncher,
    installs: InstallPort,
    installer: InstallLauncher,
    systems_dir: Path,
    data_dir: Path,
    uploads_dir: Path,
    *,
    reports: ReportRecords,
    brand: BrandPort,
    templates: TemplatePort,
    release: Callable[[], None] = _released,
    actor: Actor | None = None,
    view_url: str | None = None,
    agent: str | None = None,
    accounts: AccountStart | None = None,
    credentials: Mapping[CredentialKind, Account] | None = None,
    loop: asyncio.AbstractEventLoop | None = None,
) -> ServerContext:
    """Bind the ports a caller made to one server's context, resolving the references a save
    renders through `inventory` on `loop` when the inventory belongs to one, publishing the
    writes to the storage and to the reports on the bus it makes, and closing that resolver and
    then calling `release` when the context is released. The caller makes the directories this
    context names."""
    resolver = InventoryResolver(inventory, loop)
    bus = EventBus()
    storage = NotifyingStorage(StoredSystems(records, resolver), bus)
    report_port = NotifyingReports(StoredReports(reports), bus)

    def release_all() -> None:
        """Close the resolver this context made and release what the caller bound."""
        resolver.close()
        release()

    return ServerContext(
        inventory=inventory,
        search=search,
        calculation=calculation,
        storage=storage,
        resolver=resolver,
        actor=AGENT if actor is None else actor,
        runs=runs,
        activity=activity,
        launcher=launcher,
        installs=installs,
        installer=installer,
        reports=report_port,
        brand=brand,
        templates=templates,
        systems_dir=systems_dir,
        data_dir=data_dir,
        uploads_dir=uploads_dir,
        credentials={} if credentials is None else dict(credentials),
        accounts=AccountStart() if accounts is None else accounts,
        release=release_all,
        events=bus,
        view_url=view_url,
        agent=agent,
    )


def build_context(
    data_dir: Path,
    systems_dir: Path,
    actor: Actor | None = None,
    view_url: str | None = None,
    agent: str | None = None,
    solver: SolverName = DEFAULT_SOLVER,
    environ: Mapping[str, str] | None = None,
) -> ServerContext:
    """Bind one data directory and one product systems directory to the ports, calculating
    under the named solver, with the page's URL when one is served, the agent's name when the
    server was given one, and the accounts the environment holds."""
    data = _directory(data_dir, "data directory")
    systems = _directory(systems_dir, "product systems directory")
    ports = database_ports(data, solver)
    records = FilesystemSystemRecords(systems)
    reports = FilesystemReportRecords(systems)
    brand = FilesystemBrand(systems)
    templates = FilesystemTemplates(systems)
    runs = FilesystemRuns(systems)
    installs = FilesystemInstalls(data)
    records.sweep()
    reports.sweep()
    templates.sweep()
    runs.sweep()
    installs.sweep()
    return bound_context(
        records,
        runs,
        FilesystemActivity(systems),
        ports.inventory,
        ports.search,
        ports.calculation,
        LocalLauncher(systems, data, systems, solver),
        installs,
        LocalInstaller(data),
        systems,
        data,
        uploads_dir(data),
        reports=reports,
        brand=brand,
        templates=templates,
        release=ports.close,
        actor=actor,
        view_url=view_url,
        agent=agent,
        credentials=held_accounts(os.environ if environ is None else environ),
    )
