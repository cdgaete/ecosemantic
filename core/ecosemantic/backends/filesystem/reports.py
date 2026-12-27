"""The report records port over a directory: one folder per report beside the product systems'
own folders, under a lock every process over it takes."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from ecosemantic.backends.filesystem.records import VERSIONS_DIR, RecordFolder, write_revision
from ecosemantic.files import read_bytes, write_whole
from ecosemantic.ports.images import (
    IMAGE_SUFFIXES,
    SHA256,
    ReportImage,
    image_file,
    report_image,
)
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

REPORTS_DIR = "reports"
REPORT_FILE = "report.json"
IMAGES_DIR = "images"
IMAGE_KINDS = tuple(IMAGE_SUFFIXES)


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
        report_id = record.document.id
        write_revision(
            self.records,
            report_id,
            record,
            record.document,
            base=base,
            held=held_report(report_id),
            moved=moved_report(report_id),
        )

    def _version(self, report_id: uuid.UUID, seq: int) -> ReportDocument:
        """The document the commit of this seq held; a report no folder holds, a seq outside the
        log and a version no folder holds all raise the version miss."""
        missing = no_report_version(report_id, seq)
        record = self.records.beside(report_id, REPORT_FILE, StoredReport, missing)
        version_in_log(record, seq)
        return self.records.beside(report_id, f"{VERSIONS_DIR}/{seq}.json", ReportDocument, missing)

    def _put_image(self, report_id: uuid.UUID, content: bytes) -> ReportImage:
        """The image the content makes, written whole beside the report under its SHA-256; the
        report the store holds not is its miss."""
        self.records.read(report_id)
        image = report_image(content)
        folder = self.records.folder(report_id) / IMAGES_DIR
        folder.mkdir(parents=True, exist_ok=True)
        write_whole(folder / image_file(image.kind, image.sha256), content)
        return image

    def _image(self, report_id: uuid.UUID, sha256: str) -> bytes:
        """The bytes of an image the report holds, and the miss of one it holds not or of a name
        that is no SHA-256."""
        self.records.read(report_id)
        missing = no_report_image(report_id, sha256)
        if SHA256.fullmatch(sha256) is None:
            raise missing
        folder = self.records.folder(report_id) / IMAGES_DIR
        for kind in IMAGE_KINDS:
            held = folder / image_file(kind, sha256)
            if held.is_file():
                return read_bytes(held)
        raise missing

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

    async def put_image(self, report_id: uuid.UUID, content: bytes) -> ReportImage:
        return await asyncio.to_thread(self._put_image, report_id, content)

    async def image(self, report_id: uuid.UUID, sha256: str) -> bytes:
        return await asyncio.to_thread(self._image, report_id, sha256)

    def changes(self) -> AsyncIterator[uuid.UUID]:
        """Every report any process wrote under the reports directory, from the moment this is
        called."""
        return self.records.changed()

    def sweep(self) -> None:
        """Remove the lock file of every report this store does not hold."""
        self.records.sweep()
