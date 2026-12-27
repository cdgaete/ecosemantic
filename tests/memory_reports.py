"""The report records port over a dictionary: a second implementation that proves the port's
consumers."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

from ecosemantic.ports.images import ReportImage, report_image
from ecosemantic.ports.posted import no_record
from ecosemantic.ports.reports import (
    REPORT_NOUN,
    ReportDocument,
    ReportSummary,
    StoredReport,
    held_report,
    listed,
    moved_report,
    no_report_image,
    no_report_version,
    version_in_log,
)


class MemoryReportRecords:
    """Report records held in memory, each as the record a store keeps."""

    def __init__(self) -> None:
        self._reports: dict[uuid.UUID, StoredReport] = {}
        self._versions: dict[tuple[uuid.UUID, int], ReportDocument] = {}
        self._images: dict[tuple[uuid.UUID, str], bytes] = {}
        self._watchers: set[asyncio.Queue[uuid.UUID]] = set()

    def _announce(self, report_id: uuid.UUID) -> None:
        for queue in self._watchers:
            queue.put_nowait(report_id)

    def _held(self, report_id: uuid.UUID) -> StoredReport:
        held = self._reports.get(report_id)
        if held is None:
            raise no_record(REPORT_NOUN, report_id)
        return held

    async def summaries(self, *, deleted: bool = False) -> list[ReportSummary]:
        return listed(self._reports.values(), deleted=deleted)

    async def get(self, report_id: uuid.UUID) -> StoredReport:
        return self._held(report_id)

    async def commit(self, record: StoredReport, *, base: int | None) -> None:
        report_id = record.document.id
        if base is not None:
            if self._held(report_id).seq != base:
                raise moved_report(report_id)
        elif report_id in self._reports:
            raise held_report(report_id)
        self._reports[report_id] = record
        self._versions[(report_id, record.seq)] = record.document
        self._announce(report_id)

    async def delete(self, report_id: uuid.UUID, *, base: int) -> None:
        if self._held(report_id).seq != base:
            raise moved_report(report_id)
        del self._reports[report_id]
        for kept in [key for key in self._versions if key[0] == report_id]:
            del self._versions[kept]
        for pictured in [key for key in self._images if key[0] == report_id]:
            del self._images[pictured]

    async def version(self, report_id: uuid.UUID, seq: int) -> ReportDocument:
        stored = self._reports.get(report_id)
        if stored is None:
            raise no_report_version(report_id, seq)
        version_in_log(stored, seq)
        document = self._versions.get((report_id, seq))
        if document is None:
            raise no_report_version(report_id, seq)
        return document

    async def put_image(self, report_id: uuid.UUID, content: bytes) -> ReportImage:
        self._held(report_id)
        image = report_image(content)
        self._images[(report_id, image.sha256)] = content
        return image

    async def image(self, report_id: uuid.UUID, sha256: str) -> bytes:
        self._held(report_id)
        held = self._images.get((report_id, sha256))
        if held is None:
            raise no_report_image(report_id, sha256)
        return held

    def changes(self) -> AsyncIterator[uuid.UUID]:
        queue: asyncio.Queue[uuid.UUID] = asyncio.Queue()
        self._watchers.add(queue)

        async def iterate() -> AsyncIterator[uuid.UUID]:
            try:
                while True:
                    yield await queue.get()
            finally:
                self._watchers.discard(queue)

        return iterate()
