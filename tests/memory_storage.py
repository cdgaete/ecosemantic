"""The records port and the storage port over dictionaries: a second implementation that proves
both ports' consumers, and the one every test of the tool path runs on."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.conformance.systems import BACKGROUNDS, FLOWS
from ecosemantic.model.entities import ProductSystem
from ecosemantic.package.systems import StoredSystems
from ecosemantic.ports.records import (
    Commit,
    Head,
    History,
    held,
    moved,
    stale_requests,
)
from ecosemantic.ports.resolver import Resolver
from ecosemantic.ports.storage import no_product_system, no_version, stale_layout
from ecosemantic.ports.types import (
    DeletionRecord,
    Layout,
    LogEntry,
    ProductSystemSummary,
    Request,
    StoreChange,
)


class MemorySystemRecords:
    """Product systems as the records a store keeps, in dictionaries: the head, the documents its
    commit carried, the log, each version, the requests, the layout and the deletion records."""

    def __init__(self) -> None:
        self._heads: dict[uuid.UUID, Head] = {}
        self._documents: dict[uuid.UUID, dict[str, str]] = {}
        self._logs: dict[uuid.UUID, list[LogEntry]] = {}
        self._versions: dict[uuid.UUID, dict[str, ProductSystem]] = {}
        self._requests: dict[uuid.UUID, list[Request]] = {}
        self._layouts: dict[uuid.UUID, Layout] = {}
        self._deletions: list[DeletionRecord] = []
        self._watchers: set[asyncio.Queue[StoreChange]] = set()

    def _announce(self, product_system_id: uuid.UUID, gone: bool = False) -> None:
        change = StoreChange(product_system_id=product_system_id, gone=gone)
        for queue in self._watchers:
            queue.put_nowait(change)

    def _held(self, product_system_id: uuid.UUID) -> Head:
        head = self._heads.get(product_system_id)
        if head is None:
            raise no_product_system(product_system_id)
        return head

    async def summaries(self) -> list[ProductSystemSummary]:
        return [
            ProductSystemSummary.of(head.product_system)
            for _, head in sorted(self._heads.items(), key=lambda item: str(item[0]))
        ]

    async def head(self, product_system_id: uuid.UUID) -> Head | None:
        kept = self._heads.get(product_system_id)
        return None if kept is None else kept.model_copy(deep=True)

    async def commit(self, commit: Commit) -> None:
        system_id = commit.product_system.id
        current = self._heads.get(system_id)
        if current is None:
            if commit.base is not None:
                raise moved(system_id)
        elif commit.base is None:
            raise held(system_id)
        elif commit.base != current.entry.seq:
            raise moved(system_id)
        self._heads[system_id] = Head(
            product_system=commit.product_system.model_copy(deep=True),
            identities=commit.identities,
            entry=commit.entry,
        )
        self._documents[system_id] = dict(commit.documents)
        self._logs[system_id] = [*self._logs.get(system_id, []), commit.entry]
        self._versions.setdefault(system_id, {})[commit.entry.result_hash] = (
            commit.product_system.model_copy(deep=True)
        )
        self._announce(system_id)

    async def log(self, product_system_id: uuid.UUID) -> list[LogEntry]:
        self._held(product_system_id)
        return list(self._logs[product_system_id])

    async def version(self, product_system_id: uuid.UUID, content_hash: str) -> ProductSystem:
        self._held(product_system_id)
        held_versions = self._versions[product_system_id]
        if content_hash not in held_versions:
            raise no_version(product_system_id, content_hash)
        return held_versions[content_hash].model_copy(deep=True)

    async def requests(self, product_system_id: uuid.UUID) -> list[Request]:
        self._held(product_system_id)
        return list(self._requests.get(product_system_id, []))

    async def put_requests(
        self,
        product_system_id: uuid.UUID,
        requests: list[Request],
        *,
        expected: list[Request],
    ) -> None:
        self._held(product_system_id)
        if self._requests.get(product_system_id, []) != expected:
            raise stale_requests(product_system_id)
        self._requests[product_system_id] = list(requests)
        self._announce(product_system_id)

    async def layout(self, product_system_id: uuid.UUID) -> Layout:
        self._held(product_system_id)
        return self._layouts.get(product_system_id, Layout()).model_copy(deep=True)

    async def put_layout(
        self, product_system_id: uuid.UUID, layout: Layout, *, expected: Layout | None
    ) -> Layout:
        self._held(product_system_id)
        if expected is not None and self._layouts.get(product_system_id, Layout()) != expected:
            raise stale_layout(product_system_id)
        self._layouts[product_system_id] = layout.model_copy(deep=True)
        self._announce(product_system_id)
        return layout

    async def delete(
        self, product_system_id: uuid.UUID, record: DeletionRecord, *, base: int
    ) -> None:
        head = self._held(product_system_id)
        if head.entry.seq != base:
            raise moved(product_system_id)
        self._deletions.append(record)
        del self._heads[product_system_id]
        del self._documents[product_system_id]
        del self._logs[product_system_id]
        del self._versions[product_system_id]
        self._requests.pop(product_system_id, None)
        self._layouts.pop(product_system_id, None)
        self._announce(product_system_id, gone=True)

    async def deletions(self) -> list[DeletionRecord]:
        return list(self._deletions)

    async def history(self, product_system_id: uuid.UUID) -> History:
        head = self._held(product_system_id)
        return History(
            head=head,
            documents=dict(self._documents.get(product_system_id, {})),
            log=list(self._logs[product_system_id]),
            versions=dict(self._versions.get(product_system_id, {})),
            requests=list(self._requests.get(product_system_id, [])),
            layout=self._layouts.get(product_system_id, Layout()),
        )

    async def adopt(self, history: History) -> None:
        system_id = history.head.product_system.id
        if system_id in self._heads:
            raise held(system_id)
        self._heads[system_id] = history.head
        self._documents[system_id] = dict(history.documents)
        self._logs[system_id] = list(history.log)
        self._versions[system_id] = dict(history.versions)
        self._requests[system_id] = list(history.requests)
        self._layouts[system_id] = history.layout
        self._announce(system_id)

    def changes(self) -> AsyncIterator[StoreChange]:
        queue: asyncio.Queue[StoreChange] = asyncio.Queue()
        self._watchers.add(queue)

        async def iterate() -> AsyncIterator[StoreChange]:
            try:
                while True:
                    yield await queue.get()
            finally:
                self._watchers.discard(queue)

        return iterate()


class MemoryStorage(StoredSystems):
    """The storage port over the records of one store in memory. Without a resolver it resolves
    the references of the `product_system` fixture; a store whose product systems name another
    database is given its host's resolver."""

    def __init__(self, resolver: Resolver | None = None) -> None:
        super().__init__(
            MemorySystemRecords(),
            DictResolver(BACKGROUNDS, FLOWS) if resolver is None else resolver,
        )
