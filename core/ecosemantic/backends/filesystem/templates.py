"""The template records port over a directory: one folder per report template beside the
product systems' and reports' own folders, under a lock every process over it takes."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from ecosemantic.backends.filesystem.records import (
    VERSIONS_DIR,
    RecordFolder,
    write_revision,
)
from ecosemantic.ports.templates import (
    TEMPLATE_NOUN,
    ReportTemplate,
    StoredTemplate,
    TemplateSummary,
    held_template,
    listed_templates,
    moved_template,
    no_template_revision,
    revision_in_log,
)

TEMPLATES_DIR = "templates"
TEMPLATE_FILE = "template.json"


class FilesystemTemplates:
    """Report template records as one JSON file per template under the templates directory of a
    root, each replaced whole under a lock both processes take."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.records = RecordFolder[StoredTemplate](
            root, TEMPLATES_DIR, TEMPLATE_FILE, StoredTemplate, TEMPLATE_NOUN
        )

    def _summaries(self, retired: bool) -> list[TemplateSummary]:
        return listed_templates(self.records.all(), retired=retired)

    def _commit(self, record: StoredTemplate, base: int | None) -> None:
        template_id = record.document.id
        write_revision(
            self.records,
            template_id,
            record,
            record.document,
            base=base,
            held=held_template(template_id),
            moved=moved_template(template_id),
        )

    def _revision(self, template_id: uuid.UUID, revision: int) -> ReportTemplate:
        missing = no_template_revision(template_id, revision)
        record = self.records.beside(template_id, TEMPLATE_FILE, StoredTemplate, missing)
        revision_in_log(record, revision)
        return self.records.beside(
            template_id, f"{VERSIONS_DIR}/{revision}.json", ReportTemplate, missing
        )

    async def summaries(self, *, retired: bool) -> list[TemplateSummary]:
        return await asyncio.to_thread(self._summaries, retired)

    async def get(self, template_id: uuid.UUID) -> StoredTemplate:
        return await asyncio.to_thread(self.records.read, template_id)

    async def commit(self, record: StoredTemplate, *, base: int | None) -> None:
        await asyncio.to_thread(self._commit, record, base)

    async def revision(self, template_id: uuid.UUID, revision: int) -> ReportTemplate:
        return await asyncio.to_thread(self._revision, template_id, revision)

    def sweep(self) -> None:
        """Remove the lock file of every template this store does not hold."""
        self.records.sweep()
