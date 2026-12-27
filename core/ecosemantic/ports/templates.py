"""The templates an organisation keeps of its reports, how they look and the parts they start
with, and the port a store of them answers."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Actor, named
from ecosemantic.ports.calculation import CUTOFF, TOP_N
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    DEFAULT_LOOK,
    AttributionBlock,
    BlockWidth,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    GroupPlace,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportLogEntry,
    RollupBlock,
    SensitivityBlock,
    SensitivityDraw,
    ShowAs,
    SourceTableBlock,
    StageMatrixBlock,
    TakenTemplate,
    aliases_of,
    groups_fault,
    log_fault,
    methods_of,
    one_line,
    spoken,
)

BASE = "@base"
CASES = "@cases"
CASE = "@case"
METHODS = "@methods"
TEMPLATE_NOUN = "report template"


def method_slot(number: int) -> str:
    """The slot naming the numbered method of an outline."""
    return f"@method{number}"


def slot_number(slot: str) -> int | None:
    """The number a method slot names, and None for anything else."""
    prefix = "@method"
    if not slot.startswith(prefix):
        return None
    rest = slot[len(prefix) :]
    if not rest.isascii() or not rest.isdigit() or rest.startswith("0"):
        return None
    return int(rest)


class MonteCarloEntry(BaseModel):
    """An entry for a Monte Carlo run of the base source, which a report starts."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["monte_carlo_entry"] = "monte_carlo_entry"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    show_as: ShowAs = "chart"
    digits: int = Field(default=3, ge=1, le=6)
    alias: str = BASE
    draw: SensitivityDraw = "interval"

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")


class StageInputsEntry(BaseModel):
    """An entry for the inputs of one stage's processes under one method, which a report names."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["stage_inputs_entry"] = "stage_inputs_entry"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    show_as: ShowAs = "chart"
    digits: int = Field(default=3, ge=1, le=6)
    alias: str = BASE
    method_id: str
    top_n: int = TOP_N
    cutoff: float = CUTOFF

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")


TemplateEntry = Annotated[
    ComparisonBlock
    | RollupBlock
    | ContributionBlock
    | AttributionBlock
    | SensitivityBlock
    | GateBlock
    | SourceTableBlock
    | StageMatrixBlock
    | ParameterTableBlock
    | KeyResultBlock
    | ModelGraphBlock
    | ProductImageBlock
    | NarrativeBlock
    | MonteCarloEntry
    | StageInputsEntry,
    Field(discriminator="kind"),
]


def _entry_aliases(entry: TemplateEntry) -> list[str]:
    """Every source alias the entry reads, in the order it names them."""
    if isinstance(entry, MonteCarloEntry | StageInputsEntry):
        return [entry.alias]
    return aliases_of(entry)


def _entry_methods(entry: TemplateEntry) -> list[str]:
    """Every method the entry names, in the order it names them."""
    if isinstance(entry, StageInputsEntry):
        return [entry.method_id]
    if isinstance(entry, MonteCarloEntry):
        return []
    return methods_of(entry)


def _entry_fault(entry: TemplateEntry, methods: int) -> str | None:
    """The first fault of this entry against an outline holding this many methods, or None."""
    aliases = _entry_aliases(entry)
    for alias in aliases:
        if alias not in (BASE, CASE, CASES):
            return f"entry {entry.id} names source {alias}; an outline names @base, @case or @cases"
        if alias == CASES and not isinstance(entry, ComparisonBlock | RollupBlock):
            return f"entry {entry.id} names @cases where one source stands"
    if CASE in aliases and CASES in aliases:
        return f"entry {entry.id} names @case beside @cases"
    named = _entry_methods(entry)
    if METHODS in named:
        beside = next((method for method in named if slot_number(method) is not None), None)
        if beside is not None:
            return f"entry {entry.id} names @methods beside {beside}"
    for method in named:
        if method == METHODS:
            if not isinstance(entry, ComparisonBlock | StageMatrixBlock):
                return f"entry {entry.id} names @methods where one method stands"
            continue
        number = slot_number(method)
        if number is None:
            return (
                f"entry {entry.id} names method {method}; "
                "an outline names @methods or a method slot"
            )
        if number > methods:
            return f"entry {entry.id} names {method}, and the outline holds {methods} methods"
    if isinstance(entry, SensitivityBlock) and entry.run_id is not None:
        return f"entry {entry.id} names a run, which a template holds none of"
    if isinstance(entry, ContributionBlock) and entry.stage is not None:
        return f"entry {entry.id} names a stage, which a template holds none of"
    if isinstance(entry, StageMatrixBlock) and entry.stages is not None:
        return f"entry {entry.id} names stages, which a template holds none of"
    if isinstance(entry, ParameterTableBlock) and entry.names is not None:
        return f"entry {entry.id} names parameters, which a template holds none of"
    if isinstance(entry, StageMatrixBlock | ParameterTableBlock) and entry.labels:
        return f"entry {entry.id} names labels, which a template holds none of"
    if isinstance(entry, ComparisonBlock) and entry.bands:
        return f"entry {entry.id} holds a band, which names sources"
    if "{{" in entry.title:
        return f"entry {entry.id}: the title of an entry cites no figure"
    if isinstance(entry, NarrativeBlock) and (
        entry.pinned
        or entry.pinned_hashes
        or entry.pinned_sources
        or entry.declared_ranks
        or entry.declared_signs
    ):
        return f"entry {entry.id} holds a pin, a rank or a sign; an outline holds none"
    return None


class TemplateGroup(BaseModel):
    """An ordered run of entries a template starts a section with, or its opening where `place`
    names one."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    description: str = ""
    place: GroupPlace = "section"
    entries: list[TemplateEntry] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a group id")

    @field_validator("title")
    @classmethod
    def _title_is_spoken(cls, value: str) -> str:
        return spoken(value, "a group title")

    def block_ids(self) -> list[str]:
        """The id of each entry the group holds, in order."""
        return [entry.id for entry in self.entries]


class Outline(BaseModel):
    """The groups and entries a template starts a report with, and what each numbered method is
    in words."""

    model_config = ConfigDict(extra="forbid")

    methods: list[str] = Field(default_factory=list)
    groups: list[TemplateGroup] = Field(default_factory=list)

    @field_validator("methods")
    @classmethod
    def _each_method_is_one_line_and_spoken(cls, value: list[str]) -> list[str]:
        for method in value:
            one_line(method, "a method")
        return value

    @model_validator(mode="after")
    def _each_entry_names_slots_the_outline_holds(self) -> Outline:
        fault = groups_fault(self.groups, "the outline")
        if fault is not None:
            raise ValueError(fault)
        for group in self.groups:
            for entry in group.entries:
                found = _entry_fault(entry, len(self.methods))
                if found is not None:
                    raise ValueError(found)
        return self


class ReportTemplate(BaseModel):
    """A report template: its name, language, look, settings and the outline a report starts
    with."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str
    description: str = ""
    language: Language = "en"
    look: str = DEFAULT_LOOK
    settings: LookSettings = LookSettings()
    outline: Outline = Outline()

    @field_validator("name")
    @classmethod
    def _name_is_one_line_and_spoken(cls, value: str) -> str:
        return one_line(value, "a template name")

    @field_validator("look")
    @classmethod
    def _look_is_a_name(cls, value: str) -> str:
        return named(value, "a look")

    @model_validator(mode="after")
    def _appendix_names_a_section_of_the_outline(self) -> ReportTemplate:
        appendix = self.settings.appendix
        if appendix is None:
            return self
        groups = {group.id: group for group in self.outline.groups}
        if appendix in groups and groups[appendix].place == "opening":
            raise ValueError(f"the appendix starts at a section, and {appendix} is the opening")
        if appendix not in groups:
            raise ValueError(f"the appendix names group {appendix}, which the template holds not")
        return self


class StoredTemplate(BaseModel):
    """A template as a store keeps it: its document, the log of every write, seqs 1 to n, and
    whether it is retired."""

    model_config = ConfigDict(frozen=True)

    document: ReportTemplate
    log: list[ReportLogEntry] = Field(min_length=1)
    retired: bool = False

    @model_validator(mode="after")
    def _the_log_is_counted_from_one(self) -> StoredTemplate:
        fault = log_fault(self.log, "template")
        if fault is not None:
            raise ValueError(fault)
        return self

    @property
    def seq(self) -> int:
        """The seq of the last write."""
        return self.log[-1].seq


class TemplateSummary(BaseModel):
    """A template as a listing answers it: its name and look, its last write, its group titles
    and whether it is retired."""

    id: uuid.UUID
    name: str
    description: str
    language: Language
    look: str
    revision: int
    retired: bool
    updated_at: datetime
    updated_by: Actor
    groups: list[str]


def template_summary(record: StoredTemplate) -> TemplateSummary:
    """The summary of a stored template: its document, its last write and its group titles."""
    document = record.document
    last = record.log[-1]
    return TemplateSummary(
        id=document.id,
        name=document.name,
        description=document.description,
        language=document.language,
        look=document.look,
        revision=record.seq,
        retired=record.retired,
        updated_at=last.timestamp,
        updated_by=last.actor,
        groups=[group.title for group in document.outline.groups],
    )


def taken(record: StoredTemplate) -> TakenTemplate:
    """The copy of a template's revision a report keeps when it takes it."""
    document = record.document
    return TakenTemplate(
        id=document.id,
        revision=record.seq,
        name=document.name,
        look=document.look,
        settings=document.settings,
    )


def moved_template(template_id: uuid.UUID) -> Conflict:
    """The conflict every store raises for a commit on a template that moved past its base."""
    return Conflict(f"{TEMPLATE_NOUN} {template_id} changed since it was read; read it again")


def held_template(template_id: uuid.UUID) -> Conflict:
    """The conflict every store raises for a commit with no base of a template it holds."""
    return Conflict(
        f"{TEMPLATE_NOUN} {template_id} is held already; a commit that names no base adds a new "
        f"{TEMPLATE_NOUN} only"
    )


def no_template_revision(template_id: uuid.UUID, revision: int) -> NotFound:
    """The miss every store raises for a revision of a template it holds not."""
    return NotFound(f"no revision {revision} of {TEMPLATE_NOUN} {template_id}")


def template_is_retired(record: StoredTemplate) -> Invalid:
    """The refusal the service raises for a write to a template that stands retired."""
    return Invalid(
        f"the template {record.document.name} is retired; update_report_template with retired "
        "false brings it back"
    )


def listed_templates(records: Iterable[StoredTemplate], *, retired: bool) -> list[TemplateSummary]:
    """The listings of the records that carry this retired mark, by name without regard to case,
    the id breaking a tie."""
    return sorted(
        (template_summary(record) for record in records if record.retired == retired),
        key=lambda summary: (summary.name.casefold(), str(summary.id)),
    )


def revision_in_log(record: StoredTemplate, revision: int) -> None:
    """Refuse a revision the record's log holds no write at: a revision is a seq from 1 to its
    own."""
    if not 1 <= revision <= record.seq:
        raise no_template_revision(record.document.id, revision)


@runtime_checkable
class TemplatePort(Protocol):
    """What a store keeps of report templates. A store validates nothing: it keeps the record
    it is handed, and it removes none.

    `summaries` answers `listed_templates` order over the records that carry the retired mark it
    names. `get` answers the stored record, a retired one too, raising `no_record` for one the
    store holds not. `commit` keeps `record.document` as the revision `record.seq`; with no base
    it raises `held_template` for an id the store holds, and with a base it raises `no_record`
    for an id it holds not and `moved_template` when the held record's seq differs from the base.
    `revision` answers the document the commit of that seq held, raising `no_template_revision`
    for a template the store holds not, for a revision outside 1 to the record's seq, and for a
    revision whose document it holds not."""

    async def summaries(self, *, retired: bool) -> list[TemplateSummary]: ...

    async def get(self, template_id: uuid.UUID) -> StoredTemplate: ...

    async def commit(self, record: StoredTemplate, *, base: int | None) -> None: ...

    async def revision(self, template_id: uuid.UUID, revision: int) -> ReportTemplate: ...
