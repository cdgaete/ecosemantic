"""The records port over a directory of packages: one package directory per product system."""

from __future__ import annotations

import asyncio
import shutil
import threading
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock

from ecosemantic.backends.filesystem.records import record_of, sweep_locks
from ecosemantic.backends.filesystem.watching import touched
from ecosemantic.files import forget, write_whole
from ecosemantic.model.entities import ProductSystem
from ecosemantic.package.log import read_log
from ecosemantic.package.package import (
    holds_package,
    read_head,
    read_history,
    read_summary,
    read_version,
    write_commit,
    write_history,
)
from ecosemantic.package.requests import read_requests, write_requests
from ecosemantic.package.sidecar import read_layout, write_layout
from ecosemantic.ports.records import (
    DELETION,
    Commit,
    Head,
    History,
    dumped,
    held,
    moved,
    stale_requests,
    stored,
)
from ecosemantic.ports.storage import no_product_system, stale_layout
from ecosemantic.ports.types import (
    DeletionRecord,
    Layout,
    LogEntry,
    ProductSystemSummary,
    Request,
    StoreChange,
)

DELETIONS_FILE = "deletions.jsonl"
DELETIONS_LOCK = "deletions"


def _lines(records: list[DeletionRecord]) -> bytes:
    """The deletion records as JSON lines, each ended, ready to land whole."""
    return "".join(dumped(DELETION, record) + "\n" for record in records).encode("utf-8")


def _kept(path: Path) -> list[DeletionRecord]:
    """Each non-blank line of a deletions file as a record, none when the file does not exist."""
    if not path.is_file():
        return []
    return [
        stored(DELETION, f"{path.name} line {number}", line.encode("utf-8"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if line.strip()
    ]


class FilesystemSystemRecords:
    """Product systems as package directories under one root: the directory is the package, and
    its files are read and written by the package's own readers and writers."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._thread_locks: dict[str, threading.Lock] = {}
        self._thread_locks_guard = threading.Lock()

    def _thread_lock(self, name: str) -> threading.Lock:
        with self._thread_locks_guard:
            return self._thread_locks.setdefault(name, threading.Lock())

    @contextmanager
    def _locked(self, name: str) -> Iterator[FileLock]:
        """The file lock of one product system, taken after that system's lock of this process:
        a thread here waits on the thread lock and wakes when it is released, so only another
        process's hold makes it poll the file."""
        with self._thread_lock(name):
            self.root.mkdir(parents=True, exist_ok=True)
            lock = FileLock(self.root / f"{name}.lock")
            with lock:
                yield lock

    def _package(self, product_system_id: uuid.UUID) -> Path:
        """The folder of a stored product system; no_product_system for one this store does not
        hold."""
        path = self.root / str(product_system_id)
        if not holds_package(path):
            raise no_product_system(product_system_id)
        return path

    @contextmanager
    def _held(self, product_system_id: uuid.UUID) -> Iterator[Path]:
        """The folder of a stored product system under its lock; a system the store does not
        hold is refused before a lock is made for it, and again once the lock is held."""
        self._package(product_system_id)
        with self._locked(str(product_system_id)):
            yield self._package(product_system_id)

    def sweep(self) -> None:
        """Remove the lock file of every product system this store does not hold."""
        sweep_locks(self.root)

    def _list(self) -> list[ProductSystemSummary]:
        if not self.root.is_dir():
            return []
        summaries = []
        for path in sorted(self.root.iterdir()):
            if not holds_package(path):
                continue
            with self._locked(path.name):
                summaries.append(read_summary(path))
        return summaries

    def _head(self, product_system_id: uuid.UUID) -> Head | None:
        path = self.root / str(product_system_id)
        if not holds_package(path):
            return None
        with self._locked(str(product_system_id)):
            return read_head(path) if holds_package(path) else None

    def _commit(self, commit: Commit) -> None:
        product_system_id = commit.product_system.id
        name = str(product_system_id)
        if commit.base is None:
            with self._locked(name):
                if holds_package(self.root / name):
                    raise held(product_system_id)
                write_commit(self.root / name, commit)
            return
        with self._locked(name):
            path = self.root / name
            if not holds_package(path) or read_head(path).entry.seq != commit.base:
                raise moved(product_system_id)
            write_commit(path, commit)

    def _history(self, product_system_id: uuid.UUID) -> History:
        with self._held(product_system_id) as root:
            return read_history(root)

    def _log(self, product_system_id: uuid.UUID) -> list[LogEntry]:
        with self._held(product_system_id) as root:
            return read_log(root)

    def _version(self, product_system_id: uuid.UUID, content_hash: str) -> ProductSystem:
        with self._held(product_system_id) as root:
            return read_version(root, product_system_id, content_hash)

    def _requests(self, product_system_id: uuid.UUID) -> list[Request]:
        with self._held(product_system_id) as root:
            return read_requests(root)

    def _put_requests(
        self,
        product_system_id: uuid.UUID,
        requests: list[Request],
        expected: list[Request],
    ) -> None:
        with self._held(product_system_id) as root:
            if read_requests(root) != expected:
                raise stale_requests(product_system_id)
            write_requests(root, requests)

    def _layout(self, product_system_id: uuid.UUID) -> Layout:
        with self._held(product_system_id) as root:
            return read_layout(root)

    def _put_layout(
        self, product_system_id: uuid.UUID, layout: Layout, expected: Layout | None
    ) -> Layout:
        with self._held(product_system_id) as root:
            if expected is not None and read_layout(root) != expected:
                raise stale_layout(product_system_id)
            write_layout(root, layout)
            return layout

    def _delete(self, product_system_id: uuid.UUID, record: DeletionRecord, *, base: int) -> None:
        self._package(product_system_id)
        with self._locked(str(product_system_id)) as lock:
            root = self._package(product_system_id)
            if read_head(root).entry.seq != base:
                raise moved(product_system_id)
            shutil.rmtree(root)
            forget(lock)
        with self._locked(DELETIONS_LOCK):
            path = self.root / DELETIONS_FILE
            write_whole(path, _lines([*_kept(path), record]))

    def _deletions(self) -> list[DeletionRecord]:
        with self._locked(DELETIONS_LOCK):
            return _kept(self.root / DELETIONS_FILE)

    def _adopt(self, history: History) -> None:
        product_system_id = history.head.product_system.id
        name = str(product_system_id)
        with self._locked(name):
            path = self.root / name
            if holds_package(path):
                raise held(product_system_id)
            write_history(path, history)

    def _owner(self, path: Path) -> uuid.UUID | None:
        """The product system a written path belongs to, or none for a path that names no
        system: the lock files, the deletions file, the token, the activity directory."""
        return record_of(path, self.root)

    async def _watch(
        self, batches: AsyncIterator[set[Path]], queue: asyncio.Queue[StoreChange]
    ) -> None:
        async for batch in batches:
            owners = {owner for path in batch if (owner := self._owner(path)) is not None}
            for owner in sorted(owners, key=str):
                directory = self.root / str(owner)
                if directory.is_dir() and not holds_package(directory):
                    continue
                queue.put_nowait(StoreChange(product_system_id=owner, gone=not directory.is_dir()))

    def changes(self) -> AsyncIterator[StoreChange]:
        """What any process wrote under the root, from the moment this is called: the watch is
        armed eagerly, so a write between this call and the first read is announced."""
        queue: asyncio.Queue[StoreChange] = asyncio.Queue()
        watching = asyncio.create_task(self._watch(touched(self.root), queue))

        async def iterate() -> AsyncIterator[StoreChange]:
            try:
                while True:
                    yield await queue.get()
            finally:
                watching.cancel()

        return iterate()

    async def summaries(self) -> list[ProductSystemSummary]:
        return await asyncio.to_thread(self._list)

    async def head(self, product_system_id: uuid.UUID) -> Head | None:
        return await asyncio.to_thread(self._head, product_system_id)

    async def commit(self, commit: Commit) -> None:
        await asyncio.to_thread(self._commit, commit)

    async def log(self, product_system_id: uuid.UUID) -> list[LogEntry]:
        return await asyncio.to_thread(self._log, product_system_id)

    async def version(self, product_system_id: uuid.UUID, content_hash: str) -> ProductSystem:
        return await asyncio.to_thread(self._version, product_system_id, content_hash)

    async def requests(self, product_system_id: uuid.UUID) -> list[Request]:
        return await asyncio.to_thread(self._requests, product_system_id)

    async def put_requests(
        self,
        product_system_id: uuid.UUID,
        requests: list[Request],
        *,
        expected: list[Request],
    ) -> None:
        await asyncio.to_thread(self._put_requests, product_system_id, requests, expected)

    async def layout(self, product_system_id: uuid.UUID) -> Layout:
        return await asyncio.to_thread(self._layout, product_system_id)

    async def put_layout(
        self, product_system_id: uuid.UUID, layout: Layout, *, expected: Layout | None
    ) -> Layout:
        return await asyncio.to_thread(self._put_layout, product_system_id, layout, expected)

    async def delete(
        self, product_system_id: uuid.UUID, record: DeletionRecord, *, base: int
    ) -> None:
        await asyncio.to_thread(self._delete, product_system_id, record, base=base)

    async def deletions(self) -> list[DeletionRecord]:
        return await asyncio.to_thread(self._deletions)

    async def history(self, product_system_id: uuid.UUID) -> History:
        return await asyncio.to_thread(self._history, product_system_id)

    async def adopt(self, history: History) -> None:
        await asyncio.to_thread(self._adopt, history)
