"""The records port's contract. Subclass with a `records` fixture that yields an empty store and
the `resolver` fixture `ecosemantic.conformance.fixtures` provides, which every commit it builds
renders through."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

import pytest

from ecosemantic.errors import Conflict
from ecosemantic.model.entities import Actor, ProductSystem
from ecosemantic.package.package import commit_of
from ecosemantic.ports.records import (
    Commit,
    Head,
    History,
    held,
    moved,
    stale_requests,
)
from ecosemantic.ports.resolver import Resolver
from ecosemantic.ports.storage import stale_layout
from ecosemantic.ports.types import (
    DeletionRecord,
    Layout,
    Request,
    Spot,
)

AGENT = Actor(kind="agent", id="claude")
PERSON = Actor(kind="person", name="Carlos")
AT = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)


def commit_for(state: ProductSystem, resolver: Resolver, head: Head | None = None) -> Commit:
    """A commit as the service hands one to a store: the package `commit_of` renders for this
    state at the fixed time, chained on `head` when the test writes a system it holds."""
    return commit_of(head, state, AGENT, "written", "mcp", resolver, None, now=AT)


def head_of(commit: Commit) -> Head:
    return Head(
        product_system=commit.product_system, identities=commit.identities, entry=commit.entry
    )


def request_of(seq: int, at_hash: str) -> Request:
    return Request(
        id=uuid.uuid5(uuid.NAMESPACE_OID, f"request {seq}"),
        seq=seq,
        timestamp=AT,
        actor=PERSON,
        kind="return",
        at_hash=at_hash,
        message=f"request {seq}",
    )


def deletion_of(state: ProductSystem) -> DeletionRecord:
    return DeletionRecord(
        id=state.id,
        name=state.name,
        database=state.database,
        last_hash=state.hash,
        actor=AGENT,
        timestamp=AT,
    )


class SystemRecordsConformance:
    async def test_the_head_of_a_system_not_held_is_none(self, records) -> None:
        assert await records.head(uuid.uuid4()) is None

    async def test_a_commit_on_a_moved_head_conflicts(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        await records.commit(commit_for(product_system, resolver))
        moved_on = commit_for(
            product_system.model_copy(update={"notes": "again"}), resolver
        ).model_copy(update={"base": 7})
        with pytest.raises(Conflict) as raised:
            await records.commit(moved_on)
        assert str(raised.value) == str(moved(product_system.id))

    async def test_a_new_system_committed_twice_conflicts(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        await records.commit(commit_for(product_system, resolver))
        with pytest.raises(Conflict) as raised:
            await records.commit(
                commit_for(product_system.model_copy(update={"notes": "again"}), resolver)
            )
        assert str(raised.value) == str(held(product_system.id))

    async def test_requests_read_before_another_write_conflict(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        committed = commit_for(product_system, resolver)
        await records.commit(committed)
        written = [request_of(1, committed.entry.result_hash)]
        await records.put_requests(product_system.id, written, expected=[])
        with pytest.raises(Conflict) as raised:
            await records.put_requests(product_system.id, written, expected=[])
        assert str(raised.value) == str(stale_requests(product_system.id))
        assert await records.requests(product_system.id) == written

    async def test_a_stale_layout_conflicts(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        await records.commit(commit_for(product_system, resolver))
        code = product_system.processes[0].code
        placed = Layout(held={code: Spot(x=1.0, y=2.0)})
        await records.put_layout(product_system.id, placed, expected=None)
        with pytest.raises(Conflict) as raised:
            await records.put_layout(product_system.id, Layout(), expected=Layout())
        assert str(raised.value) == str(stale_layout(product_system.id))
        assert await records.layout(product_system.id) == placed

    async def test_a_deletion_on_a_moved_head_conflicts(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        committed = commit_for(product_system, resolver)
        await records.commit(committed)
        with pytest.raises(Conflict) as raised:
            await records.delete(product_system.id, deletion_of(committed.product_system), base=2)
        assert str(raised.value) == str(moved(product_system.id))
        assert await records.head(product_system.id) == head_of(committed)

    async def test_a_deletion_removes_the_system_and_keeps_its_record(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        committed = commit_for(product_system, resolver)
        await records.commit(committed)
        kept = deletion_of(committed.product_system)
        await records.delete(product_system.id, kept, base=1)
        assert await records.head(product_system.id) is None
        assert await records.deletions() == [kept]

    async def test_an_adoption_keeps_the_history_whole(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        committed = commit_for(product_system, resolver)
        state = committed.product_system
        history = History(
            head=head_of(committed),
            documents=dict(committed.documents),
            log=[committed.entry],
            versions={committed.entry.result_hash: state},
            requests=[request_of(1, committed.entry.result_hash)],
            layout=Layout(held={state.processes[0].code: Spot(x=1.0, y=2.0)}),
        )
        await records.adopt(history)
        assert await records.head(state.id) == history.head
        assert await records.log(state.id) == history.log
        assert await records.version(state.id, committed.entry.result_hash) == state
        assert await records.requests(state.id) == history.requests
        assert await records.layout(state.id) == history.layout
        assert await records.history(state.id) == history

    async def test_an_adoption_of_a_held_system_conflicts(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        committed = commit_for(product_system, resolver)
        await records.commit(committed)
        history = History(
            head=head_of(committed),
            documents=dict(committed.documents),
            log=[committed.entry],
            versions={committed.entry.result_hash: committed.product_system},
            requests=[],
            layout=Layout(),
        )
        with pytest.raises(Conflict) as raised:
            await records.adopt(history)
        assert str(raised.value) == str(held(product_system.id))

    async def test_a_commit_that_keeps_the_hash_replaces_its_version(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        first = commit_for(product_system, resolver)
        await records.commit(first)
        renamed = product_system.model_copy(
            deep=True,
            update={"name": "cotton t-shirt, renamed", "hash": first.entry.result_hash},
        )
        second = commit_for(renamed, resolver, head_of(first))
        assert second.entry.result_hash == first.entry.result_hash
        await records.commit(second)
        version = await records.version(product_system.id, first.entry.result_hash)
        assert version.name == renamed.name
        assert await records.head(product_system.id) == head_of(second)
        assert [entry.seq for entry in await records.log(product_system.id)] == [1, 2]

    async def test_a_commit_is_announced(
        self, records, product_system: ProductSystem, resolver: Resolver
    ) -> None:
        changes = records.changes()
        await records.commit(commit_for(product_system, resolver))
        change = await asyncio.wait_for(anext(changes), 5)
        assert change.product_system_id == product_system.id
        assert not change.gone
