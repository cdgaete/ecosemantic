"""The report document, its log, and the ports a store of reports and the service over it answer.

A report belongs to the workspace and pins product systems by content hash. It holds named groups
of blocks, each block a calculated view the engine answers from those pins, and prose whose every
figure is a placeholder the server resolves. No block accepts a calculated number from a caller.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Annotated, Literal, NamedTuple, Protocol, runtime_checkable

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    field_validator,
    model_validator,
)

from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Actor, named
from ecosemantic.model.refs import slug
from ecosemantic.ports.calculation import CUTOFF, MAX_LEVEL, MAX_NODES, TOP_N
from ecosemantic.ports.images import ReportImage
from ecosemantic.ports.looks import LookSettings, settled
from ecosemantic.ports.types import Decomposition

ShowAs = Literal["chart", "table", "both"]
BlockWidth = Literal["full", "half"]
GroupPlace = Literal["section", "opening"]
BlockKind = Literal[
    "comparison_matrix",
    "portfolio_rollup",
    "contribution",
    "difference_attribution",
    "sensitivity",
    "compliance_gate",
    "source_table",
    "stage_matrix",
    "parameter_table",
    "narrative",
    "key_result",
    "model_graph",
    "product_image",
]
RollupGrouping = Literal["source", "role", "stage", "direct_vs_upstream"]
StageOrder = Literal["chain", "ranked"]
CaseOrder = Literal["given", "ranked"]
BandMark = Literal["dot", "diamond", "triangle"]
ParameterOnly = Literal["uncertain", "changed"]
AttributionAxis = Literal["stage"]
UpstreamPart = Literal["direct", "linked", "background"]
SensitivityMode = Literal["monte_carlo", "tornado", "curve", "breakeven"]
SensitivityDraw = Literal["interval", "distribution"]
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
Language = Literal["en", "es"]
ContributionView = Decomposition | Literal["sankey"]
REPORT_NOUN = "report"
DEFAULT_LOOK = "plain"


def spoken(value: str, what: str) -> str:
    """A text, refused unless it holds a character other than space."""
    if not value.strip():
        raise ValueError(f"{what} holds no character other than space")
    return value


def one_line(value: str, what: str) -> str:
    """A spoken text, refused where it breaks a line."""
    spoken(value, what)
    if "\n" in value or "\r" in value:
        raise ValueError(f"{what} holds one line")
    return value


def _full_width_only(value: BlockWidth, name: str) -> BlockWidth:
    """A width a block is drawn at, refused unless it is full."""
    if value != "full":
        raise ValueError(f"a {name} is drawn at full width")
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


class ReportedSeparately(BaseModel):
    """What a source reports beside its total instead of counting: whether its avoided products
    do, the stages it names, and the author's label for them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    avoided_products: bool | None = None
    stages: list[str] | None = None
    label: str = ""

    @field_validator("stages")
    @classmethod
    def _stages_are_distinct_and_spoken(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        _distinct(value, "reported_separately stages")
        for stage in value:
            spoken(stage, "a stage reported separately")
        return value

    @field_validator("label")
    @classmethod
    def _label_is_one_line_and_not_blank(cls, value: str) -> str:
        if value == "":
            return value
        return one_line(value, "a label")


class SourceRef(BaseModel):
    """One product system a report pins, under an alias, by the content hash it was read at.

    `variant` names one scenario or case of that system. `quantity` scales its reference product.
    `role` is the caller's own word for what the source stands for, `label` the name every table
    of the report gives the source, none where empty, and `metadata` the caller's own facts about
    it. `reported_separately` names what stands beside the total and the stages that do, and
    none where the source leaves the choice undecided."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    alias: str
    product_system_id: uuid.UUID
    content_hash: str | None = None
    variant: str | None = None
    quantity: float = 1.0
    role: str | None = None
    label: str = ""
    metadata: dict[str, JsonValue] = Field(default_factory=dict)
    reported_separately: ReportedSeparately | None = None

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
        return spoken(value, "a gate notice")


class CaseBand(BaseModel):
    """One titled part of a comparison's rows: the aliases it holds and a note on what they
    share."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    note: str = ""
    aliases: list[str] = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def _title_is_spoken(cls, value: str) -> str:
        return spoken(value, "a band title")

    @field_validator("aliases")
    @classmethod
    def _aliases_are_distinct(cls, value: list[str]) -> list[str]:
        return _distinct(value, "a band")


class ComparisonBlock(BaseModel):
    """The sources of a report scored under every one of its methods, a row each.
    `base` names the source the others are measured against, and draws them as points.
    `bands` splits the rows into titled parts that share the scale, each holding its aliases.
    `order` keeps each part in the order given, or ranks it largest value first."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["comparison_matrix"] = "comparison_matrix"
    id: str
    title: str = ""
    show_as: ShowAs = "table"
    width: BlockWidth = "full"
    digits: int = Field(default=3, ge=1, le=6)
    aliases: list[str] = Field(min_length=1)
    method_ids: list[str] = Field(min_length=1)
    base: str | None = None
    bands: list[CaseBand] = Field(default_factory=list)
    order: CaseOrder = "given"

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

    def parts(self) -> list[tuple[str, str, list[str]]]:
        """Each part's title, note and aliases: the sources no band holds first and untitled,
        then each band's aliases in the band's order."""
        held = {alias for band in self.bands for alias in band.aliases}
        parts: list[tuple[str, str, list[str]]] = []
        loose = [alias for alias in self.aliases if alias not in held]
        if loose:
            parts.append(("", "", loose))
        parts.extend((band.title, band.note, list(band.aliases)) for band in self.bands)
        return parts

    @model_validator(mode="after")
    def _base_and_bands_name_listed_aliases_once(self) -> ComparisonBlock:
        if self.base is not None and self.base not in self.aliases:
            raise ValueError(f"the base {self.base} is not one of the comparison's aliases")
        if self.bands and self.base is None:
            titles = ", ".join(band.title for band in self.bands)
            raise ValueError(f"the bands {titles} need a base")
        seen: set[str] = set()
        for band in self.bands:
            for alias in band.aliases:
                if alias not in self.aliases:
                    raise ValueError(
                        f"the band {band.title!r} names {alias}, not one of the comparison's "
                        "aliases"
                    )
                if alias in seen:
                    raise ValueError(f"the bands name {alias} twice")
                seen.add(alias)
        return self


class RollupBlock(BaseModel):
    """The sources of a report summed under one method, grouped by what `by` names."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["portfolio_rollup"] = "portfolio_rollup"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    digits: int = Field(default=3, ge=1, le=6)
    aliases: list[str] = Field(min_length=1)
    method_id: str
    by: RollupGrouping
    order: StageOrder = "chain"

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("aliases")
    @classmethod
    def _aliases_are_distinct(cls, value: list[str]) -> list[str]:
        return _distinct(value, "a roll-up")

    @model_validator(mode="after")
    def _a_ranked_order_only_applies_to_stage(self) -> RollupBlock:
        if self.order == "ranked" and self.by != "stage":
            raise ValueError(f"a roll-up by {self.by} takes no ranked order")
        return self


class ContributionBlock(BaseModel):
    """One source's impact decomposed over the view `by` names; with `stage`, a decomposition by
    process lists what that stage's own processes take in and emit."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["contribution"] = "contribution"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    digits: int = Field(default=3, ge=1, le=6)
    alias: str
    method_id: str
    by: ContributionView
    stage: str | None = None
    order: StageOrder = "chain"
    top_n: int = TOP_N
    cutoff: float = CUTOFF
    max_level: int = MAX_LEVEL
    max_nodes: int = MAX_NODES

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("stage")
    @classmethod
    def _stage_is_spoken(cls, value: str | None) -> str | None:
        return None if value is None else spoken(value, "a stage")

    @model_validator(mode="after")
    def _a_ranked_order_only_applies_to_stage(self) -> ContributionBlock:
        if self.order == "ranked" and self.by != "stage":
            raise ValueError(f"a contribution by {self.by} takes no ranked order")
        return self

    @model_validator(mode="after")
    def _a_stage_only_applies_to_process(self) -> ContributionBlock:
        if self.stage is not None and self.by != "process":
            raise ValueError(f"a contribution by {self.by} takes no stage")
        return self


class AttributionBlock(BaseModel):
    """What accounts for the difference between two sources' impacts under one method: it splits
    the difference by life-cycle stage and by nothing else; with no `by`, it answers
    not_available."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["difference_attribution"] = "difference_attribution"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    digits: int = Field(default=3, ge=1, le=6)
    base_alias: str
    other_alias: str
    method_id: str
    by: AttributionAxis | None = None

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")


class SensitivityBlock(BaseModel):
    """One source's spread under the study `mode` names, a Monte Carlo one reading its run.
    `draw` draws the study's intervals or, for a Monte Carlo run, its draws in bins."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["sensitivity"] = "sensitivity"
    id: str
    title: str = ""
    show_as: ShowAs = "chart"
    width: BlockWidth = "full"
    digits: int = Field(default=3, ge=1, le=6)
    alias: str
    mode: SensitivityMode
    run_id: uuid.UUID | None = None
    draw: SensitivityDraw = "interval"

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
        if self.draw == "distribution" and self.mode != "monte_carlo":
            raise ValueError(f"a {self.mode} sensitivity draws no distribution")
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


class StageMatrixBlock(BaseModel):
    """One source's impact under several methods, one life-cycle stage a column and a total
    column where `total` asks for one. `stages` declares the columns in their order and the
    chain's holds their order otherwise; `labels` names methods in the author's words; `digits`
    states the significant figures of every cell."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["stage_matrix"] = "stage_matrix"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    digits: int = Field(default=3, ge=1, le=6)
    alias: str
    method_ids: list[str] = Field(min_length=1)
    stages: list[str] | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    total: bool = True

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("width")
    @classmethod
    def _width_is_full(cls, value: BlockWidth) -> BlockWidth:
        return _full_width_only(value, "results table")

    @field_validator("method_ids")
    @classmethod
    def _methods_are_distinct_and_spoken(cls, value: list[str]) -> list[str]:
        _distinct(value, "a stage matrix's methods")
        for method_id in value:
            spoken(method_id, "a method id")
        return value

    @field_validator("stages")
    @classmethod
    def _stages_are_distinct_and_spoken(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("a stage matrix's stages holds no name")
        _distinct(value, "a stage matrix's stages")
        for stage in value:
            spoken(stage, "a stage")
        return value

    @field_validator("labels")
    @classmethod
    def _labels_are_spoken(cls, value: dict[str, str]) -> dict[str, str]:
        for label in value.values():
            spoken(label, "a method label")
        return value

    @model_validator(mode="after")
    def _labels_name_listed_methods(self) -> StageMatrixBlock:
        for key in self.labels:
            if key not in self.method_ids:
                raise ValueError(f"a label names {key}, not one of the stage matrix's methods")
        return self


class ParameterTableBlock(BaseModel):
    """One source's parameters: each parameter's name, what it is, its value, unit, spread and
    the cases that set it. `names` lists the parameters shown and the system's holds their order
    otherwise; `only` keeps the uncertain ones or those a case sets; `labels` states what a
    parameter is in the author's words; `digits` states the significant figures of every
    value."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["parameter_table"] = "parameter_table"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    digits: int = Field(default=3, ge=1, le=6)
    alias: str
    names: list[str] | None = None
    only: ParameterOnly | None = None
    labels: dict[str, str] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("names")
    @classmethod
    def _names_are_distinct_and_spoken(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("a parameter table's names holds no name")
        _distinct(value, "a parameter table's names")
        for name in value:
            spoken(name, "a parameter name")
        return value

    @field_validator("labels")
    @classmethod
    def _labels_are_spoken(cls, value: dict[str, str]) -> dict[str, str]:
        for key, label in value.items():
            spoken(key, "a parameter label's name")
            spoken(label, "a parameter label")
        return value

    @field_validator("width")
    @classmethod
    def _width_is_full(cls, value: BlockWidth) -> BlockWidth:
        return _full_width_only(value, "parameter table")


class PinnedSource(BaseModel):
    """What one cited source counted and reported separately when a pin was written."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    avoided_products: bool = False
    stages: list[str] = Field(default_factory=list)
    label: str = ""


class ResultFact(BaseModel):
    """One fact a headline states beside its result: the label the author writes in the report's
    language, and the key of the source's metadata whose value it prints."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    key: str

    @field_validator("label")
    @classmethod
    def _label_is_spoken(cls, value: str) -> str:
        return spoken(value, "a fact label")

    @field_validator("key")
    @classmethod
    def _key_is_spoken(cls, value: str) -> str:
        return spoken(value, "a metadata key")


class KeyResultBlock(BaseModel):
    """One source's score under one method, printed at the digits the block states, with what the
    result is per and at most three facts the source's metadata states.

    `per` names the metadata key whose words say what the result is per, and none where the
    engine words it from the source's demand."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["key_result"] = "key_result"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    alias: str
    method_id: str
    digits: int = Field(default=4, ge=1, le=6)
    per: str | None = None
    facts: list[ResultFact] = Field(default_factory=list, max_length=3)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("per")
    @classmethod
    def _per_is_spoken(cls, value: str | None) -> str | None:
        return None if value is None else spoken(value, "a per key")

    @field_validator("facts")
    @classmethod
    def _each_fact_names_its_key_once(cls, value: list[ResultFact]) -> list[ResultFact]:
        _distinct([fact.key for fact in value], "a headline")
        return value


class NarrativeBlock(BaseModel):
    """Prose whose every figure is a placeholder, with the claims it declares over them.

    A prompt names what is still to be written, where its body will stand.

    `pinned` holds the figure each cited term answered when the narrative was written, and
    `pinned_hashes` the content hash of each source alias those figures were read from and
    `pinned_sources` what each counted and per what it was stated; its staleness is graded
    against them."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["narrative"] = "narrative"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    body: str = ""
    prompt: str = ""
    declared_ranks: list[RankClaim] = Field(default_factory=list)
    declared_signs: list[SignClaim] = Field(default_factory=list)
    pinned: dict[str, float | str] = Field(default_factory=dict)
    pinned_hashes: dict[str, str] = Field(default_factory=dict)
    pinned_sources: dict[str, PinnedSource] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("body")
    @classmethod
    def _body_is_spoken(cls, value: str) -> str:
        return value if value == "" else spoken(value, "a narrative body")

    @field_validator("prompt")
    @classmethod
    def _prompt_is_spoken(cls, value: str) -> str:
        return value if value == "" else spoken(value, "a prompt")

    @model_validator(mode="after")
    def _body_or_prompt(self) -> NarrativeBlock:
        has_body = bool(self.body)
        has_prompt = bool(self.prompt)
        if not has_body and not has_prompt:
            raise ValueError("a narrative holds a body, or a prompt for one")
        if has_body and has_prompt:
            raise ValueError("a narrative holds a body or a prompt, never both")
        if has_prompt:
            if "{{" in self.prompt:
                raise ValueError("a prompt cites no figure")
            if (
                self.declared_ranks
                or self.declared_signs
                or self.pinned
                or self.pinned_hashes
                or self.pinned_sources
            ):
                raise ValueError("a prompt declares no claim and pins no figure")
        return self


class ProductImageBlock(BaseModel):
    """A picture a person uploads to the report, under the words a reader hears in place of it
    and the credit it prints. The report holds the bytes and this block their record, so a write
    that changes the words of the block keeps the image."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["product_image"] = "product_image"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    alt: str
    credit: str = ""

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")

    @field_validator("alt")
    @classmethod
    def _alt_is_spoken(cls, value: str) -> str:
        return spoken(value, "alt")


class ModelGraphBlock(BaseModel):
    """One source's model by life-cycle stage under one method, drawn as the stage boxes and the
    arrows between them, or listed where the layout gives way to the list."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["model_graph"] = "model_graph"
    id: str
    title: str = ""
    width: BlockWidth = "full"
    alias: str
    method_id: str

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a block id")


ReportBlock = Annotated[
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
    | NarrativeBlock,
    Field(discriminator="kind"),
]


def aliases_of(block: ReportBlock) -> list[str]:
    """Every source alias the block reads, in the order it names them."""
    if isinstance(block, (ComparisonBlock, RollupBlock)):
        return list(block.aliases)
    if isinstance(
        block,
        (
            ContributionBlock,
            KeyResultBlock,
            ModelGraphBlock,
            SensitivityBlock,
            StageMatrixBlock,
            ParameterTableBlock,
        ),
    ):
        return [block.alias]
    if isinstance(block, AttributionBlock):
        return [block.base_alias, block.other_alias]
    return []


def methods_of(block: ReportBlock) -> list[str]:
    """The methods a block is scored under, in the order it names them."""
    if isinstance(block, ComparisonBlock):
        return list(block.method_ids)
    if isinstance(block, StageMatrixBlock):
        return list(block.method_ids)
    if isinstance(
        block, AttributionBlock | ContributionBlock | KeyResultBlock | ModelGraphBlock | RollupBlock
    ):
        return [block.method_id]
    return []


class NamedGroup(BaseModel):
    """An ordered run of blocks a report shows as one numbered section, or as its opening where
    `place` names one: the opening stands first and takes no number."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    description: str = ""
    place: GroupPlace = "section"
    blocks: list[ReportBlock] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id_is_a_name(cls, value: str) -> str:
        return named(value, "a group id")

    @field_validator("title")
    @classmethod
    def _title_is_spoken(cls, value: str) -> str:
        return spoken(value, "a group title")

    def block_ids(self) -> list[str]:
        """The id of each block the group holds, in order."""
        return [block.id for block in self.blocks]


class Group(Protocol):
    """A named run of entries as a fault check reads it."""

    id: str
    place: GroupPlace

    def block_ids(self) -> list[str]:
        """The id of each entry the group holds, in order."""
        ...


def groups_fault(groups: Sequence[Group], owner: str) -> str | None:
    """The first fault among groups for the owner: a group id twice, two openings, an opening
    that is not first, or a block id twice."""
    group_ids = [group.id for group in groups]
    repeated_groups = twice(group_ids)
    if repeated_groups is not None:
        return f"{owner} names group {repeated_groups} twice"
    openings = [group.id for group in groups if group.place == "opening"]
    if len(openings) > 1:
        return f"{owner} holds two openings, {openings[0]} and {openings[1]}"
    if openings and groups[0].id != openings[0]:
        return f"the opening {openings[0]} stands first"
    block_ids = [block for group in groups for block in group.block_ids()]
    repeated_blocks = twice(block_ids)
    if repeated_blocks is not None:
        return f"{owner} names block {repeated_blocks} twice"
    return None


class ReportCover(BaseModel):
    """The four fields a report prints on its cover, each left out where it holds nothing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    client: str = ""
    author: str = ""
    version: str = ""
    date: str = ""


class TitlePins(BaseModel):
    """The figures a block's title cites, the hashes of the sources they were read from and what
    each source counted and per what it was stated, pinned when the block was written."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    figures: dict[str, float | str] = Field(default_factory=dict)
    hashes: dict[str, str] = Field(default_factory=dict)
    sources: dict[str, PinnedSource] = Field(default_factory=dict)


class TakenTemplate(BaseModel):
    """The revision of a template a report took, with the look and the settings that revision
    states, which never change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: uuid.UUID
    revision: int = Field(ge=1)
    name: str
    look: str
    settings: LookSettings

    @field_validator("name")
    @classmethod
    def _name_is_spoken(cls, value: str) -> str:
        return spoken(value, "a template name")

    @field_validator("look")
    @classmethod
    def _look_is_a_name(cls, value: str) -> str:
        return named(value, "a look")


class ReportDocument(BaseModel):
    """A report: its sources, its named groups of blocks, its language, the look it prints in, the
    settings it states and the template it took, and its cover."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    title: str
    description: str = ""
    look: str | None = None
    settings: LookSettings = LookSettings()
    template: TakenTemplate | None = None
    language: Language = "en"
    cover: ReportCover = ReportCover()
    sources: list[SourceRef] = Field(default_factory=list)
    groups: list[NamedGroup] = Field(default_factory=list)
    images: dict[str, ReportImage] = Field(default_factory=dict)
    title_pins: dict[str, TitlePins] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def _title_holds_a_word(cls, value: str) -> str:
        if slug(value, "-") == "":
            raise ValueError("a report title holds a letter or a digit")
        return value

    @field_validator("look")
    @classmethod
    def _look_is_a_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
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
        groups_found = groups_fault(self.groups, "the report")
        if groups_found is not None:
            raise ValueError(groups_found)
        openings = [group.id for group in self.groups if group.place == "opening"]
        if self.settings.appendix in openings:
            raise ValueError(
                f"the appendix starts at a section, and {self.settings.appendix} is the opening"
            )
        ids = [block.id for block in self.blocks()]
        pictured = {block.id for block in self.blocks() if isinstance(block, ProductImageBlock)}
        stray_images = [key for key in self.images if key not in pictured]
        if stray_images:
            raise ValueError(
                f"the report holds an image for block {stray_images[0]}, which is no "
                "product_image block"
            )
        held = set(ids)
        stray_pins = [key for key in self.title_pins if key not in held]
        if stray_pins:
            raise ValueError(
                f"the report holds a title pin for block {stray_pins[0]}, which the report holds "
                "not"
            )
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

    def drawn_look(self) -> str:
        """Its own look, else its template's, else `DEFAULT_LOOK`."""
        if self.look is not None:
            return self.look
        return self.look_under()

    def look_under(self) -> str:
        """Its template's look, else `DEFAULT_LOOK`."""
        if self.template is not None:
            return self.template.look
        return DEFAULT_LOOK

    def drawn_settings(self) -> LookSettings:
        """Its own settings over its template's, or its own alone."""
        under = self.template.settings if self.template is not None else LookSettings()
        return settled(self.settings, under)

    def numbered(self) -> dict[str, SectionNumber]:
        """The number each group is read by, lettered from the appendix its drawn settings
        name."""
        return section_numbers(self.groups, self.drawn_settings().appendix)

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


def next_entry(log: Sequence[ReportLogEntry], actor: Actor, message: str) -> ReportLogEntry:
    """The entry of the next write, dated now, at seq 1 over an empty log."""
    return ReportLogEntry(
        seq=1 if not log else log[-1].seq + 1,
        timestamp=datetime.now(UTC),
        actor=actor,
        message=message,
    )


def log_fault(log: Sequence[ReportLogEntry], what: str) -> str | None:
    """The fault of a log whose seqs are not 1 to its length in order, naming what it logs."""
    seqs = [entry.seq for entry in log]
    if seqs != list(range(1, len(seqs) + 1)):
        return f"a {what} log holds seqs 1 to {len(seqs)} in order"
    return None


class StoredReport(BaseModel):
    """A report as a store keeps it: its document and the log of every write, seqs 1 to n."""

    model_config = ConfigDict(frozen=True)

    document: ReportDocument
    log: list[ReportLogEntry] = Field(min_length=1)
    deleted: bool = False

    @model_validator(mode="after")
    def _the_log_is_counted_from_one(self) -> StoredReport:
        fault = log_fault(self.log, "report")
        if fault is not None:
            raise ValueError(fault)
        return self

    @property
    def seq(self) -> int:
        """The seq of the last write."""
        return self.log[-1].seq


class GroupHeading(BaseModel):
    """A group as a listing names it: the number of its section, none for the opening, and its
    title."""

    id: str
    title: str
    number: str | None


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


class SectionNumber(NamedTuple):
    """How a group is read: its printed number, none for the opening, and whether it stands in
    the appendix."""

    printed: str | None
    appendix: bool


def _lettered(position: int) -> str:
    """The letter of a section position in the appendix, from 1: A to Z, then AA, AB."""
    letters = ""
    while position:
        position, remainder = divmod(position - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def section_numbers(groups: Iterable[NamedGroup], appendix: str | None) -> dict[str, SectionNumber]:
    """The number each group is read by: none for the opening, each section from 1 up to the
    group of the appendix id, and it and every later one lettered from A, where the report holds
    a section of that id."""
    numbers: dict[str, SectionNumber] = {}
    counted = 0
    lettered = 0
    in_appendix = False
    for group in groups:
        if group.place == "opening":
            numbers[group.id] = SectionNumber(None, False)
            continue
        if not in_appendix and group.id == appendix:
            in_appendix = True
        if in_appendix:
            lettered += 1
            numbers[group.id] = SectionNumber(_lettered(lettered), True)
        else:
            counted += 1
            numbers[group.id] = SectionNumber(str(counted), False)
    return numbers


def summary_of(record: StoredReport) -> ReportSummary:
    """The listing of a stored report, dated and signed by its last log entry."""
    last = record.log[-1]
    numbers = record.document.numbered()
    return ReportSummary(
        id=record.document.id,
        title=record.document.title,
        seq=last.seq,
        updated_at=last.timestamp,
        updated_by=last.actor,
        sources=list(record.document.sources),
        groups=[
            GroupHeading(id=group.id, title=group.title, number=numbers[group.id].printed)
            for group in record.document.groups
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


def no_report_image(report_id: uuid.UUID, sha256: str) -> NotFound:
    """The miss every store raises for an image of a report it holds not."""
    return NotFound(f"report {report_id} holds no image {sha256}")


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
    version it holds not. `put_image` keeps the bytes of an image beside the report and answers
    their record, raising the store's miss for a report it holds not, and the same content twice
    is one image; `image` answers the bytes of an image a report holds, raising
    `no_report_image` for one it holds not. `changes` yields the id of every record any process
    writes, from the moment it is called."""

    async def summaries(self, *, deleted: bool = False) -> list[ReportSummary]: ...

    async def get(self, report_id: uuid.UUID) -> StoredReport: ...

    async def commit(self, record: StoredReport, *, base: int | None) -> None: ...

    async def delete(self, report_id: uuid.UUID, *, base: int) -> None: ...

    async def version(self, report_id: uuid.UUID, seq: int) -> ReportDocument: ...

    async def put_image(self, report_id: uuid.UUID, content: bytes) -> ReportImage: ...

    async def image(self, report_id: uuid.UUID, sha256: str) -> bytes: ...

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
    nothing. A write that names a `base` raises `moved_report` where the store moved past it.
    `put_image` keeps the bytes of an image beside the report and answers their record, and
    `image` answers the bytes of an image the report holds."""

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

    async def put_image(self, report_id: uuid.UUID, content: bytes) -> ReportImage: ...

    async def image(self, report_id: uuid.UUID, sha256: str) -> bytes: ...

    def changes(self) -> AsyncIterator[uuid.UUID]: ...
