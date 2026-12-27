"""The report records port's contract, and the report port's. Subclass with a `report_records`
fixture that yields an empty records port for the first, and with a `reports` fixture that yields
the report port over it for the second."""

from __future__ import annotations

import asyncio
import hashlib
import struct
import uuid
import zlib
from datetime import UTC, datetime, timedelta

import pytest

from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Actor
from ecosemantic.ports.posted import no_record
from ecosemantic.ports.reports import (
    REPORT_NOUN,
    NamedGroup,
    ProductImageBlock,
    ReportDocument,
    ReportLogEntry,
    SourceRef,
    StoredReport,
    held_report,
    moved_report,
    no_report_image,
    no_report_version,
    report_deleted_already,
    report_is_deleted,
    report_not_deleted,
    summary_of,
)

AGENT = Actor(kind="agent", id="claude")
AT = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
REPORT = uuid.UUID("0f0e0d0c-0b0a-4908-8706-050403020100")
OTHER = uuid.UUID("1f1e1d1c-1b1a-4918-1716-151413121110")
SYSTEM = uuid.UUID("2f2e2d2c-2b2a-4928-2726-252423222120")
HASH = "a" * 64


def report_of(report_id: uuid.UUID = REPORT, *, title: str = "Portfolio 2026") -> ReportDocument:
    """A report pinning one product system at one content hash."""
    return ReportDocument(
        id=report_id,
        title=title,
        sources=[SourceRef(alias="mix", product_system_id=SYSTEM, content_hash=HASH)],
    )


def entry_of(seq: int, *, at: datetime = AT) -> ReportLogEntry:
    """The write a report's log holds at this seq, dated a second after the one before it."""
    return ReportLogEntry(
        seq=seq,
        timestamp=at + timedelta(seconds=seq - 1),
        actor=AGENT,
        message=f"write {seq}",
    )


def record_of(
    document: ReportDocument | None = None, *, writes: int = 1, at: datetime = AT
) -> StoredReport:
    """A stored report of the document, its log holding the first `writes` writes from `at`."""
    return StoredReport(
        document=report_of() if document is None else document,
        log=[entry_of(seq, at=at) for seq in range(1, writes + 1)],
    )


def png_of(width: int = 4, height: int = 4) -> bytes:
    """A PNG whose header states this size and which holds no picture, built from bytes."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        check = zlib.crc32(kind + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", check)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    head = bytes([137, 80, 78, 71, 13, 10, 26, 10])
    return head + chunk(b"IHDR", header) + chunk(b"IEND", b"")


PNG = png_of()


def pictured_report(report_id: uuid.UUID = REPORT) -> ReportDocument:
    """A report whose opening holds one product_image block that names no image."""
    block = ProductImageBlock(id="shot", alt="a red square")
    opening = NamedGroup(id="opening", title="Opening", place="opening", blocks=[block])
    return report_of(report_id).model_copy(update={"groups": [opening]})


class ReportRecordsConformance:
    async def test_an_image_put_is_read_back(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        image = await report_records.put_image(REPORT, PNG)
        assert (image.kind, image.width, image.height) == ("png", 4, 4)
        assert image.sha256 == hashlib.sha256(PNG).hexdigest()
        assert await report_records.image(REPORT, image.sha256) == PNG

    async def test_the_same_content_put_twice_is_one_image(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        first = await report_records.put_image(REPORT, PNG)
        assert await report_records.put_image(REPORT, PNG) == first

    async def test_a_put_on_a_report_the_store_holds_not_is_a_miss(self, report_records) -> None:
        with pytest.raises(NotFound) as raised:
            await report_records.put_image(OTHER, PNG)
        assert str(raised.value) == str(no_record(REPORT_NOUN, OTHER))

    async def test_an_image_the_store_holds_not_is_a_miss(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        with pytest.raises(NotFound) as raised:
            await report_records.image(REPORT, "b" * 64)
        assert str(raised.value) == str(no_report_image(REPORT, "b" * 64))

    async def test_a_commit_with_no_base_adds_the_report(self, report_records) -> None:
        record = record_of()
        await report_records.commit(record, base=None)
        assert await report_records.get(record.document.id) == record

    async def test_a_commit_with_no_base_on_a_held_report_conflicts(self, report_records) -> None:
        record = record_of()
        await report_records.commit(record, base=None)
        with pytest.raises(Conflict) as raised:
            await report_records.commit(record_of(report_of(title="Portfolio 2027")), base=None)
        assert str(raised.value) == str(held_report(record.document.id))

    async def test_a_report_the_store_holds_not_is_a_miss(self, report_records) -> None:
        missing = uuid.uuid4()
        with pytest.raises(NotFound) as raised:
            await report_records.get(missing)
        assert str(raised.value) == str(no_record(REPORT_NOUN, missing))

    async def test_a_commit_on_the_held_seq_replaces_the_report(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        second = record_of(report_of(title="Portfolio 2027"), writes=2)
        await report_records.commit(second, base=1)
        assert await report_records.get(REPORT) == second

    async def test_a_commit_on_another_seq_conflicts(self, report_records) -> None:
        first = record_of()
        await report_records.commit(first, base=None)
        with pytest.raises(Conflict) as raised:
            await report_records.commit(record_of(writes=2), base=2)
        assert str(raised.value) == str(moved_report(REPORT))
        assert await report_records.get(REPORT) == first

    async def test_a_commit_on_a_report_the_store_holds_not_is_a_miss(self, report_records) -> None:
        with pytest.raises(NotFound) as raised:
            await report_records.commit(record_of(), base=1)
        assert str(raised.value) == str(no_record(REPORT_NOUN, REPORT))

    async def test_a_delete_on_a_moved_seq_conflicts(self, report_records) -> None:
        first = record_of()
        await report_records.commit(first, base=None)
        with pytest.raises(Conflict) as raised:
            await report_records.delete(REPORT, base=2)
        assert str(raised.value) == str(moved_report(REPORT))
        assert await report_records.get(REPORT) == first

    async def test_a_delete_on_the_held_seq_removes_the_report(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        await report_records.delete(REPORT, base=1)
        with pytest.raises(NotFound):
            await report_records.get(REPORT)
        with pytest.raises(NotFound):
            await report_records.delete(REPORT, base=1)

    async def test_summaries_answer_the_newest_update_first(self, report_records) -> None:
        early = record_of()
        late = record_of(report_of(OTHER, title="Portfolio 2027"), at=AT + timedelta(hours=1))
        await report_records.commit(early, base=None)
        await report_records.commit(late, base=None)
        summaries = await report_records.summaries()
        assert [summary.id for summary in summaries] == [OTHER, REPORT]
        assert summaries == [summary_of(late), summary_of(early)]

    async def test_a_commit_is_announced(self, report_records) -> None:
        changes = report_records.changes()
        record = record_of()
        await report_records.commit(record, base=None)
        assert await asyncio.wait_for(anext(changes), 5) == record.document.id

    async def test_every_commit_keeps_the_document_it_wrote(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        await report_records.commit(record_of(report_of(title="Portfolio 2027"), writes=2), base=1)
        assert await report_records.version(REPORT, 1) == report_of()
        assert (await report_records.version(REPORT, 2)).title == "Portfolio 2027"

    async def test_a_version_the_store_holds_not_is_a_miss(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        for report_id, seq in ((REPORT, 2), (REPORT, 0), (OTHER, 1)):
            with pytest.raises(NotFound) as raised:
                await report_records.version(report_id, seq)
            assert str(raised.value) == str(no_report_version(report_id, seq))

    async def test_a_refused_commit_keeps_no_version(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        with pytest.raises(Conflict):
            await report_records.commit(record_of(writes=2), base=2)
        with pytest.raises(NotFound):
            await report_records.version(REPORT, 2)

    async def test_a_deleted_record_is_listed_apart(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        await report_records.commit(record_of(report_of(OTHER)), base=None)
        gone = record_of(report_of(OTHER), writes=2).model_copy(update={"deleted": True})
        await report_records.commit(gone, base=1)
        assert [s.id for s in await report_records.summaries()] == [REPORT]
        assert [s.id for s in await report_records.summaries(deleted=True)] == [OTHER]
        assert (await report_records.get(OTHER)).deleted

    async def test_a_delete_removes_every_version(self, report_records) -> None:
        await report_records.commit(record_of(), base=None)
        await report_records.commit(record_of(writes=2), base=1)
        await report_records.delete(REPORT, base=2)
        with pytest.raises(NotFound):
            await report_records.version(REPORT, 1)


class ReportsConformance:
    async def test_a_restored_version_finds_the_image_of_the_block_it_deleted(
        self, reports
    ) -> None:
        await reports.put_report(pictured_report(), AGENT, "wrote the report", base=None)
        image = await reports.put_image(REPORT, PNG)
        pictured = pictured_report().model_copy(update={"images": {"shot": image}})
        await reports.put_report(pictured, AGENT, "set the image of block shot", base=1)
        await reports.put_report(pictured_report(), AGENT, "removed block shot", base=2)
        assert (await reports.get_report(REPORT)).document.images == {}
        restored = await reports.restore_report(REPORT, 2, AGENT, base=3)
        assert restored.document.images == {"shot": image}
        assert restored.document.block("shot")[1].kind == "product_image"
        assert await reports.image(REPORT, image.sha256) == PNG

    async def test_a_delete_for_good_leaves_no_image(self, reports) -> None:
        await reports.put_report(pictured_report(), AGENT, "wrote the report", base=None)
        image = await reports.put_image(REPORT, PNG)
        await reports.delete_report(REPORT, AGENT, base=1)
        await reports.delete_report(REPORT, AGENT, base=2, for_good=True)
        with pytest.raises(NotFound) as raised:
            await reports.image(REPORT, image.sha256)
        assert str(raised.value) == str(no_record(REPORT_NOUN, REPORT))

    async def test_a_put_with_no_base_answers_the_first_entry(self, reports) -> None:
        entry = await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        assert entry.seq == 1 and entry.actor == AGENT
        assert (await reports.get_report(REPORT)).log == [entry]

    async def test_a_put_on_the_held_base_chains_the_log(self, reports) -> None:
        first = await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        second = await reports.put_report(
            report_of(title="Portfolio 2027"), AGENT, "retitled the report", base=1
        )
        assert second.seq == 2
        held = await reports.get_report(REPORT)
        assert held.log == [first, second]
        assert held.document.title == "Portfolio 2027"

    async def test_a_put_on_a_stale_base_conflicts(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        with pytest.raises(Conflict) as raised:
            await reports.put_report(
                report_of(title="Portfolio 2027"), AGENT, "retitled the report", base=3
            )
        assert str(raised.value) == str(moved_report(REPORT))

    async def test_a_delete_keeps_the_report_deleted(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        summary = await reports.delete_report(REPORT, AGENT, base=1)
        assert summary.seq == 2 and summary.updated_by == AGENT
        with pytest.raises(NotFound) as raised:
            await reports.get_report(REPORT)
        assert str(raised.value) == str(report_is_deleted(REPORT))
        assert await reports.list_reports() == []
        assert await reports.list_reports(deleted=True) == [summary]

    async def test_a_write_on_a_deleted_report_is_refused(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        await reports.delete_report(REPORT, AGENT, base=1)
        with pytest.raises(NotFound) as raised:
            await reports.put_report(
                report_of(title="Portfolio 2027"), AGENT, "retitled the report", base=2
            )
        assert str(raised.value) == str(report_is_deleted(REPORT))

    async def test_a_repeated_delete_is_refused(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        await reports.delete_report(REPORT, AGENT, base=1)
        with pytest.raises(Invalid) as raised:
            await reports.delete_report(REPORT, AGENT, base=None)
        assert str(raised.value) == str(report_deleted_already(REPORT))
        [kept] = await reports.list_reports(deleted=True)
        assert kept.seq == 2

    async def test_for_good_removes_only_a_deleted_report(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        with pytest.raises(Invalid) as raised:
            await reports.delete_report(REPORT, AGENT, base=1, for_good=True)
        assert str(raised.value) == str(report_not_deleted(REPORT))
        await reports.delete_report(REPORT, AGENT, base=1)
        [gone] = await reports.list_reports(deleted=True)
        assert await reports.delete_report(REPORT, AGENT, base=2, for_good=True) == gone
        assert await reports.list_reports(deleted=True) == []
        with pytest.raises(NotFound) as raised:
            await reports.get_report(REPORT)
        assert str(raised.value) == str(no_record(REPORT_NOUN, REPORT))

    async def test_a_restore_writes_the_version_as_the_next_one(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        await reports.put_report(report_of(title="Portfolio 2027"), AGENT, "retitled", base=1)
        restored = await reports.restore_report(REPORT, 1, AGENT, base=2)
        assert (restored.seq, restored.log[-1].message) == (3, "restored seq 1")
        held = await reports.get_report(REPORT)
        assert held.document == report_of() == restored.document
        earlier = await reports.get_version(REPORT, 2)
        assert earlier.document.title == "Portfolio 2027" and earlier.log == held.log[:2]

    async def test_a_restore_on_a_moved_base_conflicts(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        await reports.put_report(report_of(title="Portfolio 2027"), AGENT, "retitled", base=1)
        with pytest.raises(Conflict) as raised:
            await reports.restore_report(REPORT, 1, AGENT, base=1)
        assert str(raised.value) == str(moved_report(REPORT))

    async def test_a_restore_brings_a_deleted_report_back(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        await reports.delete_report(REPORT, AGENT, base=1)
        restored = await reports.restore_report(REPORT, None, AGENT, base=2)
        assert (restored.seq, restored.log[-1].message) == (3, "restored the report")
        assert (await reports.get_report(REPORT)).document == report_of()
        assert await reports.list_reports(deleted=True) == []

    async def test_a_restore_names_a_version_of_a_deleted_report(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        await reports.put_report(report_of(title="Portfolio 2027"), AGENT, "retitled", base=1)
        await reports.delete_report(REPORT, AGENT, base=2)
        restored = await reports.restore_report(REPORT, 1, AGENT, base=3)
        assert (restored.seq, restored.log[-1].message) == (4, "restored seq 1")
        held = await reports.get_report(REPORT)
        assert held.document == report_of() and not held.deleted

    async def test_a_restore_of_a_held_report_names_its_seq(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        with pytest.raises(Invalid) as raised:
            await reports.restore_report(REPORT, None, AGENT, base=1)
        assert str(raised.value) == (
            f"report {REPORT} is held; name the seq restore_report brings back"
        )

    async def test_a_version_outside_the_log_is_a_miss(self, reports) -> None:
        await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        for seq in (0, 2):
            with pytest.raises(NotFound) as raised:
                await reports.get_version(REPORT, seq)
            assert str(raised.value) == str(no_report_version(REPORT, seq))
        with pytest.raises(NotFound) as raised:
            await reports.restore_report(REPORT, 2, AGENT, base=1)
        assert str(raised.value) == str(no_report_version(REPORT, 2))
        await reports.delete_report(REPORT, AGENT, base=1)
        with pytest.raises(NotFound) as raised:
            await reports.get_version(REPORT, 1)
        assert str(raised.value) == str(report_is_deleted(REPORT))

    async def test_the_listing_answers_the_summary(self, reports) -> None:
        entry = await reports.put_report(report_of(), AGENT, "wrote the report", base=None)
        listed = await reports.list_reports()
        assert [summary.id for summary in listed] == [REPORT]
        assert listed[0].title == "Portfolio 2026"
        assert listed[0].seq == entry.seq
        assert listed[0].updated_at == entry.timestamp
        assert listed[0].updated_by == AGENT
        assert listed[0].block_count == 0
