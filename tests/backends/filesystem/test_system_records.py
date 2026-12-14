from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import filelock._api
import pytest
from filelock import FileLock

from ecosemantic.backends.filesystem.records import record_of
from ecosemantic.backends.filesystem.systems import (
    DELETIONS_FILE,
    DELETIONS_LOCK,
    FilesystemSystemRecords,
)
from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.conformance.records import AGENT, SystemRecordsConformance
from ecosemantic.conformance.storage import PackageConformance, StorageConformance
from ecosemantic.conformance.systems import label_system, tshirt_labelled
from ecosemantic.errors import Conflict, NotFound
from ecosemantic.model.entities import Actor, ProductSystem
from ecosemantic.package.log import LOG_FILE
from ecosemantic.package.model_package import export_model_package
from ecosemantic.package.package import unzip_package
from ecosemantic.package.requests import REQUESTS_FILE
from ecosemantic.package.sidecar import SIDECAR_DIR
from ecosemantic.package.systems import StoredSystems
from ecosemantic.ports.records import SystemRecords
from ecosemantic.ports.storage import StoragePort
from ecosemantic.ports.types import LogEntry, RequestDraft, StoreChange
from tests.folder_storage import folder_storage

STORED = Path(__file__).resolve().parents[2] / "fixtures" / "stored"
STORED_SYSTEM = uuid.UUID("af9cc755-9146-536a-afa1-1f09cc420451")


class _SleepSpy:
    """Stands in for `filelock._api`'s `time`, recording every poll it waits."""

    def __init__(self, polls: list[float]) -> None:
        self.polls = polls

    def sleep(self, seconds: float) -> None:
        self.polls.append(seconds)
        time.sleep(seconds)

    def __getattr__(self, name: str) -> object:
        return getattr(time, name)


class TestFilesystemSystemRecords(SystemRecordsConformance):
    @pytest.fixture
    def records(self, tmp_path: Path) -> FilesystemSystemRecords:
        return FilesystemSystemRecords(tmp_path / "records")

    def test_satisfies_the_port(self, records: FilesystemSystemRecords) -> None:
        assert isinstance(records, SystemRecords)


class TestFolderStorage(StorageConformance):
    @pytest.fixture
    def records(self, tmp_path: Path) -> FilesystemSystemRecords:
        return FilesystemSystemRecords(tmp_path / "store")

    @pytest.fixture
    def storage(self, records: FilesystemSystemRecords, resolver: DictResolver) -> StoredSystems:
        return StoredSystems(records, resolver)

    def test_satisfies_the_port(self, storage: StoredSystems) -> None:
        assert isinstance(storage, StoragePort)

    async def test_a_system_linking_another_is_stored_and_read_back(
        self, storage: StoredSystems, product_system: ProductSystem
    ) -> None:
        label = label_system()
        await storage.put_product_system(label, AGENT, "created")
        labelled = tshirt_labelled(product_system, label)
        await storage.put_product_system(labelled, AGENT, "created")
        back = await storage.get_product_system(labelled.id)
        link = labelled.process("tshirt").exchanges[-1].input
        assert back.process("tshirt").exchanges[-1].input == link

    async def test_a_link_to_a_state_the_store_never_held_is_not_found(
        self, storage: StoredSystems, product_system: ProductSystem
    ) -> None:
        with pytest.raises(NotFound):
            await storage.put_product_system(
                tshirt_labelled(product_system, label_system()), AGENT, "created"
            )

    async def test_a_missing_system_is_named_by_its_id_and_not_by_the_directory(
        self, storage: StoredSystems, records: FilesystemSystemRecords
    ) -> None:
        missing = uuid.uuid4()
        with pytest.raises(NotFound) as refused:
            await storage.get_product_system(missing)
        assert str(missing) in str(refused.value)
        assert str(records.root) not in str(refused.value)

    async def test_a_system_the_store_does_not_hold_is_read_logged_and_laid_out_without_a_lock(
        self, storage: StoredSystems, records: FilesystemSystemRecords
    ) -> None:
        missing = uuid.uuid4()
        for work in (storage.get_product_system, storage.log, storage.get_layout):
            with pytest.raises(NotFound):
                await work(missing)
        assert not records.root.exists() or list(records.root.iterdir()) == []

    async def test_deleting_a_stored_system_leaves_no_file_and_no_folder_of_its_id(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        await storage.delete_product_system(product_system.id, AGENT)
        assert not [path for path in records.root.iterdir() if str(product_system.id) in path.name]

    async def test_requests_sit_beside_the_log_and_survive_a_write(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        await storage.post_request(
            product_system.id,
            RequestDraft(
                actor=Actor(kind="person", name="Carlos"),
                kind="return",
                at_hash=entry.result_hash,
                message="x",
            ),
        )
        folder = records.root / str(product_system.id) / SIDECAR_DIR
        assert (folder / REQUESTS_FILE).is_file() and (folder / LOG_FILE).is_file()
        current = await storage.get_product_system(product_system.id)
        current.parameters[1].value = 0.12
        await storage.put_product_system(current, AGENT, "edited")
        assert len(await storage.list_requests(product_system.id)) == 1

    async def test_two_stores_over_one_directory_serialise(
        self, tmp_path: Path, resolver: DictResolver, product_system: ProductSystem
    ) -> None:
        a = folder_storage(tmp_path / "shared", resolver)
        b = folder_storage(tmp_path / "shared", resolver)
        await a.put_product_system(product_system, AGENT, "created")
        via_a = await a.get_product_system(product_system.id)
        via_b = await b.get_product_system(product_system.id)
        via_a.parameters[1].value = 0.12
        via_b.parameters[1].value = 0.15
        outcomes = await asyncio.gather(
            a.put_product_system(via_a, AGENT, "a"),
            b.put_product_system(via_b, AGENT, "b"),
            return_exceptions=True,
        )
        kinds = sorted(type(o).__name__ for o in outcomes)
        assert kinds == sorted((Conflict.__name__, LogEntry.__name__))
        assert [e.seq for e in await a.log(product_system.id)] == [1, 2]

        current = await a.get_product_system(product_system.id)
        current.parameters[1].value = 0.20
        lock = FileLock(tmp_path / "shared" / f"{product_system.id}.lock")
        held = threading.Event()
        release = threading.Event()

        def hold() -> None:
            with lock:
                held.set()
                release.wait(timeout=10)

        thread = threading.Thread(target=hold, daemon=True)
        thread.start()
        assert held.wait(timeout=5)
        task = asyncio.create_task(a.put_product_system(current, AGENT, "blocked"))
        await asyncio.sleep(0.1)
        assert not task.done()
        release.set()
        await asyncio.wait_for(task, timeout=5)
        thread.join()

        assert [s.id for s in await b.list_product_systems()] == [product_system.id]

    async def test_a_read_waits_for_a_lock_another_process_holds(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        holder = (
            "import sys, time\n"
            "from filelock import FileLock\n"
            "with FileLock(sys.argv[1]):\n"
            "    print('held', flush=True)\n"
            "    time.sleep(1.5)\n"
        )
        lock_path = records.root / f"{product_system.id}.lock"
        process = subprocess.Popen(
            [sys.executable, "-c", holder, str(lock_path)],
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        assert process.stdout is not None and process.stdout.readline().strip() == "held"
        started = time.monotonic()
        current = await storage.get_product_system(product_system.id)
        assert time.monotonic() - started >= 1.0
        assert current.id == product_system.id
        assert process.wait(timeout=10) == 0

    async def test_readers_of_one_system_in_this_process_never_poll_the_file_lock(
        self,
        storage: StoredSystems,
        product_system: ProductSystem,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        polls: list[float] = []
        monkeypatch.setattr(filelock._api, "time", _SleepSpy(polls))
        barrier = threading.Barrier(15)

        def read() -> uuid.UUID:
            barrier.wait(timeout=30)
            return asyncio.run(storage.get_product_system(product_system.id)).id

        for _ in range(5):
            with ThreadPoolExecutor(max_workers=15) as pool:
                reads = [pool.submit(read) for _ in range(15)]
                assert {future.result(timeout=30) for future in reads} == {product_system.id}

        assert polls == []

    async def test_a_read_waits_for_another_process_s_lock(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        lock = FileLock(records.root / f"{product_system.id}.lock")
        held = threading.Event()
        release = threading.Event()

        def hold() -> None:
            with lock:
                held.set()
                release.wait(timeout=10)

        thread = threading.Thread(target=hold, daemon=True)
        thread.start()
        assert held.wait(timeout=5)
        with ThreadPoolExecutor(max_workers=1) as pool:
            read = pool.submit(asyncio.run, storage.get_product_system(product_system.id))
            await asyncio.sleep(0.3)
            assert not read.done()
            release.set()
            assert (await asyncio.to_thread(read.result, 20)).id == product_system.id
        thread.join()

    async def test_a_sweep_removes_the_lock_file_of_an_id_the_store_does_not_hold(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        stored = records.root / f"{product_system.id}.lock"
        orphan = records.root / f"{uuid.uuid4()}.lock"
        orphan.write_text("", encoding="utf-8")
        notes = records.root / "notes.lock"
        notes.write_text("", encoding="utf-8")
        # Windows removes a lock's file when the lock is released, so it may be absent there
        held = stored.is_file()

        records.sweep()

        assert not orphan.exists()
        assert (records.root / str(product_system.id)).is_dir() and stored.is_file() == held
        assert notes.is_file()

    async def test_a_package_that_names_no_protection_reads_unprotected(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        path = records.root / str(product_system.id) / SIDECAR_DIR / "product_system.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        del record["protected"]
        path.write_text(json.dumps(record), encoding="utf-8")
        assert (await storage.get_product_system(product_system.id)).protected is False

    async def test_deletions_survive_a_reopen_of_the_store(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        await storage.delete_product_system(product_system.id, Actor(kind="person", name="Carlos"))
        reopened = FilesystemSystemRecords(records.root)
        kept = await reopened.deletions()
        assert [(r.id, r.name, r.last_hash, r.actor) for r in kept] == [
            (
                product_system.id,
                product_system.name,
                entry.result_hash,
                Actor(kind="person", name="Carlos"),
            )
        ]

    async def test_the_deletion_log_and_its_lock_are_no_product_system(
        self,
        storage: StoredSystems,
        records: FilesystemSystemRecords,
        product_system: ProductSystem,
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        await storage.delete_product_system(product_system.id, AGENT)
        lock = records.root / f"{DELETIONS_LOCK}.lock"
        held = lock.is_file()
        assert (records.root / DELETIONS_FILE).is_file()
        assert record_of(records.root / DELETIONS_FILE, records.root) is None
        assert record_of(lock, records.root) is None

        records.sweep()

        assert lock.is_file() == held
        assert len(await records.deletions()) == 1

    async def test_a_sweep_waits_for_the_lock_of_an_orphan_another_process_holds(
        self, records: FilesystemSystemRecords
    ) -> None:
        orphan = records.root / f"{uuid.uuid4()}.lock"
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_text("", encoding="utf-8")
        holder = (
            "import sys, time\n"
            "from filelock import FileLock\n"
            "with FileLock(sys.argv[1]):\n"
            "    print('held', flush=True)\n"
            "    time.sleep(1.5)\n"
        )
        process = subprocess.Popen(
            [sys.executable, "-c", holder, str(orphan)],
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        assert process.stdout is not None and process.stdout.readline().strip() == "held"

        started = time.monotonic()
        records.sweep()

        assert time.monotonic() - started >= 1.0
        assert not orphan.exists()
        assert process.wait(timeout=10) == 0

    async def test_a_returned_export_appends_one_openlca_entry(
        self, storage: StoredSystems, product_system: ProductSystem, tmp_path: Path
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        stored = await storage.get_product_system(product_system.id)
        zipped = tmp_path / "export.zip"
        export_model_package(stored, zipped, AGENT, storage.resolver)
        exported = tmp_path / "exported"
        unzip_package(zipped, exported)
        process_file = exported / "processes" / f"{stored.processes[0].id}.json"
        document = json.loads(process_file.read_text(encoding="utf-8"))
        document["description"] = "checked in openLCA"
        process_file.write_text(json.dumps(document), encoding="utf-8")
        entry = await storage.return_package(
            product_system.id, exported, Actor(kind="person", name="Carlos")
        )
        assert entry is not None
        assert entry.source == "openlca" and entry.seq == 2
        assert [(c.entity, c.field, c.after) for c in entry.changes] == [
            ("process", "comment", "checked in openLCA")
        ]
        current = await storage.get_product_system(product_system.id)
        assert current.processes[0].comment == "checked in openLCA"


class TestFolderPackages(PackageConformance):
    @pytest.fixture
    def storage(self, tmp_path: Path, resolver: DictResolver) -> StoredSystems:
        return folder_storage(tmp_path / "one", resolver)

    @pytest.fixture
    def other_storage(self, tmp_path: Path, resolver: DictResolver) -> StoredSystems:
        return folder_storage(tmp_path / "other", resolver)


async def test_a_store_written_before_the_cut_opens_unchanged(
    tmp_path: Path, resolver: DictResolver
) -> None:
    root = tmp_path / "stored"
    shutil.copytree(STORED, root)
    records = FilesystemSystemRecords(root)

    head = await records.head(STORED_SYSTEM)
    assert head is not None
    log = await records.log(STORED_SYSTEM)
    assert [entry.message for entry in log] == ["created", "heavier fabric", "half organic yarn"]
    assert head.entry == log[-1] and head.product_system.hash == head.entry.result_hash
    assert head.product_system.parameter("fabric_mass").value == 0.25
    assert head.product_system.parameter("organic_share").value == 0.5

    versions = {
        entry.result_hash: await records.version(STORED_SYSTEM, entry.result_hash) for entry in log
    }
    assert versions[log[0].result_hash].parameter("fabric_mass").value == 0.2
    assert versions[log[1].result_hash].parameter("fabric_mass").value == 0.25
    assert versions[log[2].result_hash].parameter("organic_share").value == 0.5

    requests = await records.requests(STORED_SYSTEM)
    assert [(r.seq, r.message, r.open) for r in requests] == [(1, "too heavy", True)]
    layout = await records.layout(STORED_SYSTEM)
    assert (layout.held["tshirt"].x, layout.held["tshirt"].y) == (10.0, 20.0)

    history = await records.history(STORED_SYSTEM)
    assert history.head == head and history.log == log
    assert history.versions == versions
    assert history.requests == requests and history.layout == layout

    systems = StoredSystems(records, resolver)
    current = await systems.get_product_system(STORED_SYSTEM)
    entry = await systems.put_product_system(
        current.model_copy(update={"notes": "opened"}), AGENT, "opened"
    )
    assert entry.seq == 4 and entry.base_hash == log[-1].result_hash


async def test_a_write_by_another_instance_over_one_directory_is_announced(
    tmp_path: Path, resolver: DictResolver, product_system: ProductSystem
) -> None:
    root = tmp_path / "shared"
    watcher = FilesystemSystemRecords(root)
    writer = folder_storage(root, resolver)
    changes = watcher.changes()
    await writer.put_product_system(product_system, Actor(kind="agent", id="other"), "created")
    change = await asyncio.wait_for(anext(changes), 5)
    assert change.product_system_id == product_system.id
    assert not change.gone


async def _watch_batch(records: FilesystemSystemRecords, batch: set[Path]) -> list[StoreChange]:
    queue: asyncio.Queue[StoreChange] = asyncio.Queue()

    async def batches() -> AsyncIterator[set[Path]]:
        yield batch

    await records._watch(batches(), queue)
    changes = []
    while not queue.empty():
        changes.append(queue.get_nowait())
    return changes


async def test_a_directory_without_its_sidecar_announces_nothing(tmp_path: Path) -> None:
    records = FilesystemSystemRecords(tmp_path / "store")
    system = uuid.uuid4()
    directory = records.root / str(system)
    in_progress = directory / "processes"
    in_progress.mkdir(parents=True)

    assert await _watch_batch(records, {in_progress}) == []

    shutil.rmtree(directory)
    (gone,) = await _watch_batch(records, {directory})
    assert gone.product_system_id == system
    assert gone.gone

    sidecar = directory / SIDECAR_DIR
    sidecar.mkdir(parents=True)
    (present,) = await _watch_batch(records, {sidecar})
    assert present.product_system_id == system
    assert not present.gone


async def test_a_path_outside_the_root_or_naming_no_system_announces_nothing(
    tmp_path: Path,
) -> None:
    records = FilesystemSystemRecords(tmp_path / "store")
    system = uuid.uuid4()
    outside = tmp_path / "elsewhere" / str(system) / SIDECAR_DIR
    outside.mkdir(parents=True)
    token = records.root / "token"
    token.parent.mkdir(parents=True)
    token.write_text("secret", encoding="utf-8")

    for batch in ({outside}, {token}, {records.root}, {records.root / "not-a-system"}):
        assert await _watch_batch(records, batch) == [], batch
