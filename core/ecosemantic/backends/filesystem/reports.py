"""The report records port over a directory: one folder per report beside the product systems'
own folders, under a lock every process over it takes."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from ecosemantic.backends.filesystem.records import RecordFolder
from ecosemantic.files import write_whole
from ecosemantic.ports.reports import (
    REPORT_NOUN,
    ReportDocument,
    ReportSummary,
    StoredReport,
    held_report,
    listed,
    moved_report,
    no_report_version,
    version_in_log,
)

REPORTS_DIR = "reports"
REPORT_FILE = "report.json"
VERSIONS_DIR = "versions"


class FilesystemReportRecords:
    """Report records as one JSON file per report under the reports directory of a root, each
    replaced whole under a lock both processes take."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.records = RecordFolder[StoredReport](
            root, REPORTS_DIR, REPORT_FILE, StoredReport, REPORT_NOUN
        )

    def _summaries(self, deleted: bool) -> list[ReportSummary]:
        return listed(self.records.all(), deleted=deleted)

    def _commit(self, record: StoredReport, base: int | None) -> None:
        """The record written under its lock once the held one is the base it names; a base on a
        report no folder holds raises the miss before a lock is made."""
        report_id = record.document.id

        def check(held: StoredReport | None) -> None:
            if base is None:
                if held is not None:
                    raise held_report(report_id)
            elif held is None or held.seq != base:
                raise moved_report(report_id)

        def keep_version(folder: Path) -> None:
            versions = folder / VERSIONS_DIR
            versions.mkdir(parents=True, exist_ok=True)
            write_whole(
                versions / f"{record.seq}.json",
                record.document.model_dump_json(indent=1).encode("utf-8"),
            )

        if base is not None:
            self.records.read(report_id)
        self.records.write_checked(report_id, record, check, then=keep_version)

    def _version(self, report_id: uuid.UUID, seq: int) -> ReportDocument:
        """The document the commit of this seq held; a report no folder holds, a seq outside the
        log and a version no folder holds all raise the version miss."""
        missing = no_report_version(report_id, seq)
        record = self.records.beside(report_id, REPORT_FILE, StoredReport, missing)
        version_in_log(record, seq)
        return self.records.beside(report_id, f"{VERSIONS_DIR}/{seq}.json", ReportDocument, missing)

    def _delete(self, report_id: uuid.UUID, base: int) -> None:
        def check(held: StoredReport) -> None:
            if held.seq != base:
                raise moved_report(report_id)

        self.records.remove_checked(report_id, check)

    async def summaries(self, *, deleted: bool = False) -> list[ReportSummary]:
        return await asyncio.to_thread(self._summaries, deleted)

    async def get(self, report_id: uuid.UUID) -> StoredReport:
        return await asyncio.to_thread(self.records.read, report_id)

    async def commit(self, record: StoredReport, *, base: int | None) -> None:
        await asyncio.to_thread(self._commit, record, base)

    async def delete(self, report_id: uuid.UUID, *, base: int) -> None:
        await asyncio.to_thread(self._delete, report_id, base)

    async def version(self, report_id: uuid.UUID, seq: int) -> ReportDocument:
        return await asyncio.to_thread(self._version, report_id, seq)

    def changes(self) -> AsyncIterator[uuid.UUID]:
        """Every report any process wrote under the reports directory, from the moment this is
        called."""
        return self.records.changed()

    def sweep(self) -> None:
        """Remove the lock file of every report this store does not hold."""
        self.records.sweep()
