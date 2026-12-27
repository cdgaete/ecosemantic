"""The template port over dictionaries: a second implementation that proves the port's
consumers."""

from __future__ import annotations

import uuid

from ecosemantic.ports.posted import no_record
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


class MemoryTemplates:
    """Report template records held in memory, each as the record a store keeps."""

    def __init__(self) -> None:
        self._templates: dict[uuid.UUID, StoredTemplate] = {}
        self._revisions: dict[tuple[uuid.UUID, int], ReportTemplate] = {}

    def _held(self, template_id: uuid.UUID) -> StoredTemplate:
        held = self._templates.get(template_id)
        if held is None:
            raise no_record(TEMPLATE_NOUN, template_id)
        return held

    async def summaries(self, *, retired: bool) -> list[TemplateSummary]:
        return listed_templates(self._templates.values(), retired=retired)

    async def get(self, template_id: uuid.UUID) -> StoredTemplate:
        return self._held(template_id)

    async def commit(self, record: StoredTemplate, *, base: int | None) -> None:
        template_id = record.document.id
        if base is not None:
            if self._held(template_id).seq != base:
                raise moved_template(template_id)
        elif template_id in self._templates:
            raise held_template(template_id)
        self._templates[template_id] = record
        self._revisions[(template_id, record.seq)] = record.document

    async def revision(self, template_id: uuid.UUID, revision: int) -> ReportTemplate:
        held = self._templates.get(template_id)
        if held is None:
            raise no_template_revision(template_id, revision)
        revision_in_log(held, revision)
        document = self._revisions.get((template_id, revision))
        if document is None:
            raise no_template_revision(template_id, revision)
        return document
