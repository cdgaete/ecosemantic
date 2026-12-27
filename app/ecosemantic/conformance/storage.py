"""The storage port's contract. Subclass with a `storage` fixture that yields an empty backend."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Actor, Exchange, Process, ProductSystem
from ecosemantic.model.refs import BackgroundRef, ForegroundRef, SystemRef
from ecosemantic.package.log import verify_chain
from ecosemantic.package.package import unzip_package
from ecosemantic.ports.storage import no_product_system, no_version
from ecosemantic.ports.types import Layout, Outcome, RequestDraft, Spot

AGENT = Actor(kind="agent", id="claude")
PERSON = Actor(kind="person", name="Carlos")


def _treating(product_system: ProductSystem) -> ProductSystem:
    """The fixture with a treatment of its own, a waste sent to it and an avoided product."""
    out = product_system.model_copy(deep=True)
    supplier = next(
        e.input
        for process in out.processes
        for e in process.exchanges
        if isinstance(e.input, BackgroundRef)
    )
    sink = Process(
        id=uuid.uuid4(),
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        location="GLO",
        reference_product="scrap",
        treats_waste=True,
        exchanges=[
            Exchange(
                id=uuid.uuid4(),
                type="production",
                name="scrap",
                amount=1.0,
                unit="kilogram",
            )
        ],
    )
    out.processes.append(sink)
    yarn = out.process("yarn")
    yarn.exchanges.append(
        Exchange(
            id=uuid.uuid4(),
            type="waste",
            name="scrap sent",
            amount=1.0,
            unit="kilogram",
            input=ForegroundRef(code="sink"),
        )
    )
    yarn.exchanges.append(
        Exchange(
            id=uuid.uuid4(),
            type="product",
            name="cotton avoided",
            amount=0.5,
            unit="kilogram",
            input=supplier,
            avoided=True,
        )
    )
    return out


class StorageConformance:
    @pytest.mark.parametrize("named", ["../versions/{}", "./{}", "x/../{}"])
    async def test_a_version_is_named_by_its_hash_and_by_no_path_to_it(
        self, storage, product_system: ProductSystem, named: str
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        path = named.format(entry.result_hash)
        with pytest.raises(NotFound) as raised:
            await storage.get_version(product_system.id, path)
        assert str(raised.value) == str(no_version(product_system.id, path))

    async def test_empty_store_lists_nothing(self, storage) -> None:
        assert await storage.list_product_systems() == []

    async def test_first_write_is_entry_one(self, storage, product_system: ProductSystem) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        assert entry.seq == 1 and entry.base_hash is None
        stored = await storage.get_product_system(product_system.id)
        assert stored.hash == entry.result_hash
        summaries = await storage.list_product_systems()
        assert [s.id for s in summaries] == [product_system.id]
        assert summaries[0].hash == entry.result_hash

    async def test_stale_write_conflicts(self, storage, product_system: ProductSystem) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        stored = await storage.get_product_system(product_system.id)
        stale = product_system.model_copy(deep=True, update={"hash": "0" * 64})
        stale.parameters[1].value = 0.12
        with pytest.raises(Conflict) as raised:
            await storage.put_product_system(stale, AGENT, "stale")
        assert str(raised.value) == (
            f"product system {product_system.id} is at {stored.hash}, "
            f"the write is based on {stale.hash}"
        )

    async def test_a_write_that_claims_a_base_for_a_new_system_names_it(
        self, storage, product_system: ProductSystem
    ) -> None:
        product_system.hash = "0" * 64
        with pytest.raises(Conflict) as raised:
            await storage.put_product_system(product_system, AGENT, "created")
        assert str(raised.value) == (
            f"no product system {product_system.id} is stored, "
            f"yet the write claims base {product_system.hash}"
        )

    async def test_a_write_with_no_base_over_a_stored_system_names_the_stored_base(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        again = product_system.model_copy(deep=True, update={"hash": None})
        with pytest.raises(Conflict) as raised:
            await storage.put_product_system(again, AGENT, "again")
        assert str(raised.value) == (
            f"product system {product_system.id} is stored already, at {entry.result_hash}; "
            "a write that names no base adds a new system only"
        )

    async def test_an_unknown_product_system_is_not_found_by_its_id(self, storage) -> None:
        unknown = uuid.uuid4()
        with pytest.raises(NotFound) as raised:
            await storage.get_product_system(unknown)
        assert str(raised.value) == str(no_product_system(unknown))

    async def test_an_unknown_version_is_not_found_by_its_hash(
        self, storage, product_system: ProductSystem
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        with pytest.raises(NotFound) as raised:
            await storage.get_version(product_system.id, "f" * 64)
        assert str(raised.value) == str(no_version(product_system.id, "f" * 64))

    async def test_a_write_linking_a_system_the_store_does_not_hold_names_the_system(
        self, storage, product_system: ProductSystem
    ) -> None:
        unknown = uuid.uuid4()
        exchange = next(
            e
            for p in product_system.processes
            for e in p.exchanges
            if isinstance(e.input, ForegroundRef)
        )
        exchange.input = SystemRef(product_system_id=unknown, at_hash="e" * 64)
        with pytest.raises(NotFound) as raised:
            await storage.put_product_system(product_system, AGENT, "linking")
        assert str(raised.value) == str(no_product_system(unknown))

    async def test_a_write_linking_a_stored_system_at_a_hash_it_lacks_names_the_version(
        self, storage, product_system: ProductSystem
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        linking = product_system.model_copy(deep=True, update={"id": uuid.uuid4(), "hash": None})
        exchange = next(
            e for p in linking.processes for e in p.exchanges if isinstance(e.input, ForegroundRef)
        )
        exchange.input = SystemRef(product_system_id=product_system.id, at_hash="e" * 64)
        with pytest.raises(NotFound) as raised:
            await storage.put_product_system(linking, AGENT, "linking")
        assert str(raised.value) == str(no_version(product_system.id, "e" * 64))

    async def test_a_system_read_after_it_is_put_is_the_state_put(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        stored = await storage.get_product_system(product_system.id)
        assert stored.model_dump(exclude={"hash"}) == product_system.model_dump(exclude={"hash"})
        assert stored.hash == entry.result_hash
        version = await storage.get_version(product_system.id, stored.hash)
        assert version.model_dump() == stored.model_dump()

    async def test_current_write_appends_and_keeps_versions(
        self, storage, product_system: ProductSystem
    ) -> None:
        first = await storage.put_product_system(product_system, AGENT, "created")
        current = await storage.get_product_system(product_system.id)
        current.parameters[1].value = 0.12
        second = await storage.put_product_system(current, AGENT, "waste rate")
        assert second.seq == 2 and second.base_hash == first.result_hash
        log = await storage.log(product_system.id)
        verify_chain(log)
        assert [e.seq for e in log] == [1, 2]
        old = await storage.get_version(product_system.id, first.result_hash)
        assert old.parameters[1].value == 0.1
        with pytest.raises(NotFound):
            await storage.get_version(product_system.id, "0" * 64)

    async def test_delete_then_not_found(self, storage, product_system: ProductSystem) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        await storage.delete_product_system(product_system.id, AGENT)
        with pytest.raises(NotFound):
            await storage.get_product_system(product_system.id)
        with pytest.raises(NotFound):
            await storage.delete_product_system(product_system.id, AGENT)

    async def test_unknown_project_is_not_found(self, storage) -> None:
        with pytest.raises(NotFound):
            await storage.get_product_system(uuid.uuid4())
        with pytest.raises(NotFound):
            await storage.log(uuid.uuid4())

    async def test_a_write_records_its_source(self, storage, product_system: ProductSystem) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "imported", source="import")
        assert entry.source == "import"
        assert (await storage.log(product_system.id))[0].source == "import"

    async def test_a_request_gets_the_next_seq_and_is_open(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        first = await storage.post_request(
            product_system.id,
            RequestDraft(
                actor=PERSON, kind="return", at_hash=entry.result_hash, message="too heavy"
            ),
        )
        second = await storage.post_request(
            product_system.id,
            RequestDraft(
                actor=PERSON, kind="approve", at_hash=entry.result_hash, message="looks right"
            ),
        )
        assert (first.seq, second.seq) == (1, 2)
        assert first.open and not second.open
        opened = await storage.list_requests(product_system.id, open_only=True)
        assert [r.id for r in opened] == [first.id]
        assert len(await storage.list_requests(product_system.id)) == 2

    async def test_resolving_closes_a_request_once(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        request = await storage.post_request(
            product_system.id,
            RequestDraft(actor=PERSON, kind="return", at_hash=entry.result_hash, message="x"),
        )
        outcome = Outcome(
            timestamp=datetime.now(UTC), actor=AGENT, resolution="overridden", message="kept"
        )
        resolved = await storage.resolve_request(product_system.id, request.id, outcome)
        assert resolved.outcome == outcome and not resolved.open
        assert await storage.list_requests(product_system.id, open_only=True) == []
        with pytest.raises(Conflict):
            await storage.resolve_request(product_system.id, request.id, outcome)
        with pytest.raises(NotFound):
            await storage.resolve_request(product_system.id, uuid.uuid4(), outcome)

    async def test_an_approval_is_never_resolved(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        approval = await storage.post_request(
            product_system.id,
            RequestDraft(actor=PERSON, kind="approve", at_hash=entry.result_hash, message="ok"),
        )
        outcome = Outcome(
            timestamp=datetime.now(UTC), actor=AGENT, resolution="accepted", message="x"
        )
        with pytest.raises(Invalid):
            await storage.resolve_request(product_system.id, approval.id, outcome)

    async def test_requests_of_an_unknown_system_are_not_found(self, storage) -> None:
        draft = RequestDraft(actor=PERSON, kind="return", at_hash="0" * 64, message="x")
        with pytest.raises(NotFound):
            await storage.post_request(uuid.uuid4(), draft)
        with pytest.raises(NotFound):
            await storage.list_requests(uuid.uuid4())

    async def test_two_concurrent_requests_both_land(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        drafts = [
            RequestDraft(actor=PERSON, kind="return", at_hash=entry.result_hash, message=m)
            for m in ("too heavy", "wrong unit")
        ]
        posted = await asyncio.gather(
            *(storage.post_request(product_system.id, draft) for draft in drafts)
        )
        kept = await storage.list_requests(product_system.id)
        assert sorted(kept, key=lambda r: r.seq) == sorted(posted, key=lambda r: r.seq)
        assert [r.seq for r in kept] == [1, 2]

    async def test_deleting_a_system_deletes_its_requests(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        await storage.post_request(
            product_system.id,
            RequestDraft(actor=PERSON, kind="return", at_hash=entry.result_hash, message="x"),
        )
        await storage.delete_product_system(product_system.id, AGENT)
        with pytest.raises(NotFound):
            await storage.list_requests(product_system.id)

    async def test_a_deletion_records_the_system_its_state_and_who_made_it(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        stored = await storage.get_product_system(product_system.id)
        before = datetime.now(UTC)
        await storage.delete_product_system(product_system.id, PERSON)
        records = await storage.deletions()
        assert len(records) == 1
        record = records[0]
        assert record.id == stored.id
        assert record.name == stored.name
        assert record.database == stored.database
        assert record.last_hash == entry.result_hash
        assert record.actor == PERSON
        assert before <= record.timestamp <= datetime.now(UTC)

    async def test_deletions_are_oldest_first(self, storage, product_system: ProductSystem) -> None:
        second = product_system.model_copy(deep=True, update={"id": uuid.uuid4(), "hash": None})
        await storage.put_product_system(product_system, AGENT, "created")
        await storage.put_product_system(second, AGENT, "created")
        await storage.delete_product_system(second.id, AGENT)
        await storage.delete_product_system(product_system.id, AGENT)
        assert [record.id for record in await storage.deletions()] == [second.id, product_system.id]

    async def test_a_store_that_deleted_nothing_lists_no_deletion(self, storage) -> None:
        assert await storage.deletions() == []

    async def test_a_stored_system_reads_unprotected_and_keeps_its_protection(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        stored = await storage.get_product_system(product_system.id)
        assert stored.protected is False
        assert (await storage.list_product_systems())[0].protected is False
        protected = stored.model_copy(deep=True, update={"protected": True})
        await storage.put_product_system(protected, AGENT, "protected")
        back = await storage.get_product_system(product_system.id)
        assert back.protected is True
        assert back.hash == entry.result_hash
        assert (await storage.list_product_systems())[0].protected is True

    async def test_a_write_announces_the_system(
        self, storage, product_system: ProductSystem
    ) -> None:
        changes = storage.changes()
        await storage.put_product_system(product_system, AGENT, "created")
        change = await asyncio.wait_for(anext(changes), 5)
        assert change.product_system_id == product_system.id
        assert not change.gone

    async def test_a_delete_announces_the_system_gone(
        self, storage, product_system: ProductSystem
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        changes = storage.changes()
        await storage.delete_product_system(product_system.id, AGENT)
        change = await asyncio.wait_for(anext(changes), 5)
        assert change.product_system_id == product_system.id
        assert change.gone

    async def test_a_stored_system_starts_with_nothing_held(
        self, storage, product_system: ProductSystem
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        assert (await storage.get_layout(product_system.id)).held == {}

    async def test_an_arrangement_reads_back_and_leaves_the_hash_alone(
        self, storage, product_system: ProductSystem
    ) -> None:
        entry = await storage.put_product_system(product_system, AGENT, "created")
        code = product_system.processes[0].code
        await storage.put_layout(
            product_system.id, Layout(held={code: Spot(x=10.0, y=20.0)}), expected=None
        )
        stored = await storage.get_layout(product_system.id)
        assert stored.held[code].x == 10.0 and stored.held[code].y == 20.0
        # placing a card is not an edit: no entry, and the same hash
        assert [e.seq for e in await storage.log(product_system.id)] == [entry.seq]
        assert (await storage.get_product_system(product_system.id)).hash == entry.result_hash

    async def test_a_layout_written_over_a_stale_read_is_refused(
        self, storage, product_system: ProductSystem
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        code = product_system.processes[0].code
        first = Layout(held={code: Spot(x=1.0, y=2.0)})
        await storage.put_layout(product_system.id, first, expected=None)
        with pytest.raises(Conflict) as raised:
            await storage.put_layout(
                product_system.id, Layout(held={code: Spot(x=3.0, y=4.0)}), expected=Layout()
            )
        assert str(raised.value) == (
            f"the layout of {product_system.id} changed since it was read; read it again"
        )
        assert await storage.get_layout(product_system.id) == first

    async def test_a_layout_written_without_an_expected_one_replaces_any(
        self, storage, product_system: ProductSystem
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        code = product_system.processes[0].code
        await storage.put_layout(
            product_system.id, Layout(held={code: Spot(x=1.0, y=2.0)}), expected=None
        )
        second = Layout(held={code: Spot(x=3.0, y=4.0)})
        assert await storage.put_layout(product_system.id, second, expected=None) == second
        assert await storage.get_layout(product_system.id) == second


class PackageConformance:
    async def test_a_package_leaves_and_returns_whole(
        self, storage, other_storage, product_system: ProductSystem, tmp_path: Path
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        stored = await storage.get_product_system(product_system.id)
        zipped = tmp_path / "p.zip"
        await storage.export_package(product_system.id, zipped)
        assert await other_storage.restore_package(zipped) == "added"
        back = await other_storage.get_product_system(product_system.id)
        assert back.hash == stored.hash
        assert await other_storage.log(product_system.id) == await storage.log(product_system.id)
        assert await other_storage.restore_package(zipped) == "unchanged"

    async def test_a_package_return_that_changes_nothing_writes_no_entry(
        self, storage, product_system: ProductSystem, tmp_path: Path
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        stored = await storage.get_product_system(product_system.id)
        zipped = tmp_path / "p.zip"
        await storage.export_package(product_system.id, zipped)
        exported = tmp_path / "exported"
        unzip_package(zipped, exported)
        assert await storage.return_package(product_system.id, exported, PERSON) is None
        assert [entry.seq for entry in await storage.log(product_system.id)] == [1]
        assert (await storage.get_product_system(product_system.id)).hash == stored.hash

    async def test_a_treating_system_returns_whole_and_keeps_its_versions(
        self, storage, product_system: ProductSystem, tmp_path: Path
    ) -> None:
        system = _treating(product_system)
        entry = await storage.put_product_system(system, AGENT, "created")
        stored = await storage.get_product_system(system.id)
        assert stored.model_dump(exclude={"hash"}) == system.model_dump(exclude={"hash"})
        assert [e.seq for e in await storage.log(system.id)] == [1]
        original = await storage.get_version(system.id, stored.hash)
        assert original.model_dump() == stored.model_dump()
        zipped = tmp_path / "treating.zip"
        await storage.export_package(system.id, zipped)
        exported = tmp_path / "exported"
        unzip_package(zipped, exported)
        assert await storage.return_package(system.id, exported, PERSON) is None
        assert [e.seq for e in await storage.log(system.id)] == [entry.seq]
        process_file = exported / "processes" / f"{stored.processes[0].id}.json"
        document = json.loads(process_file.read_text(encoding="utf-8"))
        document["exchanges"][4]["amount"] = 0.2
        process_file.write_text(json.dumps(document), encoding="utf-8")
        changed = await storage.return_package(system.id, exported, PERSON)
        assert changed is not None and changed.seq == 2
        assert [(c.entity, c.field, c.after) for c in changed.changes] == [
            ("exchange", "amount", 0.2)
        ]
        current = await storage.get_product_system(system.id)
        assert current.hash == changed.result_hash
        assert (await storage.get_version(system.id, current.hash)).model_dump() == (
            current.model_dump()
        )
        assert (await storage.get_version(system.id, stored.hash)).model_dump() == (
            stored.model_dump()
        )

    async def test_a_return_that_changes_nothing_writes_no_entry_out_of_id_order(
        self, storage, product_system: ProductSystem, tmp_path: Path
    ) -> None:
        out_of_order = product_system.model_copy(
            deep=True, update={"processes": list(reversed(product_system.processes))}
        )
        entry = await storage.put_product_system(out_of_order, AGENT, "created")
        kept = await storage.get_product_system(product_system.id)
        assert [process.code for process in kept.processes] == [
            process.code for process in out_of_order.processes
        ]
        zipped = tmp_path / "p.zip"
        await storage.export_package(product_system.id, zipped)
        exported = tmp_path / "exported"
        unzip_package(zipped, exported)
        assert await storage.return_package(product_system.id, exported, PERSON) is None
        assert [e.seq for e in await storage.log(product_system.id)] == [entry.seq]

    async def test_a_diverged_package_conflicts_naming_both_states(
        self, storage, other_storage, product_system: ProductSystem, tmp_path: Path
    ) -> None:
        await storage.put_product_system(product_system, AGENT, "created")
        zipped = tmp_path / "p.zip"
        await storage.export_package(product_system.id, zipped)
        await other_storage.restore_package(zipped)
        edited = (await other_storage.get_product_system(product_system.id)).model_copy(deep=True)
        edited.parameters[0].value = 0.3
        entry = await other_storage.put_product_system(edited, AGENT, "diverge")
        with pytest.raises(Conflict, match=entry.result_hash):
            await other_storage.restore_package(zipped)
