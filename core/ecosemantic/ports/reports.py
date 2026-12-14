"""The report document, its log, and the ports a store of reports and the service over it answer.

A report belongs to the workspace and pins product systems by content hash. It holds named groups
of blocks, each block a calculated view the engine answers from those pins, and prose whose every
figure is a placeholder the server resolves. No block accepts a calculated number from a caller.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Annotated, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Actor, named
from ecosemantic.model.refs import slug
from ecosemantic.ports.calculation import CUTOFF, MAX_LEVEL, MAX_NODES, TOP_N
from ecosemantic.ports.types import Decomposition

ShowAs = Literal["chart", "table", "both"]
BlockWidth = Literal["full", "half"]
BlockKind = Literal[
    "comparison_matrix",
    "portfolio_rollup",
    "contribution",
    "difference_attribution",
    "sensitivity",
    "compliance_gate",
    "source_table",
    "narrative",
]
RollupGrouping = Literal["source", "role", "stage", "direct_vs_upstream"]
UpstreamPart = Literal["direct", "linked", "background"]
SensitivityMode = Literal["monte_carlo", "tornado", "curve", "breakeven"]
GateCheck = Literal[
    "hash_currency",
    "method_consistency",
    "database_consistency",
    "source_states",
    "prose_bindings",
    "narrative_staleness",
    "required_metadata",
]
NoticeWhen = Literal["always", "failing"]
RankOrder = Literal["ascending", "descending"]
Sign = Literal["positive", "negative", "zero"]
ReportFormat = Literal["pdf", "xlsx", "json"]
ContributionView = Decomposition | Literal["sankey"]
REPORT_NOUN = "report"
DEFAULT_LOOK = "plain"


def _spoken(value: str, what: str) -> str:
    """A text, refused unless it holds a character other than space."""
    if not value.strip():
        raise ValueError(f"{what} holds no character other than space")
    return value


def twice[T](values: Sequence[T]) -> T | None:
    """The first value that stands twice among these, and None when each stands once."""
    for value in values:
        if values.count(value) > 1:
            return value
    return None


def _distinct[T](values: list[T], what: str) -> list[T]:
    """A list of names, refused when one value is named twice."""
    repeated = twice(values)
    if repeated is not None:
        raise ValueError(f"{what} names {repeated} twice")
    return values


class SourceRef(BaseModel):
    """One product system a report pins, under an alias, by the content hash it was read at.

    `variant` names one scenario or case of that system. `quantity` scales its reference product.
    `role` is the caller's own word for what the source stands for, and `metadata` the caller's own
    facts about it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    alias: str
    product_system_id: uuid.UUID
    content_hash: str | None = None
    variant: str | None = None
    quantity: float = 1.0
    role: str | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("alias")
    @classmethod
    def _alias_is_a_name(cls, value: str) -> str:
        return named(value, "a source alias")

    @field_validator("role")
    @classmethod
    def _role_is_a_name(cls, value: str | None) -> str | None:
        return None if value is None else named(value, "a source role")

    @field_validator("quantity")
    @classmethod
    def _quantity_scales_by_a_positive_number(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("a source quantity is finite and greater than 0")
        return value


class RankClaim(BaseModel):
    """An order a narrative declares over two or more of its terms."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    order: RankOrder
    terms: list[str] = Field(min_length=2)


class SignClaim(BaseModel):
    """The sign a narrative declares of one of its terms."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    term: str
    sign: Sign


class GateNotice(BaseModel):
    """A line a compliance gate shows always, or only while it fails."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    when: NoticeWhen = "always"

    @field_validator("text")
    @classmethod
    def _text_is_spoken(cls, value: str) -> str:
        return _spoken(value, "a gate notice")


class ComparisonBlock(BaseModel):
    """The sources of a report scored under every one of its methods, a row each."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["comparison_matrix"] = "comparison_matrix"
    id: str
    title: str = ""
    show_as: ShowAs = "table"
    width: BlockWidth = "full"
    aliases: list[str] = Field(min_length=1)
    method_ids: list[str] = Field(min_length=1)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("aliases")
    @classmethod
    def _aliases_are_distinct(cls, value: list[str]) -> list[str]:
        return _distinct(value, "a comparison")

    @field_validator("method_ids")
    @classmethod
    def _methods_are_distinct(cls, value: list[str]) -> list[str]:
        return _distinct(value, "a comparison of methods")


class RollupBlock(BaseModel):
    """The sources of a report summed under one method, grouped by what `by` names."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["portfolio_rollup"] = "portfolio_rollup"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    aliases: list[str] = Field(min_length=1)
    method_id: str
    by: RollupGrouping

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("aliases")
    @classmethod
    def _aliases_are_distinct(cls, value: list[str]) -> list[str]:
        return _distinct(value, "a roll-up")


class ContributionBlock(BaseModel):
    """One source's impact decomposed over the view `by` names."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["contribution"] = "contribution"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    alias: str
    method_id: str
    by: ContributionView
    top_n: int = TOP_N
    cutoff: float = CUTOFF
    max_level: int = MAX_LEVEL
    max_nodes: int = MAX_NODES

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")


class AttributionBlock(BaseModel):
    """What accounts for the difference between two sources' impacts under one method."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["difference_attribution"] = "difference_attribution"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    base_alias: str
    other_alias: str
    method_id: str

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")


class SensitivityBlock(BaseModel):
    """One source's spread under the study `mode` names, a Monte Carlo one reading its run."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["sensitivity"] = "sensitivity"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    alias: str
    mode: SensitivityMode
    run_id: uuid.UUID | None = None

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @model_validator(mode="after")
    def _a_run_belongs_to_a_monte_carlo(self) -> SensitivityBlock:
        if self.mode == "monte_carlo" and self.run_id is None:
            raise ValueError("a monte_carlo sensitivity names the run_id it reads")
        if self.mode != "monte_carlo" and self.run_id is not None:
            raise ValueError(f"a {self.mode} sensitivity names no run_id")
        return self


class GateBlock(BaseModel):
    """The generic checks a report asks for, and the lines it shows with their outcome."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["compliance_gate"] = "compliance_gate"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    checks: list[GateCheck] = Field(min_length=1)
    required_metadata: dict[str, list[str]] = Field(default_factory=dict)
    notices: list[GateNotice] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("checks")
    @classmethod
    def _checks_are_distinct(cls, value: list[GateCheck]) -> list[GateCheck]:
        return _distinct(value, "a gate")

    @field_validator("required_metadata")
    @classmethod
    def _each_role_requires_a_key(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        for role, keys in value.items():
            named(role, f"the role {role} of a gate")
            if not keys:
                raise ValueError(f"the role {role} of a gate requires no key")
        return value


class SourceTableBlock(BaseModel):
    """Each source the report pins, with its hash, its database and its state."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["source_table"] = "source_table"
    id: str
    title: str = ""
    width: BlockWidth = "full"

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")


class NarrativeBlock(BaseModel):
    """Prose whose every figure is a placeholder, with the claims it declares over them.

    `pinned` holds the figure each cited term answered when the narrative was written, and
    `pinned_hashes` the content hash of each source alias those figures were read from; its
    staleness is graded against both."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["narrative"] = "narrative"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    body: str
    declared_ranks: list[RankClaim] = Field(default_factory=list)
    declared_signs: list[SignClaim] = Field(default_factory=list)
    pinned: dict[str, float] = Field(default_factory=dict)
    pinned_hashes: dict[str, str] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("body")
    @classmethod
    def _body_is_spoken(cls, value: str) -> str:
        return _spoken(value, "a narrative body")


ReportBlock = Annotated[
    ComparisonBlock
    | RollupBlock
    | ContributionBlock
    | AttributionBlock
    | SensitivityBlock
    | GateBlock
    | SourceTableBlock
    | NarrativeBlock,
    Field(discriminator="kind"),
]


def aliases_of(block: ReportBlock) -> list[str]:
    """Every source alias the block reads, in the order it names them."""
    if isinstance(block, (ComparisonBlock, RollupBlock)):
        return list(block.aliases)
    if isinstance(block, (ContributionBlock, SensitivityBlock)):
        return [block.alias]
    if isinstance(block, AttributionBlock):
        return [block.base_alias, block.other_alias]
    return []


class NamedGroup(BaseModel):
    """An ordered run of blocks a report shows as one numbered section."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    description: str = ""
    blocks: list[ReportBlock] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a group id")

    @field_validator("title")
    @classmethod
    def _title_is_spoken(cls, value: str) -> str:
        return _spoken(value, "a group title")


class ReportCover(BaseModel):
    """The four fields a report prints on its cover, each left out where it holds nothing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    client: str = ""
    author: str = ""
    version: str = ""
    date: str = ""


class ReportDocument(BaseModel):
    """A report: its sources, its named groups of blocks, the look it prints in and its cover."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    title: str
    description: str = ""
    look: str = DEFAULT_LOOK
    cover: ReportCover = ReportCover()
    sources: list[SourceRef] = Field(default_factory=list)
    groups: list[NamedGroup] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _title_holds_a_word(cls, value: str) -> str:
        if slug(value, "-") == "":
            raise ValueError("a report title holds a letter or a digit")
        return value

    @field_validator("look")
    @classmethod
    def _look_is_a_name(cls, value: str) -> str:
        return named(value, "a look")

    @model_validator(mode="after")
    def _each_name_is_held_once(self) -> ReportDocument:
        aliases = [source.alias for source in self.sources]
        repeated = [alias for alias in aliases if aliases.count(alias) > 1]
        if repeated:
            raise ValueError(f"the report names source {repeated[0]} twice")
        unhashed = [source.alias for source in self.sources if source.content_hash is None]
        if unhashed:
            raise ValueError(f"source {unhashed[0]} names no content hash")
        groups = [group.id for group in self.groups]
        repeated_groups = [group for group in groups if groups.count(group) > 1]
        if repeated_groups:
            raise ValueError(f"the report names group {repeated_groups[0]} twice")
        ids = [block.id for block in self.blocks()]
        repeated_blocks = [block for block in ids if ids.count(block) > 1]
        if repeated_blocks:
            raise ValueError(f"the report names block {repeated_blocks[0]} twice")
        for block in self.blocks():
            stray = [alias for alias in aliases_of(block) if alias not in aliases]
            if stray:
                raise ValueError(
                    f"block {block.id} names source {stray[0]}, which the report holds not"
                )
        return self

    def source(self, alias: str) -> SourceRef:
        """The source the report pins under this alias."""
        for source in self.sources:
            if source.alias == alias:
                return source
        raise NotFound(f"report {self.id} holds no source {alias}")

    def group(self, group_id: str) -> NamedGroup:
        """The named group the report holds under this id."""
        for group in self.groups:
            if group.id == group_id:
                return group
        raise NotFound(f"report {self.id} holds no group {group_id}")

    def block(self, block_id: str) -> tuple[NamedGroup, ReportBlock]:
        """The group a block stands in, and the block."""
        for group in self.groups:
            for block in group.blocks:
                if block.id == block_id:
                    return group, block
        raise NotFound(f"report {self.id} holds no block {block_id}")

    def blocks(self) -> list[ReportBlock]:
        """Every block of the report, in group order."""
        return [block for group in self.groups for block in group.blocks]


class ReportLogEntry(BaseModel):
    """One write of a report: who made it, when, and what it did."""

    model_config = ConfigDict(frozen=True)

    seq: int
    timestamp: datetime
    actor: Actor
    message: str


class StoredReport(BaseModel):
    """A report as a store keeps it: its document and the log of every write, seqs 1 to n."""

    model_config = ConfigDict(frozen=True)

    document: ReportDocument
    log: list[ReportLogEntry] = Field(min_length=1)
    deleted: bool = False

    @model_validator(mode="after")
    def _the_log_is_counted_from_one(self) -> StoredReport:
        seqs = [entry.seq for entry in self.log]
        if seqs != list(range(1, len(seqs) + 1)):
            raise ValueError(f"a report log holds seqs 1 to {len(seqs)} in order")
        return self

    @property
    def seq(self) -> int:
        """The seq of the last write."""
        return self.log[-1].seq


class GroupHeading(BaseModel):
    """A group as a listing names it: the number of its section and its title."""

    id: str
    title: str
    number: str


class ReportSummary(BaseModel):
    """A report as a listing answers it: its title, its last write and what it holds."""

    id: uuid.UUID
    title: str
    seq: int
    updated_at: datetime
    updated_by: Actor
    sources: list[SourceRef]
    groups: list[GroupHeading]
    block_count: int


class ListedReport(ReportSummary):
    """A report as a listing answers it, with the alias of every source whose product system
    moved past the hash it pins."""

    moved: list[str]


def summary_of(record: StoredReport) -> ReportSummary:
    """The listing of a stored report, dated and signed by its last log entry."""
    last = record.log[-1]
    return ReportSummary(
        id=record.document.id,
        title=record.document.title,
        seq=last.seq,
        updated_at=last.timestamp,
        updated_by=last.actor,
        sources=list(record.document.sources),
        groups=[
            GroupHeading(id=group.id, title=group.title, number=str(position))
            for position, group in enumerate(record.document.groups, start=1)
        ],
        block_count=len(record.document.blocks()),
    )


def moved_aliases(sources: Sequence[SourceRef], hashes: Mapping[uuid.UUID, str]) -> list[str]:
    """The alias of each source whose product system the listing holds not, or holds at another
    hash than the one it pins, in the order the report names them."""
    return [
        source.alias
        for source in sources
        if source.content_hash is not None
        and hashes.get(source.product_system_id) != source.content_hash
    ]


def by_update(summaries: Iterable[ReportSummary]) -> list[ReportSummary]:
    """Report listings the one updated last first, the id breaking a tie between two."""
    return sorted(
        summaries, key=lambda summary: (summary.updated_at, str(summary.id)), reverse=True
    )


def moved_report(report_id: uuid.UUID) -> Conflict:
    """The refusal every store raises for a write based on a record it has moved past."""
    return Conflict(f"report {report_id} changed since it was read; read it again")


def held_report(report_id: uuid.UUID) -> Conflict:
    """The refusal every store raises for a commit with no base of a report it holds."""
    return Conflict(
        f"report {report_id} is held already; a commit that names no base adds a new report only"
    )


def no_report_version(report_id: uuid.UUID, seq: int) -> NotFound:
    """The miss every store raises for a version of a report it holds not."""
    return NotFound(f"no version {seq} of report {report_id}")


def report_is_deleted(report_id: uuid.UUID) -> NotFound:
    """The miss the service raises for reading or writing a report that stands deleted."""
    return NotFound(f"report {report_id} is deleted; restore_report brings it back")


def report_deleted_already(report_id: uuid.UUID) -> Invalid:
    """The refusal a second delete meets on a report that stands deleted."""
    return Invalid(
        f"report {report_id} is deleted already; delete_report with for_good removes it, its log "
        "and every version"
    )


def report_not_deleted(report_id: uuid.UUID) -> Invalid:
    """The refusal a delete for good meets on a report that stands held."""
    return Invalid(
        f"report {report_id} is not deleted; delete_report deletes it, and for_good then removes "
        "it for good"
    )


def version_in_log(record: StoredReport, seq: int) -> None:
    """Refuse a seq the record's log holds no write at: a version is a seq from 1 to its own."""
    if not 1 <= seq <= record.seq:
        raise no_report_version(record.document.id, seq)


def listed(records: Iterable[StoredReport], *, deleted: bool) -> list[ReportSummary]:
    """The listings of the records that carry this deleted mark, the newest update first."""
    return by_update(summary_of(record) for record in records if record.deleted == deleted)


@runtime_checkable
class ReportRecords(Protocol):
    """What a store keeps of reports. A store validates nothing: it keeps the record the service
    handed it, awaited on the event loop, so a store on an asynchronous pool carries one.

    `summaries` answers `by_update` order over the records that carry the deleted mark it names.
    `get` raises the miss of a report the store holds not, and answers a deleted record as it
    answers a held one. `commit` keeps `record.document` as the version `record.seq`; with no base
    it raises `held_report` for an id the store holds, and with a base it raises that miss for an
    id it holds not and `moved_report` when the held record's seq differs from the base. `delete`
    removes the record and every version of it, raising the miss, and `moved_report` the same way.
    `version` answers the document the commit of that seq held, raising `no_report_version` for a
    report the store holds not, for a seq outside 1 to the record's seq, and for a seq whose
    version it holds not. `changes` yields the id of every record any process writes, from the
    moment it is called."""

    async def summaries(self, *, deleted: bool = False) -> list[ReportSummary]: ...

    async def get(self, report_id: uuid.UUID) -> StoredReport: ...

    async def commit(self, record: StoredReport, *, base: int | None) -> None: ...

    async def delete(self, report_id: uuid.UUID, *, base: int) -> None: ...

    async def version(self, report_id: uuid.UUID, seq: int) -> ReportDocument: ...

    def changes(self) -> AsyncIterator[uuid.UUID]: ...


@runtime_checkable
class ReportPort(Protocol):
    """What the service over a store of reports answers: the listings of the held reports and of
    the deleted ones, one report or one version of it, a write that appends a log entry, a
    deletion, a restore, and the ids of the reports that change.

    `get_report` and `put_report` raise `report_is_deleted` for a report that stands deleted.
    `get_version` answers the report as it stood at a seq from 1 to the log's own, the document
    of that write and the log's first seq entries, raising `report_is_deleted` for a deleted
    report and `no_report_version` for a seq outside that range. `delete_report` keeps a held
    report as deleted, its deletion logged; with `for_good` it removes a deleted report, its log
    and every version. A second deletion raises `report_deleted_already`, and `for_good` on a held
    report `report_not_deleted`. `restore_report` writes as the next write the document of the
    version `seq` names, or a deleted report's last document where `seq` is None, and re-pins
    nothing. A write that names a `base` raises `moved_report` where the store moved past it."""

    async def list_reports(self, *, deleted: bool = False) -> list[ReportSummary]: ...

    async def get_report(self, report_id: uuid.UUID) -> StoredReport: ...

    async def get_version(self, report_id: uuid.UUID, seq: int) -> StoredReport: ...

    async def put_report(
        self, document: ReportDocument, actor: Actor, message: str, *, base: int | None
    ) -> ReportLogEntry: ...

    async def delete_report(
        self, report_id: uuid.UUID, actor: Actor, *, base: int | None, for_good: bool = False
    ) -> ReportSummary: ...

    async def restore_report(
        self, report_id: uuid.UUID, seq: int | None, actor: Actor, *, base: int | None
    ) -> StoredReport: ...

    def changes(self) -> AsyncIterator[uuid.UUID]: ...
