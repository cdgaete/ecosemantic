"""The report port over a records port: the log of every write, held once for every store."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Actor
from ecosemantic.ports.images import ReportImage
from ecosemantic.ports.reports import (
    ReportDocument,
    ReportLogEntry,
    ReportRecords,
    ReportSummary,
    StoredReport,
    moved_report,
    next_entry,
    report_deleted_already,
    report_is_deleted,
    report_not_deleted,
    summary_of,
    version_in_log,
)


class StoredReports:
    """The report port over a records port: it chains the log entry of a write onto the record
    the store holds and commits the report the document makes, while the store below it keeps
    records and answers on the event loop.

    A deletion is a write: it keeps the document the report holds, marks the record deleted and
    logs who deleted it, so a restore brings the report back as the next write. A restore writes
    the document of the version it names exactly, pinning and recomputing nothing."""

    def __init__(self, records: ReportRecords) -> None:
        self.records = records

    async def list_reports(self, *, deleted: bool = False) -> list[ReportSummary]:
        return await self.records.summaries(deleted=deleted)

    async def get_report(self, report_id: uuid.UUID) -> StoredReport:
        held = await self.records.get(report_id)
        if held.deleted:
            raise report_is_deleted(report_id)
        return held

    async def get_version(self, report_id: uuid.UUID, seq: int) -> StoredReport:
        held = await self.get_report(report_id)
        version_in_log(held, seq)
        document = await self.records.version(report_id, seq)
        return StoredReport(document=document, log=held.log[:seq])

    async def _held(self, report_id: uuid.UUID, base: int) -> StoredReport:
        """The record the store holds at the base a write names; a report that stands deleted is
        refused, and so is one the store has moved past."""
        held = await self.get_report(report_id)
        if held.seq != base:
            raise moved_report(report_id)
        return held

    async def put_report(
        self, document: ReportDocument, actor: Actor, message: str, *, base: int | None
    ) -> ReportLogEntry:
        held = None if base is None else await self._held(document.id, base)
        entry = next_entry([] if held is None else held.log, actor, message)
        log = [entry] if held is None else [*held.log, entry]
        await self.records.commit(StoredReport(document=document, log=log), base=base)
        return entry

    async def delete_report(
        self,
        report_id: uuid.UUID,
        actor: Actor,
        *,
        base: int | None,
        for_good: bool = False,
    ) -> ReportSummary:
        record = await self.records.get(report_id)
        if base is not None and base != record.seq:
            raise moved_report(report_id)
        if for_good:
            if not record.deleted:
                raise report_not_deleted(report_id)
            await self.records.delete(report_id, base=record.seq)
            return summary_of(record)
        if record.deleted:
            raise report_deleted_already(report_id)
        entry = next_entry(record.log, actor, "deleted the report")
        deleted = StoredReport(document=record.document, log=[*record.log, entry], deleted=True)
        await self.records.commit(deleted, base=record.seq)
        return summary_of(deleted)

    async def restore_report(
        self, report_id: uuid.UUID, seq: int | None, actor: Actor, *, base: int | None
    ) -> StoredReport:
        record = await self.records.get(report_id)
        if base is not None and base != record.seq:
            raise moved_report(report_id)
        if seq is None:
            if not record.deleted:
                raise Invalid(
                    f"report {report_id} is held; name the seq restore_report brings back"
                )
            document, message = record.document, "restored the report"
        else:
            version_in_log(record, seq)
            version = await self.records.version(report_id, seq)
            document, message = version, f"restored seq {seq}"
        entry = next_entry(record.log, actor, message)
        restored = StoredReport(document=document, log=[*record.log, entry])
        await self.records.commit(restored, base=record.seq)
        return restored

    async def put_image(self, report_id: uuid.UUID, content: bytes) -> ReportImage:
        """The image the content makes, kept beside the report the store holds; the store's miss
        stands for a report it holds not."""
        return await self.records.put_image(report_id, content)

    async def image(self, report_id: uuid.UUID, sha256: str) -> bytes:
        """The bytes of an image the report holds, and the store's miss for one it holds not."""
        return await self.records.image(report_id, sha256)

    def changes(self) -> AsyncIterator[uuid.UUID]:
        return self.records.changes()
