"""The storage port over a records port: every rule of saving a product system, held once."""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

from ecosemantic.compute.links import pinned, pins
from ecosemantic.errors import Conflict
from ecosemantic.model.entities import Actor, ProductSystem
from ecosemantic.package.package import (
    commit_of,
    read_history,
    returned,
    unzip_package,
    write_history,
    zip_package,
)
from ecosemantic.package.requests import next_request, resolve
from ecosemantic.ports.records import Head, History, SystemRecords
from ecosemantic.ports.resolver import Resolver
from ecosemantic.ports.storage import no_product_system
from ecosemantic.ports.types import (
    DeletionRecord,
    Layout,
    LogEntry,
    Outcome,
    ProductSystemSummary,
    Request,
    RequestDraft,
    Restored,
    Source,
    StoreChange,
)

ATTEMPTS = 5
RETURNED = "returned from openLCA"


class StoredSystems:
    """The storage port over a records port: it renders the package a save lands, chains the log
    entry, and reads back the state the store will hold, while a store below it keeps records and
    answers on the event loop."""

    def __init__(self, records: SystemRecords, resolver: Resolver) -> None:
        self.records = records
        self.resolver = resolver

    async def _held(self, product_system_id: uuid.UUID) -> Head:
        head = await self.records.head(product_system_id)
        if head is None:
            raise no_product_system(product_system_id)
        return head

    async def _linked(self, product_system: ProductSystem) -> dict[uuid.UUID, ProductSystem]:
        """Each system the document links, as the store holds it at the pin."""
        linked: dict[uuid.UUID, ProductSystem] = {}
        for ref in pins(product_system):
            linked[ref.product_system_id] = await self.records.version(
                ref.product_system_id, pinned(ref)
            )
        return linked

    async def _commit(
        self,
        head: Head | None,
        product_system: ProductSystem,
        actor: Actor,
        message: str,
        source: Source,
    ) -> LogEntry:
        """The write rendered and chained off the loop, then landed by the store."""
        linked = await self._linked(product_system)
        commit = await asyncio.to_thread(
            commit_of, head, product_system, actor, message, source, self.resolver, linked
        )
        await self.records.commit(commit)
        return commit.entry

    async def _post(self, product_system_id: uuid.UUID, draft: RequestDraft) -> Request:
        """The request queued after the last, put over what was read; the put is tried again on
        the Conflict another write raises, at most ATTEMPTS times."""
        attempts = 0
        while True:
            held = await self.records.requests(product_system_id)
            request = next_request(held, draft)
            attempts += 1
            try:
                await self.records.put_requests(product_system_id, [*held, request], expected=held)
            except Conflict:
                if attempts >= ATTEMPTS:
                    raise
                continue
            return request

    async def _resolve(
        self, product_system_id: uuid.UUID, request_id: uuid.UUID, outcome: Outcome
    ) -> Request:
        attempts = 0
        while True:
            held = await self.records.requests(product_system_id)
            queue = resolve(held, request_id, outcome)
            attempts += 1
            try:
                await self.records.put_requests(product_system_id, queue, expected=held)
            except Conflict:
                if attempts >= ATTEMPTS:
                    raise
                continue
            return next(r for r in queue if r.id == request_id)

    async def list_product_systems(self) -> list[ProductSystemSummary]:
        return await self.records.summaries()

    async def get_product_system(self, product_system_id: uuid.UUID) -> ProductSystem:
        return (await self._held(product_system_id)).product_system

    async def get_version(self, product_system_id: uuid.UUID, content_hash: str) -> ProductSystem:
        return await self.records.version(product_system_id, content_hash)

    async def put_product_system(
        self, product_system: ProductSystem, actor: Actor, message: str, source: Source = "mcp"
    ) -> LogEntry:
        head = await self.records.head(product_system.id)
        return await self._commit(head, product_system, actor, message, source)

    async def delete_product_system(self, product_system_id: uuid.UUID, actor: Actor) -> None:
        head = await self._held(product_system_id)
        await self.records.delete(
            product_system_id,
            DeletionRecord(
                id=head.product_system.id,
                name=head.product_system.name,
                database=head.product_system.database,
                last_hash=head.entry.result_hash,
                actor=actor,
                timestamp=datetime.now(UTC),
            ),
            base=head.entry.seq,
        )

    async def deletions(self) -> list[DeletionRecord]:
        return await self.records.deletions()

    async def log(self, product_system_id: uuid.UUID) -> list[LogEntry]:
        return await self.records.log(product_system_id)

    async def get_layout(self, product_system_id: uuid.UUID) -> Layout:
        return await self.records.layout(product_system_id)

    async def put_layout(
        self, product_system_id: uuid.UUID, layout: Layout, *, expected: Layout | None
    ) -> Layout:
        return await self.records.put_layout(product_system_id, layout, expected=expected)

    async def post_request(self, product_system_id: uuid.UUID, draft: RequestDraft) -> Request:
        return await self._post(product_system_id, draft)

    async def list_requests(
        self, product_system_id: uuid.UUID, open_only: bool = False
    ) -> list[Request]:
        queue = await self.records.requests(product_system_id)
        return [r for r in queue if r.open] if open_only else queue

    async def resolve_request(
        self, product_system_id: uuid.UUID, request_id: uuid.UUID, outcome: Outcome
    ) -> Request:
        return await self._resolve(product_system_id, request_id, outcome)

    async def return_package(
        self,
        product_system_id: uuid.UUID,
        exported_root: Path,
        actor: Actor,
        at_entry: int | None = None,
    ) -> LogEntry | None:
        head = await self._held(product_system_id)
        log = await self.records.log(product_system_id)
        after = await asyncio.to_thread(returned, head, log, exported_root, at_entry)
        if after is None:
            return None
        return await self._commit(head, after, actor, RETURNED, "openlca")

    async def export_package(self, product_system_id: uuid.UUID, destination: Path) -> None:
        history = await self.records.history(product_system_id)
        await asyncio.to_thread(write_package_as_zip, history, destination)

    async def restore_package(self, source: Path) -> Restored:
        history = await asyncio.to_thread(read_package_as_history, source)
        head = await self.records.head(history.head.product_system.id)
        if head is not None:
            current = head.product_system.hash
            if current == history.head.product_system.hash:
                return "unchanged"
            raise Conflict(
                f"{history.head.product_system.name} is held at {current}; "
                f"the model package carries {history.head.product_system.hash}"
            )
        await self.records.adopt(history)
        return "added"

    def changes(self) -> AsyncIterator[StoreChange]:
        return self.records.changes()


def write_package_as_zip(history: History, destination: Path) -> None:
    """A whole package directory written from a history and zipped at the destination."""
    with tempfile.TemporaryDirectory() as work:
        package = Path(work) / "package"
        write_history(package, history)
        zip_package(package, destination)


def read_package_as_history(source: Path) -> History:
    """The history a zipped package carries, read from a temporary directory of its files."""
    with tempfile.TemporaryDirectory() as work:
        package = Path(work) / "package"
        unzip_package(source, package)
        return read_history(package)
