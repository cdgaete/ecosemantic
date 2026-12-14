from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ecosemantic.conformance.activity import draft
from ecosemantic.conformance.reports import REPORT, report_of
from ecosemantic.errors import Unavailable
from ecosemantic.events import (
    Event,
    EventBus,
    NotifyingReports,
    NotifyingStorage,
    following,
    pump_installs,
    pump_runs,
    pump_storage,
)
from ecosemantic.local import build_context
from ecosemantic.model.entities import Actor, ProductSystem
from ecosemantic.package.reports import StoredReports
from ecosemantic.ports.reports import ReportPort
from ecosemantic.ports.storage import StoragePort
from ecosemantic.ports.types import (
    Call,
    InstallDraft,
    InstallPatch,
    InstallProgress,
    Layout,
    MonteCarloConfig,
    Outcome,
    ProductSystemSummary,
    RequestDraft,
    RunDraft,
    Spot,
    StoreChange,
)
from tests.memory_installs import MemoryInstalls
from tests.memory_reports import MemoryReportRecords
from tests.memory_runs import MemoryRuns
from tests.memory_storage import MemoryStorage

AGENT = Actor(kind="agent", id="mcp")
PERSON = Actor(kind="person", name="Carlos")


class UnwatchableRuns(MemoryRuns):
    """A run store whose watch refuses to start."""

    def changes(self) -> AsyncIterator[StoreChange]:
        raise Unavailable("the run store is not watched here")


class CancelledWatch(MemoryRuns):
    """A run store whose watch is cancelled before it is armed."""

    def changes(self) -> AsyncIterator[StoreChange]:
        raise asyncio.CancelledError


class CancelledPriming(MemoryStorage):
    """A store whose listing is cancelled before the watch is armed."""

    async def list_product_systems(self) -> list[ProductSystemSummary]:
        raise asyncio.CancelledError


class SilentStorage(MemoryStorage):
    """A store whose listing never answers."""

    async def list_product_systems(self) -> list[ProductSystemSummary]:
        await asyncio.Event().wait()
        return []


def test_followers_counts_the_process_wide_queues() -> None:
    bus = EventBus()
    assert bus.followers() == 0
    bus.subscribe(uuid.uuid4())
    assert bus.followers() == 0
    one = bus.subscribe_all()
    other = bus.subscribe_all()
    assert bus.followers() == 2
    bus.unsubscribe_all(one)
    assert bus.followers() == 1
    bus.unsubscribe_all(other)
    assert bus.followers() == 0


def test_publish_reaches_only_the_subscribers_of_that_system() -> None:
    bus = EventBus()
    a, b = uuid.uuid4(), uuid.uuid4()
    queue = bus.subscribe(a)
    bus.publish(Event(kind="deleted", product_system_id=b))
    assert queue.empty()
    bus.publish(Event(kind="deleted", product_system_id=a))
    assert queue.get_nowait().kind == "deleted"
    bus.unsubscribe(a, queue)
    bus.publish(Event(kind="deleted", product_system_id=a))
    assert queue.empty()


def test_the_wrapper_satisfies_the_port() -> None:
    assert isinstance(NotifyingStorage(MemoryStorage(), EventBus()), StoragePort)


async def test_every_write_publishes(product_system: ProductSystem) -> None:
    bus = EventBus()
    storage = NotifyingStorage(MemoryStorage(), bus)
    queue = bus.subscribe(product_system.id)
    entry = await storage.put_product_system(product_system, AGENT, "created")
    written = queue.get_nowait()
    assert written.kind == "entry" and written.entry == entry
    request = await storage.post_request(
        product_system.id,
        RequestDraft(actor=PERSON, kind="return", at_hash=entry.result_hash, message="x"),
    )
    assert queue.get_nowait() == Event(
        kind="request", product_system_id=product_system.id, request=request
    )
    outcome = Outcome(timestamp=datetime.now(UTC), actor=AGENT, resolution="accepted", message="y")
    resolved = await storage.resolve_request(product_system.id, request.id, outcome)
    assert queue.get_nowait() == Event(
        kind="resolution", product_system_id=product_system.id, request=resolved
    )
    await storage.delete_product_system(product_system.id, AGENT)
    assert queue.get_nowait().kind == "deleted"
    assert queue.empty()


async def test_reads_publish_nothing(product_system: ProductSystem) -> None:
    bus = EventBus()
    storage = NotifyingStorage(MemoryStorage(), bus)
    await storage.put_product_system(product_system, AGENT, "created")
    queue = bus.subscribe(product_system.id)
    await storage.get_product_system(product_system.id)
    await storage.list_product_systems()
    await storage.log(product_system.id)
    await storage.list_requests(product_system.id)
    assert queue.empty()


async def test_placing_a_card_publishes_one_layout_event_and_a_read_publishes_nothing(
    product_system: ProductSystem,
) -> None:
    store = MemoryStorage()
    bus = EventBus()
    storage = NotifyingStorage(store, bus)
    await storage.put_product_system(product_system, AGENT, "created")
    queue = bus.subscribe(product_system.id)
    code = product_system.processes[0].code
    arrangement = Layout(held={code: Spot(x=10.0, y=20.0)})
    await storage.put_layout(product_system.id, arrangement, expected=None)
    assert await store.get_layout(product_system.id) == arrangement
    assert queue.get_nowait() == Event(kind="layout", product_system_id=product_system.id)
    assert queue.empty()
    assert await storage.get_layout(product_system.id) == arrangement
    assert queue.empty()


def test_build_context_binds_a_notifying_storage(bundle_dir: Path, tmp_path: Path) -> None:
    systems = tmp_path / "systems"
    systems.mkdir()
    context = build_context(bundle_dir, systems)
    try:
        assert isinstance(context.storage, NotifyingStorage)
        assert isinstance(context.events, EventBus)
    finally:
        context.close()


def test_a_process_wide_queue_hears_every_event_and_a_system_queue_only_its_own() -> None:
    bus = EventBus()
    system = uuid.uuid4()
    everything = bus.subscribe_all()
    own = bus.subscribe(system)
    about = Call(
        id=uuid.uuid4(),
        **draft("electricity", "create_process", 1, product_system_id=system).model_dump(),
    )
    about_none = Call(id=uuid.uuid4(), **draft("electricity", "search_processes", 2).model_dump())
    bus.publish(Event(kind="call", product_system_id=system, call=about))
    bus.publish(Event(kind="call", call=about_none))
    assert [everything.get_nowait().call, everything.get_nowait().call] == [about, about_none]
    assert own.get_nowait().call == about and own.empty()
    bus.unsubscribe_all(everything)
    bus.publish(Event(kind="call", call=about_none))
    assert everything.empty()


async def test_the_pump_publishes_an_entry_written_through_another_bus(
    product_system: ProductSystem,
) -> None:
    store = MemoryStorage()
    writing = NotifyingStorage(store, EventBus())
    watching = EventBus()
    queue = watching.subscribe(product_system.id)
    pump = asyncio.create_task(pump_storage(store, watching))
    await asyncio.sleep(0)
    entry = await writing.put_product_system(product_system, AGENT, "created")
    published = await asyncio.wait_for(queue.get(), 5)
    pump.cancel()
    assert published.kind == "entry"
    assert published.entry is not None and published.entry.seq == entry.seq


async def test_the_pump_publishes_only_what_is_new(product_system: ProductSystem) -> None:
    store = MemoryStorage()
    writing = NotifyingStorage(store, EventBus())
    await writing.put_product_system(product_system, AGENT, "created")
    watching = EventBus()
    queue = watching.subscribe(product_system.id)
    pump = asyncio.create_task(pump_storage(store, watching))
    await asyncio.sleep(0.1)
    current = await store.get_product_system(product_system.id)
    current.parameters[1].value = 0.12
    second = await writing.put_product_system(current, AGENT, "waste rate")
    published = await asyncio.wait_for(queue.get(), 5)
    pump.cancel()
    # the entry the pump was primed past is not republished
    assert published.entry is not None and published.entry.seq == second.seq
    assert queue.empty()


async def test_the_pump_publishes_a_deletion(product_system: ProductSystem) -> None:
    store = MemoryStorage()
    writing = NotifyingStorage(store, EventBus())
    await writing.put_product_system(product_system, AGENT, "created")
    watching = EventBus()
    queue = watching.subscribe(product_system.id)
    pump = asyncio.create_task(pump_storage(store, watching))
    await asyncio.sleep(0.1)
    await writing.delete_product_system(product_system.id, AGENT)
    published = await asyncio.wait_for(queue.get(), 5)
    pump.cancel()
    assert published.kind == "deleted"


async def test_the_pump_publishes_a_request_then_its_resolution(
    product_system: ProductSystem,
) -> None:
    store = MemoryStorage()
    writing = NotifyingStorage(store, EventBus())
    entry = await writing.put_product_system(product_system, AGENT, "created")
    watching = EventBus()
    queue = watching.subscribe(product_system.id)
    pump = asyncio.create_task(pump_storage(store, watching))
    await asyncio.sleep(0.1)
    request = await writing.post_request(
        product_system.id,
        RequestDraft(actor=PERSON, kind="return", at_hash=entry.result_hash, message="x"),
    )
    posted = await asyncio.wait_for(queue.get(), 5)
    outcome = Outcome(timestamp=datetime.now(UTC), actor=AGENT, resolution="accepted", message="y")
    await writing.resolve_request(product_system.id, request.id, outcome)
    resolved = await asyncio.wait_for(queue.get(), 5)
    pump.cancel()
    assert posted.kind == "request" and posted.request is not None
    assert posted.request.id == request.id
    assert resolved.kind == "resolution" and resolved.request is not None
    assert resolved.request.id == request.id


async def test_pump_installs_publishes_an_install_another_process_moved() -> None:
    installs = MemoryInstalls()
    watching = EventBus()
    queue = watching.subscribe_all()
    ready = asyncio.Event()
    pump = asyncio.create_task(pump_installs(installs, watching, ready))
    await asyncio.wait_for(ready.wait(), 5)
    posted = await installs.post_install(InstallDraft(source="uslci", actor=AGENT, version="2024"))
    await installs.update_install(
        posted.id, InstallPatch(status="running", progress=InstallProgress(step="fetch", count=2))
    )
    published = await asyncio.wait_for(queue.get(), 5)
    pump.cancel()
    assert published.kind == "install"
    assert published.install is not None
    assert published.install.id == posted.id and published.install.status == "running"


async def test_a_report_write_publishes_on_a_put_and_on_a_delete() -> None:
    bus = EventBus()
    reports = NotifyingReports(StoredReports(MemoryReportRecords()), bus)
    assert isinstance(reports, ReportPort)
    queue = bus.subscribe_all()
    await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
    assert queue.get_nowait() == Event(kind="report", report_id=REPORT)
    await reports.delete_report(REPORT, AGENT, base=1)
    assert queue.get_nowait() == Event(kind="report", report_id=REPORT)
    await reports.restore_report(REPORT, None, AGENT, base=2)
    assert queue.get_nowait() == Event(kind="report", report_id=REPORT)
    assert queue.empty()


async def test_following_publishes_a_report_another_writer_puts() -> None:
    records = MemoryReportRecords()
    writing = NotifyingReports(StoredReports(records), EventBus())
    bus = EventBus()
    queue = bus.subscribe_all()
    async with following(
        MemoryStorage(), MemoryRuns(), MemoryInstalls(), bus, reports=StoredReports(records)
    ):
        await writing.put_report(report_of(), AGENT, "wrote the report", base=None)
        published = await asyncio.wait_for(queue.get(), 5)
    assert published.kind == "report" and published.report_id == REPORT


async def test_following_publishes_what_another_writer_stores(
    product_system: ProductSystem,
) -> None:
    store = MemoryStorage()
    writing = NotifyingStorage(store, EventBus())
    bus = EventBus()
    queue = bus.subscribe_all()
    async with following(
        store, MemoryRuns(), MemoryInstalls(), bus, reports=StoredReports(MemoryReportRecords())
    ):
        entry = await writing.put_product_system(product_system, AGENT, "created")
        published = await asyncio.wait_for(queue.get(), 5)
    assert published.kind == "entry"
    assert published.entry is not None and published.entry.seq == entry.seq


async def test_following_raises_the_error_of_a_pump_that_ended_first() -> None:
    bus = EventBus()
    before = asyncio.all_tasks()
    with pytest.raises(Unavailable, match="the run store is not watched here"):
        async with following(
            MemoryStorage(),
            UnwatchableRuns(),
            MemoryInstalls(),
            bus,
            reports=StoredReports(MemoryReportRecords()),
        ):
            pass
    assert asyncio.all_tasks() - before == set()


@pytest.mark.parametrize(
    ("store", "runs"),
    [(MemoryStorage, CancelledWatch), (CancelledPriming, MemoryRuns)],
)
async def test_following_refuses_a_pump_that_ended_with_no_error(
    store: type[MemoryStorage], runs: type[MemoryRuns]
) -> None:
    bus = EventBus()
    before = asyncio.all_tasks()
    with pytest.raises(Unavailable, match="a pump of the store ended before it was ready"):
        async with following(
            store(),
            runs(),
            MemoryInstalls(),
            bus,
            reports=StoredReports(MemoryReportRecords()),
        ):
            pass
    assert asyncio.all_tasks() - before == set()


async def test_following_cancelled_while_starting_leaves_no_task() -> None:
    entered = asyncio.Event()

    async def enter() -> None:
        async with following(
            SilentStorage(),
            MemoryRuns(),
            MemoryInstalls(),
            EventBus(),
            reports=StoredReports(MemoryReportRecords()),
        ):
            entered.set()

    before = asyncio.all_tasks()
    task = asyncio.create_task(enter())
    await asyncio.sleep(0.05)
    assert not entered.is_set()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert asyncio.all_tasks() - before == set()


class ScriptedStorage(MemoryStorage):
    """A store whose watch yields the changes a test states before the store's own, so a change
    whose read fails is one the test can place."""

    def __init__(self, *scripted: StoreChange) -> None:
        super().__init__()
        self.scripted = list(scripted)

    def changes(self) -> AsyncIterator[StoreChange]:
        scripted = list(self.scripted)
        own = super().changes()

        async def iterate() -> AsyncIterator[StoreChange]:
            for change in scripted:
                yield change
            async for change in own:
                yield change

        return iterate()


class ScriptedRuns(MemoryRuns):
    """A run store whose watch yields the changes a test states before the store's own."""

    def __init__(self, *scripted: StoreChange) -> None:
        super().__init__()
        self.scripted = list(scripted)

    def changes(self) -> AsyncIterator[StoreChange]:
        scripted = list(self.scripted)
        own = super().changes()

        async def iterate() -> AsyncIterator[StoreChange]:
            for change in scripted:
                yield change
            async for change in own:
                yield change

        return iterate()


class EndingStorage(MemoryStorage):
    """A store whose watch ends with the error the test names, once the test lets it."""

    def __init__(self, error: BaseException) -> None:
        super().__init__()
        self.error = error
        self.release = asyncio.Event()

    def changes(self) -> AsyncIterator[StoreChange]:
        error = self.error
        release = self.release

        async def iterate() -> AsyncIterator[StoreChange]:
            await release.wait()
            for change in ():
                yield change
            raise error

        return iterate()


async def reported_once(reports: list[BaseException | None], seconds: float = 10) -> None:
    """Wait for the first report a served store's ending pump makes."""
    deadline = time.monotonic() + seconds
    while not reports and time.monotonic() < deadline:
        await asyncio.sleep(0.01)


async def test_a_pump_that_ends_while_served_is_reported_once_with_its_error() -> None:
    error = Unavailable("the store stopped being watched")
    store = EndingStorage(error)
    reported: list[BaseException | None] = []
    async with following(
        store,
        MemoryRuns(),
        MemoryInstalls(),
        EventBus(),
        reports=StoredReports(MemoryReportRecords()),
        ended=reported.append,
    ):
        await asyncio.sleep(0.01)
        store.release.set()
        await reported_once(reported)
    assert reported == [error]


async def test_leaving_a_served_store_reports_nothing() -> None:
    reported: list[BaseException | None] = []
    async with following(
        MemoryStorage(),
        MemoryRuns(),
        MemoryInstalls(),
        EventBus(),
        reports=StoredReports(MemoryReportRecords()),
        ended=reported.append,
    ):
        pass
    assert reported == []


async def test_a_system_deleted_between_its_change_and_the_read_is_announced_deleted(
    product_system: ProductSystem,
) -> None:
    gone = uuid.uuid4()
    store = ScriptedStorage(StoreChange(product_system_id=gone))
    writing = NotifyingStorage(store, EventBus())
    bus = EventBus()
    queue = bus.subscribe_all()
    pump = asyncio.create_task(pump_storage(store, bus))
    published = await asyncio.wait_for(queue.get(), 10)
    entry = await writing.put_product_system(product_system, AGENT, "created")
    after = await asyncio.wait_for(queue.get(), 10)
    pump.cancel()
    assert published.kind == "deleted" and published.product_system_id == gone
    assert after.kind == "entry" and after.entry is not None and after.entry.seq == entry.seq


async def test_a_run_deleted_between_its_change_and_the_read_is_passed_over() -> None:
    gone = StoreChange(product_system_id=uuid.uuid4(), run_id=uuid.uuid4())
    runs = ScriptedRuns(gone)
    bus = EventBus()
    queue = bus.subscribe_all()
    ready = asyncio.Event()
    pump = asyncio.create_task(pump_runs(runs, bus, ready))
    await asyncio.wait_for(ready.wait(), 10)
    posted = await runs.post_run(
        RunDraft(
            product_system_id=uuid.uuid4(),
            at_hash="0" * 64,
            demand=[],
            methods=[],
            config=MonteCarloConfig(n=1),
        )
    )
    published = await asyncio.wait_for(queue.get(), 10)
    pump.cancel()
    assert published.kind == "run" and published.run is not None
    assert published.run.id == posted.id
