"""The shapes a report hydrates to: its sources, its tables, its gates and its prose.

Every figure these shapes carry comes from a pinned product system through the engine. A source
answers its state, and a block over a source the engine could not read answers `partial` or
`unavailable` naming it, never a number it does not have. `HydratedSource.reason` is None exactly
when its state is `ok`, and `HydratedReport.blocks` is keyed by block id.

The builders below turn one block and the results the engine answered into one table: every score
cell is the engine's value times the source's quantity, and a share is read from the result
where it holds one, computed only where the table sums several results. `table_values` names the
figures a narrative may cite in such a table, `evaluate_gate` evaluates the checks a gate block
names, `report_check` states what checking a hydrated report found, and `moved_lines` names each
figure and source a narrative's pins have moved past.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Literal, assert_never, get_args

from pydantic import BaseModel, Field, JsonValue, model_validator

from ecosemantic.compute.boundary import comparable
from ecosemantic.compute.charts import Chart
from ecosemantic.compute.labels import (
    column_labels,
    distinct_keys,
    full_label,
    row_key,
    separate_label,
    short_label,
    stage_key,
    stage_label,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stage_graph import AMOUNT_DIGITS, StageGraph
from ecosemantic.compute.stage_layout import StageLayout, stage_layout
from ecosemantic.compute.stages import (
    NEGLIGIBLE_SHARE,
    StageSplit,
    TakenAway,
    stage_keys,
)
from ecosemantic.compute.words import (
    ReportWords,
    WordKey,
    printed_amount,
    printed_literal,
    printed_number,
    rendered,
    said,
)
from ecosemantic.errors import Invalid, build_label
from ecosemantic.model.entities import Method, method_by_id
from ecosemantic.model.refs import (
    BackgroundRef,
    Database,
    ForegroundRef,
    LinkedProcessRef,
)
from ecosemantic.model.units import symbol
from ecosemantic.ports.images import ReportImage
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    BlockKind,
    BlockWidth,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    GateCheck,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    ReportBlock,
    ReportDocument,
    ReportedSeparately,
    ReportLogEntry,
    RollupBlock,
    RollupGrouping,
    SensitivityBlock,
    SourceTableBlock,
    StageOrder,
    UpstreamPart,
    aliases_of,
)
from ecosemantic.ports.types import (
    Cut,
    MonteCarloCategory,
    Run,
    Score,
    fraction_of,
)

RunColumn = Literal["median", "p2_5", "p97_5", "n"]

if TYPE_CHECKING:
    from ecosemantic.compute.titles import TitleRead

SourceState = Literal[
    "ok",
    "system_missing",
    "version_missing",
    "variant_missing",
    "variant_stale",
    "link_missing",
    "link_invalid",
    "database_missing",
    "other_build",
    "no_reference_process",
    "stage_missing",
    "nothing_counted",
    "shared_taking",
    "loop_without_credit",
]
BlockState = Literal["ok", "partial", "unavailable", "not_available"]
BlockCause = Literal[
    "outside_the_engine",
    "source_unread",
    "method_missing",
    "score_missing",
    "share_undefined",
    "no_rows",
    "run_missing",
    "run_moved",
    "run_unfinished",
    "run_other_demand",
    "run_other_boundary",
    "variant_without_run",
    "figure_missing",
    "figure_unstated",
    "metadata_missing",
    "no_stages",
    "stage_missing",
    "parameter_missing",
    "sources_differ",
    "does_not_close",
    "prompt_unanswered",
]
GateOutcome = Literal["pass", "warn", "fail"]
StalenessGrade = Literal["none", "review", "rewrite", "broken"]
Cell = int | float | str | None
TextKind = Literal["text"]
ShareKind = Literal["direct", "own", "upstream", "plain"]
LeadRunStyle = Literal["plain", "strong", "code"]


def _state_names_its_causes(
    block_id: str, what: str, state: BlockState, causes: Sequence[BlockCause]
) -> None:
    """Refuse a block that names a cause twice, one that is ok and names a cause, and one that is
    not ok and names none. `what` names the shape of block the refusal speaks of."""
    for index, cause in enumerate(causes):
        if cause in causes[:index]:
            raise ValueError(f"{what} {block_id!r} repeats the cause {cause!r}")
    if state == "ok" and causes:
        raise ValueError(f"{what} {block_id!r} is ok and names the causes {list(causes)}")
    if state != "ok" and not causes:
        raise ValueError(f"{what} {block_id!r} is {state} and names no cause")


class HydratedSource(BaseModel):
    """A source as the store and the engine answered it: the state it was found in, and what was
    read of it where anything was, with what it reports separately and counts, whether it counts
    or separates avoided products, and whether the model's questions were answered."""

    alias: str
    label: str
    product_system_id: uuid.UUID
    content_hash: str
    short_hash: str
    variant: str | None
    quantity: float
    role: str | None
    metadata: dict[str, JsonValue]
    name: str | None
    current_hash: str | None
    current: bool
    unit: str | None
    reference_product: str | None
    database: Database | None
    state: SourceState
    reason: str | None
    reported_separately: ReportedSeparately | None
    avoided: list[str]
    avoided_label: str | None
    stages_out: list[str]
    counted: list[str]
    counts_avoided: bool
    separates_avoided: bool
    decided: bool


def separate_names(source: HydratedSource) -> list[str]:
    """The names of what stands beside a source's total: its stages left out and then its
    avoided products where they have a name of their own."""
    names = list(source.stages_out)
    if source.avoided_label is not None and source.avoided_label not in names:
        names.append(source.avoided_label)
    return names


def separate_by_none(sides: Sequence[HydratedSource]) -> list[str]:
    """Each name left out by a side and counted by no side, once, in the order met."""
    counted = {stage for side in sides for stage in side.counted}
    return list(
        dict.fromkeys(
            stage for side in sides for stage in separate_names(side) if stage not in counted
        )
    )


class SourceBoundary(BaseModel):
    """What one source of a report counts: the stages it counts and leaves aside, whether it
    counts or separates avoided products, whether anybody decided them, and each method a headline
    or a block by stage states over it with the amounts below zero the source counts there, times
    the source's quantity; each avoided product the source counts; and each exchange below zero
    no avoided word marks."""

    alias: str
    stages_out: list[str]
    counted: list[str]
    counts_avoided: bool
    separates_avoided: bool
    decided: bool
    taken: dict[str, list[TakenAway]] = Field(default_factory=dict)
    counted_avoided: list[str]
    unmarked: list[str]


@dataclass(frozen=True)
class RunDraws:
    """A Monte Carlo run's categories, the source's reported score and each method's unit."""

    categories: Sequence[MonteCarloCategory]
    reported: Mapping[str, float]
    units: Mapping[str, str]


class TableColumn(BaseModel):
    """One column of a hydrated table: the key its cells are cited by, the label it is named by,
    the short one where the full one is long, the unit its cells are stated in and whether it
    states a stage reported separately."""

    key: str
    label: str
    short_label: str
    unit: str | None = None
    separate: bool = False


class TableRow(BaseModel):
    """One row of a hydrated table: the key its figures are cited by, one cell a column, and each
    cell as its column prints it, with the term a narrative cites each cell by. `unit`, `method_id`
    and `family` state the unit, method and family of the row's own figures; `separate` states a row
    reported separately."""

    key: str
    label: str
    cells: list[Cell]
    printed: list[str]
    terms: list[str | None] = Field(default_factory=list)
    unit: str | None = None
    method_id: str | None = None
    family: str | None = None
    separate: bool = False


class LeadRun(BaseModel):
    """One run of a table's lead sentence: its text and how it is drawn."""

    text: str
    style: LeadRunStyle


class ListedField(BaseModel):
    """One long metadata key of a listed source and its value."""

    key: str
    value: str


class ListedSource(BaseModel):
    """A source whose long metadata is listed under its table, by number and label."""

    number: int
    label: str
    fields: list[ListedField]


class SharedSources(BaseModel):
    """What every source of a source table shares: the system name, database name, quantity, unit
    and content hash, each None where the sources do not all share it, and whether all are read
    and current."""

    system: str | None
    database: str | None
    quantity: float | None
    unit: str | None
    content_hash: str | None
    read: bool
    current: bool


class HydratedTable(BaseModel):
    """A block that answers figures: its rows, the state it could be read in, and what it lacks.

    `missing` names each source or row the table could not answer, and `causes` names why the
    table is not ok, which a caller needs to tell a reader what the figure lacks; `separate` names
    the stages its total leaves out."""

    form: Literal["table"] = "table"
    kind: BlockKind
    id: str
    title: str
    state: BlockState
    causes: list[BlockCause] = Field(default_factory=list)
    reason: str | None = None
    method_id: str | None = None
    total: float | None = None
    columns: list[TableColumn] = Field(default_factory=list)
    rows: list[TableRow] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    lead: list[LeadRun] = Field(default_factory=list)
    listed: list[ListedSource] = Field(default_factory=list)
    drawn: list[Chart] = Field(default_factory=list)
    unprinted: list[str] = Field(default_factory=list)
    separate: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _causes_state_why_the_table_is_not_ok(self) -> HydratedTable:
        _state_names_its_causes(self.id, "table", self.state, self.causes)
        if self.causes and self.reason is None:
            raise ValueError(f"table {self.id!r} names the causes {self.causes} and no reason")
        return self

    @model_validator(mode="after")
    def _each_row_holds_one_entry_a_column(self) -> HydratedTable:
        for row in self.rows:
            if len(row.cells) != len(self.columns) or len(row.printed) != len(self.columns):
                raise ValueError(
                    f"row {row.key!r} holds {len(row.cells)} cells and {len(row.printed)} "
                    f"printed cells where its {len(self.columns)} columns state one of each"
                )
            if row.terms and len(row.terms) != len(self.columns):
                raise ValueError(
                    f"row {row.key!r} holds {len(row.terms)} terms where its "
                    f"{len(self.columns)} columns state one of each"
                )
        return self


class GateFinding(BaseModel):
    """What one check of a compliance gate found."""

    check: GateCheck
    check_label: str
    outcome: GateOutcome
    outcome_label: str
    detail: str


class HydratedGate(BaseModel):
    """A compliance gate evaluated: each check's finding, and the lines it shows."""

    form: Literal["gate"] = "gate"
    kind: BlockKind
    id: str
    title: str
    passed: bool
    findings: list[GateFinding]
    notices: list[str]


class Side(BaseModel):
    """One source's boundary in a cited figure: its alias, the stages it leaves out and counts,
    and whether it counts or separates avoided products."""

    source: str
    stages_out: list[str]
    counted: list[str]
    counts_avoided: bool
    separates_avoided: bool


class PlaceholderValue(BaseModel):
    """A figure a narrative cites: its value, the unit it is stated in, and the method and family
    it came from. A value of no category names neither. A count states a whole number and prints
    its digits without grouping."""

    key: str
    value: float
    unit: str
    method_id: str | None
    family: str | None
    count: bool = False
    counted_against: str | None = None
    sides: list[Side] = Field(default_factory=list)


def family_of(method: Method) -> str:
    """The family of a method's category: its database and impact method joined."""
    return ", ".join(method.tuple[:2])


class CitedText(BaseModel):
    """A text or number cited from a source's metadata: its text as JSON writes it, and the
    number the metadata states where it states one."""

    key: str
    text: str
    number: float | int | None = None


class MissingValue(BaseModel):
    """A cited ref that answers nothing, and why."""

    key: str
    cause: BlockCause
    reason: str


Cited = PlaceholderValue | CitedText
Held = Cited | MissingValue


class BareNumberFinding(BaseModel):
    """A number a narrative types rather than cites, and the cited figures it could mean."""

    text: str
    start: int
    value: float
    matches: list[str]


class MovedFigure(BaseModel):
    """A figure a narrative pinned and the one the report holds now, where the two have moved
    apart far enough to grade."""

    key: str
    pinned: float | str
    current: float | str | None
    unit: str | None
    grade: StalenessGrade


class MovedSource(BaseModel):
    """A source alias whose hash the report holds now differs from the one pinned, whose counted
    stages differ from those pinned, or which the report holds not."""

    alias: str
    pinned_hash: str
    current_hash: str | None
    counts_other_stages: bool = False


class NarrativeCheck(BaseModel):
    """A narrative checked against the figures a hydrated report holds, with the cause of each
    term that does not resolve."""

    rendered: str | None
    terms: dict[str, Cited]
    missing: list[str]
    causes: list[BlockCause] = Field(default_factory=list)
    bare_numbers: list[BareNumberFinding]
    claim_errors: list[str]
    staleness: StalenessGrade
    moved: list[MovedFigure]
    moved_sources: list[MovedSource]
    open_points: list[str]


class TextPart(BaseModel):
    """The text a narrative body holds between its placeholders."""

    kind: TextKind = "text"
    text: str


class PlaceholderPart(BaseModel):
    """One placeholder as the body writes it, the term it states, and the figure prose prints it
    as where the report answers that term."""

    kind: Literal["placeholder"] = "placeholder"
    source: str
    term: str
    printed: str | None


BodyPart = Annotated[TextPart | PlaceholderPart, Field(discriminator="kind")]


class CitedFigure(BaseModel):
    """One figure a narrative cites: the term it answers, the placeholder that cites it, the label
    it is read by, the figure as prose prints it, the block and the source it was read from, and
    that source's hashes."""

    key: str
    placeholder: str
    label: str
    printed: str
    block_id: str | None
    alias: str | None
    content_hash: str | None
    short_hash: str | None


class ReportMethod(BaseModel):
    """One impact method a block of a report names: the short label a person picks it by, its full
    label, its unit and the family it belongs to."""

    id: str
    short_label: str
    label: str
    unit: str | None
    family: str | None


class TextRun(BaseModel):
    """A run of a narrative body that cites no figure."""

    kind: TextKind = "text"
    text: str


class FigureRun(BaseModel):
    """A run of a narrative body that cites one figure, with what the figure is derived from."""

    kind: Literal["figure"] = "figure"
    text: str
    term: str
    derivation: str
    cites: list[CitedFigure]


ProseRun = Annotated[TextRun | FigureRun, Field(discriminator="kind")]


class PrintedFact(BaseModel):
    """One fact a headline prints beside its result: the label the author wrote, and the words the
    source's metadata states under the key the fact names."""

    label: str
    value: str


class HydratedHeadline(BaseModel):
    """One block that answers a single number: the figure the engine answered and its unit, the
    number as the block prints it, what the result is per, the case and the method it was read
    under, and each fact beside it. `separate` states the stages reported separately.

    `causes` names why the result is not ok, as a table's does: the number is answered where only
    a metadata key is missing, and `reason` names each key the source lacks."""

    form: Literal["headline"] = "headline"
    kind: BlockKind
    id: str
    title: str
    state: BlockState
    causes: list[BlockCause] = Field(default_factory=list)
    reason: str | None = None
    method_id: str | None = None
    value: float | None = None
    unit: str | None = None
    printed: str = ""
    per: str = ""
    separate: str = ""
    taken: str = ""
    case: str = ""
    method: str = ""
    facts: list[PrintedFact] = Field(default_factory=list)

    @model_validator(mode="after")
    def _causes_state_why_the_result_is_not_ok(self) -> HydratedHeadline:
        _state_names_its_causes(self.id, "headline", self.state, self.causes)
        return self


class HydratedGraph(BaseModel):
    """One block that answers a model as its life-cycle stages: the graph the engine read, where
    the layout places it drawn or listed, the counts of what it reads, the line that says what its
    figures and arrows state, and the labels each stage supplies, keyed by the stage's key.

    `causes` names why no graph is drawn, as a table's does: a graph is held exactly while the
    block is ok, and a block that is not ok holds the reason and nothing that draws."""

    form: Literal["graph"] = "graph"
    kind: BlockKind
    id: str
    title: str
    state: BlockState
    causes: list[BlockCause] = Field(default_factory=list)
    reason: str | None = None
    method_id: str | None = None
    graph: StageGraph | None = None
    layout: StageLayout | None = None
    counts: str = ""
    note: str = ""
    supplies: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _a_graph_is_held_exactly_while_the_block_is_ok(self) -> HydratedGraph:
        _state_names_its_causes(self.id, "graph", self.state, self.causes)
        if (self.graph is not None) != (self.state == "ok"):
            raise ValueError(f"graph {self.id} holds a graph exactly while it is ok")
        if (self.layout is not None) != (self.graph is not None):
            raise ValueError(f"graph {self.id} lays out exactly the graph it holds")
        return self


class HydratedNarrative(BaseModel):
    """A narrative block, the result of checking its prose, the runs it is drawn from, its body as
    the text and placeholders it holds, and the line each figure and source it has moved past
    states."""

    form: Literal["prose"] = "prose"
    kind: BlockKind
    id: str
    title: str
    prompt: str
    check: NarrativeCheck
    runs: list[ProseRun] | None = None
    parts: list[BodyPart]
    moved: list[str]


class HydratedImage(BaseModel):
    """A product image block and the image the report holds for it, or the upload it waits for.

    `image` is the record of the bytes the report holds under the id of this block, and
    `awaiting` is true exactly where it holds none: such a block draws nothing, leaves no space,
    and leaves the report passing."""

    form: Literal["image"] = "image"
    kind: BlockKind
    id: str
    title: str
    alt: str
    credit: str
    image: ReportImage | None
    awaiting: bool

    @model_validator(mode="after")
    def _a_block_awaits_exactly_while_it_holds_no_image(self) -> HydratedImage:
        if self.awaiting != (self.image is None):
            raise ValueError(f"image {self.id} awaits an upload exactly while it holds no image")
        return self


HydratedBlock = Annotated[
    HydratedTable
    | HydratedGate
    | HydratedHeadline
    | HydratedGraph
    | HydratedImage
    | HydratedNarrative,
    Field(discriminator="form"),
]


FigureLabel = Literal["figure", "table"]
ChartKind = Literal["bars", "interval", "distribution", "waterfall", "steps", "points"]


class TableLayout(BaseModel):
    """How a table is laid out: whether a comparison is transposed, whether the drawn value
    columns make it wide, and the drawn value columns each part holds."""

    transposed: bool
    wide: bool
    parts: list[list[int]]


class SectionItem(BaseModel):
    """One block of a section as it is read: the number it takes, whether it is drawn as a figure
    or as a table, the caption it is read by, the footnote that states where its figures came
    from, the width it spans, and the reader's line of a block that draws no figure or no prose,
    which is None where the block draws."""

    id: str
    number: str | None
    label: FigureLabel | None
    caption: str
    footnote: str | None
    chart: ChartKind | None
    table: bool
    width: BlockWidth
    layout: TableLayout | None = None
    gap: str | None = None


def reading_of(item: SectionItem) -> str:
    """A block as the report reads it by: its number and caption where it has them."""
    return item.caption if item.number is None else f"{item.number} {item.caption}"


class HydratedSection(BaseModel):
    """One section of a report: the group it shows, each block the group holds in the order it
    holds them, the number the report reads the section by, none for its opening, and whether it
    stands in the appendix."""

    id: str
    number: str | None
    appendix: bool
    title: str
    description: str
    items: list[SectionItem]


class NarrativeStatus(BaseModel):
    """One narrative's staleness, the figures and sources it has moved past, and the points it
    leaves open."""

    block_id: str
    staleness: StalenessGrade
    moved: list[MovedFigure]
    moved_sources: list[MovedSource]
    open_points: list[str]


class IncompleteBlock(BaseModel):
    """One block of a report that draws no figure or no prose, and why."""

    block_id: str
    kind: BlockKind
    state: BlockState
    causes: list[BlockCause] = Field(min_length=1)
    reason: str


class OpenPoint(BaseModel):
    """One point checking a report leaves open: the source it concerns, the block it names where
    one, and the text a person reads."""

    alias: str
    block_id: str | None
    text: str


class ReportCheck(BaseModel):
    """What checking a report found: each source's state and how many pin their current hash, each
    narrative's staleness, each gate's findings, and each block that draws no figure or no prose,
    with its causes and the reason the engine holds, and each point left open to a person."""

    id: uuid.UUID
    seq: int
    sources: list[HydratedSource]
    sources_current: int
    boundaries: list[SourceBoundary]
    narratives: list[NarrativeStatus]
    gates: list[HydratedGate]
    incomplete: list[IncompleteBlock]
    open: list[OpenPoint]
    passed: bool


class LookState(BaseModel):
    """The look a report is drawn in and the settings it is drawn by, whether this server holds
    that look, every look it holds, and the look drawn where the report states none of its own."""

    name: str
    held: bool
    looks: list[str]
    under: str
    settings: LookSettings


def look_state(document: ReportDocument, looks: Sequence[str]) -> LookState:
    """The look a report is drawn in and its settings, read against the looks a server holds."""
    name = document.drawn_look()
    return LookState(
        name=name,
        held=name in looks,
        looks=list(looks),
        under=document.look_under(),
        settings=document.drawn_settings(),
    )


class DraftLine(BaseModel):
    """One line of a draft: the section and the block it points at, and the words it reads by."""

    section_id: str
    block_id: str
    text: str


DraftNext = Literal["sources", "write", "review"]


class DraftPart(BaseModel):
    """One part of a report a reason holds back, by the section and the caption it is read under,
    and what the engine says of it where it says anything."""

    section_id: str
    block_id: str
    name: str
    reason: str | None


class DraftGroup(BaseModel):
    """One sentence of what a report lacks, how many parts it holds, and the parts it names."""

    text: str
    count: str
    parts: list[DraftPart]


class Draft(BaseModel):
    """The heading, the lines and the groups a report that does not pass opens with, and the next
    step its groups call for."""

    heading: str
    lines: list[DraftLine]
    groups: list[DraftGroup]
    next: DraftNext


class HydratedReport(BaseModel):
    """A report and everything its blocks answered: each source's state, each block keyed by its
    id, every figure its prose may cite with the placeholder that cites it, every method its blocks
    name, its opening where it holds one, the sections it is read in, the line it introduces itself
    by, what checking it found, and the log of the writes it stood at. A report that does not pass
    carries the draft it opens with, and one that passes carries none."""

    document: ReportDocument
    words: ReportWords
    look: LookState
    seq: int
    log: list[ReportLogEntry]
    sources: list[HydratedSource]
    blocks: dict[str, HydratedBlock]
    values: dict[str, Cited]
    figures: list[CitedFigure]
    methods: list[ReportMethod]
    opening: HydratedSection | None
    sections: list[HydratedSection]
    about: str
    check: ReportCheck
    draft: Draft | None

    @model_validator(mode="after")
    def _a_draft_is_held_exactly_while_the_report_does_not_pass(self) -> HydratedReport:
        if self.check.passed and self.draft is not None:
            raise ValueError(f"report {self.document.id} holds a draft while it passes")
        if not self.check.passed and self.draft is None:
            raise ValueError(f"report {self.document.id} holds no draft while it does not pass")
        return self


class Comparison(BaseModel):
    """Sources compared, and the table that compares them."""

    sources: list[HydratedSource]
    table: HydratedTable


NO_ROLE_KEY = "no_role"
UPSTREAM_KEYS: dict[UpstreamPart, WordKey] = {
    "direct": "upstream_direct",
    "linked": "upstream_linked",
    "background": "upstream_background",
}
SOURCE_KEYS: dict[str, WordKey] = {
    "label": "source_table_source",
    "system": "source_system",
    "content_hash": "source_content_hash",
    "current": "source_current",
    "quantity": "source_quantity",
    "unit": "source_unit",
    "role": "source_role",
    "variant": "source_variant",
    "state": "source_state",
}
STATE_KEYS: dict[SourceState, WordKey] = {
    "ok": "state_ok",
    "system_missing": "state_system_missing",
    "version_missing": "state_version_missing",
    "variant_missing": "state_variant_missing",
    "variant_stale": "state_variant_stale",
    "link_missing": "state_link_missing",
    "link_invalid": "state_link_invalid",
    "database_missing": "state_database_missing",
    "other_build": "state_other_build",
    "no_reference_process": "state_no_reference_process",
    "stage_missing": "state_stage_missing",
    "nothing_counted": "state_nothing_counted",
    "shared_taking": "state_shared_taking",
    "loop_without_credit": "state_loop_without_credit",
}
GATE_CHECK_KEYS: dict[GateCheck, WordKey] = {
    "hash_currency": "gate_check_hash_currency",
    "method_consistency": "gate_check_method_consistency",
    "database_consistency": "gate_check_database_consistency",
    "source_states": "gate_check_source_states",
    "prose_bindings": "gate_check_prose_bindings",
    "narrative_staleness": "gate_check_narrative_staleness",
    "required_metadata": "gate_check_required_metadata",
}
GATE_OUTCOME_KEYS: dict[GateOutcome, WordKey] = {
    "pass": "gate_outcome_pass",
    "warn": "gate_outcome_warn",
    "fail": "gate_outcome_fail",
}
SHARE_KEYS: dict[ShareKind, WordKey] = {
    "direct": "share_direct",
    "own": "share_own",
    "upstream": "share_upstream",
    "plain": "share_plain",
}
LINE_KEYS: dict[ShareKind, WordKey] = {
    "direct": "line_direct",
    "own": "line_own",
    "upstream": "line_upstream",
    "plain": "line_plain",
}
DIGITS = 3
TRANSPOSE_FROM = 7
WIDE_FROM = 7
PART_COLUMNS = 12
SOURCE_COLUMNS = (
    "system",
    "content_hash",
    "quantity",
    "unit",
    "state",
    "current",
)


def keyed(rows: list[TableRow]) -> list[TableRow]:
    """The rows with the keys two of them share told apart, as `distinct_keys` tells them
    apart."""
    keys = distinct_keys([row.key for row in rows])
    return [
        row if key == row.key else row.model_copy(update={"key": key})
        for row, key in zip(rows, keys, strict=True)
    ]


def printed_cell(cell: Cell, column: TableColumn, digits: int, language: Language) -> str:
    """A cell as its column prints it: nothing for a cell holding no figure, a text as it stands,
    a count as a whole number, a share as a percentage, and a number to so many significant figures
    in the language's notation."""
    if cell is None:
        return ""
    if isinstance(cell, str):
        return cell
    if column.key in ("level", "n", "number"):
        return str(int(cell))
    if column.unit == "%":
        return rendered(cell, "%", digits, language)
    return printed_number(cell, digits, language)


def printed_rows(
    rows: Sequence[TableRow],
    columns: Sequence[TableColumn],
    digits: int,
    language: Language,
) -> list[TableRow]:
    """The rows carrying each of their cells as its column prints it."""
    return [
        row.model_copy(
            update={
                "printed": [
                    printed_cell(cell, column, digits, language)
                    for cell, column in zip(row.cells, columns, strict=True)
                ]
            }
        )
        for row in rows
    ]


def table_layout(table: HydratedTable) -> TableLayout:
    """How a table is laid out by its kind and columns: a comparison of seven or more columns
    with fewer rows than columns is transposed and its columns are parted at twelve repeating
    the first; a stage matrix counts its unit column as no value column, is wide at seven stage
    and total columns, and repeats the unit column in each part past twelve; any other table is
    wide at seven drawn value columns parted at twelve."""
    if table.kind == "comparison_matrix":
        transposed = len(table.columns) >= TRANSPOSE_FROM and len(table.rows) < len(table.columns)
        drawn = (
            list(range(len(table.rows)))
            if transposed
            else [index for index, column in enumerate(table.columns) if column.unit != "%"]
        )
        wide = len(drawn) >= WIDE_FROM
        if len(drawn) <= PART_COLUMNS:
            parts = [drawn]
        else:
            parts = [drawn[:PART_COLUMNS]]
            at = PART_COLUMNS
            while at < len(drawn):
                chunk = drawn[at : at + PART_COLUMNS - 1]
                parts.append([drawn[0], *chunk])
                at += len(chunk)
        return TableLayout(transposed=transposed, wide=wide, parts=parts)
    if table.kind == "stage_matrix":
        unit = next(
            (index for index, column in enumerate(table.columns) if column.key == "unit"), None
        )
        values = [
            index
            for index, column in enumerate(table.columns)
            if column.key != "unit" and column.unit != "%"
        ]
        leading = [] if unit is None else [unit]
        if len(values) <= PART_COLUMNS:
            parts = [[*leading, *values]]
        else:
            parts = [
                [*leading, *values[at : at + PART_COLUMNS]]
                for at in range(0, len(values), PART_COLUMNS)
            ]
        return TableLayout(transposed=False, wide=len(values) >= WIDE_FROM, parts=parts)
    drawn = [index for index, column in enumerate(table.columns) if column.unit != "%"]
    wide = len(drawn) >= WIDE_FROM
    parts = [drawn[at : at + PART_COLUMNS] for at in range(0, len(drawn), PART_COLUMNS)]
    return TableLayout(transposed=False, wide=wide, parts=parts)


def _number(cell: Cell) -> float | None:
    """The number a cell holds, and none for a cell holding a text or nothing."""
    if cell is None or isinstance(cell, str):
        return None
    return float(cell)


def cited(table: HydratedTable) -> HydratedTable:
    """The table with each cell naming the term a narrative cites it by, and none for a cell no
    value names: a comparison's cell by its row and column, a roll-up's and a decomposition's score
    and share by its block and row, a Monte Carlo sensitivity's cell by its run, row and column, and
    none in a decomposition over paths and in a study or a source table."""
    if not table.rows:
        return table
    parts = table.kind in ("portfolio_rollup", "contribution")
    levels = any(column.key == "level" for column in table.columns)
    rows: list[TableRow] = []
    for row in table.rows:
        terms: list[str | None] = []
        for index, (column, cell) in enumerate(zip(table.columns, row.cells, strict=True)):
            number = _number(cell)
            if table.kind == "comparison_matrix":
                terms.append(None if number is None else f"score:{row.key}:{column.key}")
                continue
            if table.kind == "sensitivity":
                if number is None or column.key not in get_args(RunColumn):
                    terms.append(None)
                else:
                    terms.append(f"run:{table.id}:{row.key}:{column.key}")
                continue
            if table.kind == "difference_attribution":
                if number is None or column.key == "running":
                    terms.append(None)
                elif column.key == "change":
                    terms.append(f"part:{table.id}:{row.key}")
                else:
                    terms.append(f"share:{table.id}:{row.key}")
                continue
            if table.kind == "stage_matrix":
                if number is None or column.key == "unit":
                    terms.append(None)
                elif column.key == "total":
                    terms.append(f"total:{table.id}:{row.key}")
                else:
                    terms.append(f"part:{table.id}:{row.key}:{column.key}")
                continue
            if table.kind == "parameter_table":
                if number is None or column.key != "value" or not row.terms:
                    terms.append(None)
                else:
                    terms.append(row.terms[index])
                continue
            named = parts and number is not None and not levels and index < 2
            terms.append(
                f"{'part' if index == 0 else 'share'}:{table.id}:{row.key}" if named else None
            )
        rows.append(row.model_copy(update={"terms": terms}))
    return table.model_copy(update={"rows": rows})


def _state_of_numbers(numbers: list[float | None]) -> BlockState:
    """The state these cells answer: ok when every cell holds a number, unavailable when none
    does, and partial otherwise."""
    if numbers and all(number is not None for number in numbers):
        return "ok"
    if any(number is not None for number in numbers):
        return "partial"
    return "unavailable"


def _state_of(rows: list[TableRow]) -> BlockState:
    """The state a table of figures answers: ok when every cell holds a number, unavailable when
    none does, and partial otherwise."""
    return _state_of_numbers([_number(cell) for row in rows for cell in row.cells])


def state_of_printed(
    rows: list[TableRow], columns: list[TableColumn], unprinted: list[str]
) -> BlockState:
    """The state of a table counting only the cells of columns a surface prints."""
    hidden = set(unprinted)
    return _state_of_numbers(
        [
            _number(cell)
            for row in rows
            for column, cell in zip(columns, row.cells, strict=True)
            if column.key not in hidden
        ]
    )


def rows_of[T](carried: T | None, by: str) -> T:
    """The rows a decomposition carries on its axis; Invalid for one that carries none."""
    if carried is None:
        raise Invalid(f"the decomposition by {by} carries none of its rows")
    return carried


def located(name: str, location: str | None) -> str:
    """A name with its location in brackets, and alone where it states none."""
    return name if location is None or location == "" else f"{name} [{location}]"


def stage_entries[T](
    items: Sequence[tuple[str | None, T]],
    language: Language,
    keys: Mapping[str | None, str],
    by: Callable[[T], float | tuple[float, ...]] | None = None,
) -> list[tuple[str, str, T]]:
    """Each item's stage key, label and carried value, the named stages sorted largest first by
    `by` where given and in their order otherwise, and the unnamed stage last."""
    named = [
        (keys[stage], stage_label(stage, language), value)
        for stage, value in items
        if stage is not None
    ]
    if by is not None:
        named.sort(key=lambda entry: by(entry[2]), reverse=True)
    unnamed = [
        (keys[stage], stage_label(stage, language), value)
        for stage, value in items
        if stage is None
    ]
    return [*named, *unnamed]


def _fraction_row(key: str, label: str, score: float, fraction: float | None) -> TableRow:
    """A row stating a score and the share the result holds for it, which the table reads rather
    than recomputes."""
    return TableRow(
        key=key,
        label=label,
        cells=[score, None if fraction is None else 100 * fraction],
        printed=[],
    )


def computed_row(key: str, label: str, score: float, total: float) -> TableRow:
    """A row stating a score and its share of a total the table sums, none over a total of zero
    that nothing is a share of."""
    share = fraction_of(score, total)
    return TableRow(
        key=key, label=label, cells=[score, None if share is None else 100 * share], printed=[]
    )


def _figure(
    key: str,
    value: float,
    unit: str | None,
    method_id: str | None,
    family: str | None,
    sides: Sequence[Side],
    count: bool = False,
) -> PlaceholderValue:
    """A figure a narrative cites, its unit, method and family named where the table names them."""
    return PlaceholderValue(
        key=key,
        value=value,
        unit=unit or "",
        method_id=method_id,
        family=family,
        count=count,
        sides=list(sides),
    )


def _family(method_id: str | None, methods: Mapping[str, Method]) -> str | None:
    """The family of the method this value names, and Invalid naming a method methods holds
    not."""
    if method_id is None:
        return None
    method = methods.get(method_id)
    if method is None:
        raise Invalid(f"the table names the method {method_id}, which the report holds not")
    return family_of(method)


def share_kind(block: ContributionBlock | RollupBlock) -> ShareKind:
    """The kind of share the block's table states."""
    if isinstance(block, ContributionBlock):
        if block.stage is not None:
            return "plain"
        match block.by:
            case "process":
                return "direct"
            case "stage":
                return "own"
            case "path":
                return "upstream"
            case "flow":
                return "plain"
            case "sankey":
                raise Invalid("a sankey draws no share")
            case _:
                assert_never(block.by)
    match block.by:
        case "stage":
            return "own"
        case "source" | "role" | "direct_vs_upstream":
            return "plain"
        case _:
            assert_never(block.by)


def score_column(
    method: Method, unit: str | None, kind: ShareKind, language: Language
) -> list[TableColumn]:
    """The two columns a table of scores carries: the score under the method's labels, stated in
    its unit, and its share."""
    share = said(SHARE_KEYS[kind], language)
    return [
        TableColumn(
            key="score",
            label=full_label(method),
            short_label=short_label(method),
            unit=unit,
        ),
        TableColumn(
            key="share",
            label=share,
            short_label=share,
            unit="%",
        ),
    ]


def unavailable_table(
    block: ReportBlock, state: BlockState, causes: list[BlockCause], reason: str
) -> HydratedTable:
    """A block that answers no rows: the causes it names, and why it answers none."""
    return HydratedTable(
        kind=block.kind,
        id=block.id,
        title=block.title,
        state=state,
        causes=causes,
        reason=reason,
    )


def _counted(count: int, one: WordKey, many: WordKey, language: Language) -> str:
    """A count in words, its noun in the singular for one and in the plural otherwise."""
    if count == 1:
        return said(one, language)
    return said(many, language, n=str(count))


def _supplied(graph: StageGraph) -> dict[str, str]:
    """Each stage's key to the labels of the stages it supplies, in the graph's own order."""
    labels = {node.key: node.label for node in graph.nodes}
    supplied: dict[str, list[str]] = {node.key: [] for node in graph.nodes}
    for arrow in graph.arrows:
        supplied[arrow.provider].append(labels[arrow.consumer])
    return {key: ", ".join(names) for key, names in supplied.items()}


def unavailable_graph(
    block: ModelGraphBlock, causes: list[BlockCause], reason: str
) -> HydratedGraph:
    """A graph block that answers no graph: the causes it names, and why it answers none."""
    return HydratedGraph(
        kind=block.kind,
        id=block.id,
        title=block.title,
        state="unavailable",
        causes=causes,
        reason=reason,
        method_id=block.method_id,
    )


def graph_of(
    block: ModelGraphBlock,
    graph: StageGraph,
    split: StageSplit,
    scale: float,
    language: Language,
) -> HydratedGraph:
    """One source's model as its stages and the arrows between them, with where they stand, the
    counts of the processes, the model's stages and the links between them, the line its figures
    and arrows are explained by, and the stages each stage supplies."""
    note = (
        said("graph_note_share", language)
        if graph.shares
        else said("graph_note_amount", language, unit=graph.unit)
    )
    notes = separate_notes(split, scale, graph.unit, AMOUNT_DIGITS, language)
    if notes:
        note = " ".join([note, *notes])
    stages = [node for node in graph.nodes if node.key != graph.avoided]
    links = [
        arrow for arrow in graph.arrows if graph.avoided not in (arrow.provider, arrow.consumer)
    ]
    counts = [
        _counted(graph.processes, "count_process_one", "count_process_many", language),
        _counted(len(stages), "count_stage_one", "count_stage_many", language),
        _counted(len(links), "count_link_one", "count_link_many", language),
    ]
    if graph.linked:
        counts.append(_counted(graph.linked, "count_linked_one", "count_linked_many", language))
    return HydratedGraph(
        kind=block.kind,
        id=block.id,
        title=block.title,
        state="ok",
        method_id=block.method_id,
        graph=graph,
        layout=stage_layout(graph),
        counts=" · ".join(counts),
        note=note,
        supplies=_supplied(graph),
    )


def _comparison_rank(row: TableRow, source: HydratedSource) -> tuple[bool, float]:
    """The order a ranked comparison gives this row: its first method's value, largest first,
    and a source not read or holding no value last."""
    cell = row.cells[0] if row.cells else None
    if source.state != "ok" or cell is None or isinstance(cell, str):
        return True, 0.0
    return False, -float(cell)


def comparison_table(
    block: ComparisonBlock,
    sources: Mapping[str, HydratedSource],
    scores: Mapping[str, Mapping[str, Score]],
    methods: Mapping[str, Method],
    language: Language,
) -> HydratedTable:
    """One row per source and one column per method, each cell the source's score of that method
    times its quantity, and none where the source was not read or holds no such score. The
    rows are named by the label each source is told apart by in the report and the columns by the
    labels of the methods they are scored under."""
    columns = _method_columns(block.method_ids, methods)
    rows: list[TableRow] = []
    missing: list[str] = []
    parts: list[str] = []
    causes: list[BlockCause] = []
    for alias in block.aliases:
        source = sources[alias]
        held = scores.get(alias)
        cells: list[Cell] = []
        for method_id in block.method_ids:
            score = None if held is None or source.state != "ok" else held.get(method_id)
            cells.append(None if score is None else score.value * source.quantity)
            if score is None and source.state == "ok":
                pair = f"{alias}:{method_id}"
                missing.append(pair)
                parts.append(f"no score for {pair}")
                if "score_missing" not in causes:
                    causes.append("score_missing")
        if source.state != "ok":
            parts.append(f"{alias} is {source.state}")
            if "source_unread" not in causes:
                causes.append("source_unread")
        rows.append(TableRow(key=alias, label=source.label, cells=cells, printed=[]))
    by_alias = {row.key: row for row in rows}
    ordered: list[TableRow] = []
    for _title, _note, part in block.parts():
        part_rows = [by_alias[alias] for alias in part]
        if block.order == "ranked":
            part_rows.sort(key=lambda row: _comparison_rank(row, sources[row.key]))
        ordered.extend(part_rows)
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=_state_of(rows),
            causes=causes,
            reason="; ".join(parts) or None,
            columns=columns,
            rows=printed_rows(ordered, columns, block.digits, language),
            missing=missing,
            notes=[
                *source_separate_notes(block.aliases, sources, language),
                *source_unit_notes(block.aliases, sources, language),
            ],
        )
    )


def _method_columns(method_ids: Sequence[str], methods: Mapping[str, Method]) -> list[TableColumn]:
    """One column per method the block names: the method's short and full labels where the
    databases hold it, and its id where they hold none."""
    held = [methods[method_id] for method_id in method_ids if method_id in methods]
    labels = dict(zip([method.id for method in held], column_labels(held), strict=True))
    columns: list[TableColumn] = []
    for method_id in method_ids:
        method = methods.get(method_id)
        if method is None:
            columns.append(TableColumn(key=method_id, label=method_id, short_label=method_id))
        else:
            columns.append(
                TableColumn(
                    key=method_id,
                    label=full_label(method),
                    short_label=labels[method_id],
                    unit=method.unit,
                )
            )
    return columns


def _stage_totals(
    included: Sequence[str],
    sources: Mapping[str, HydratedSource],
    splits: Mapping[str, StageSplit],
) -> dict[str | None, float]:
    """Each stage's score over the sources, each source times its quantity, in the order the
    sources meet the stages."""
    totals: dict[str | None, float] = {}
    for alias in included:
        for part in splits[alias].counted:
            totals[part.stage] = totals.get(part.stage, 0.0) + part.score * sources[alias].quantity
    stages: list[str | None] = [stage for stage in totals if stage is not None]
    if None in totals:
        stages.append(None)
    return {stage: totals[stage] for stage in stages}


def _upstream_rows(
    included: Sequence[str],
    sources: Mapping[str, HydratedSource],
    splits: Mapping[str, StageSplit],
    total: float,
    language: Language,
) -> list[TableRow]:
    """The three parts a stage decomposition splits the total into: what the sources' own
    processes emit, what they draw from the systems they link, and what they draw from the
    background, each times the source's quantity."""
    sums = {part: 0.0 for part in get_args(UpstreamPart)}
    for alias in included:
        scale = sources[alias].quantity
        for part in splits[alias].counted:
            for process in part.processes:
                if isinstance(process.ref, LinkedProcessRef):
                    sums["linked"] += process.score * scale
                    continue
                sums["direct"] += process.direct * scale
                for one in process.inputs:
                    if isinstance(one.ref, LinkedProcessRef):
                        kind = "linked"
                    elif isinstance(one.ref, ForegroundRef):
                        kind = "direct"
                    else:
                        kind = "background"
                    sums[kind] += one.score * scale
    return [
        computed_row(part, said(UPSTREAM_KEYS[part], language), sums[part], total)
        for part in get_args(UpstreamPart)
    ]


def _grouped_rows(
    by: RollupGrouping,
    included: Sequence[str],
    sources: Mapping[str, HydratedSource],
    splits: Mapping[str, StageSplit],
    total: float,
    language: Language,
    order: StageOrder,
) -> list[TableRow]:
    """The rows a roll-up states, grouped by what its block names: by role, the sources that name
    no role sum in a row of their own, as the processes that state no stage do by stage, so the rows
    add up to the total."""
    match by:
        case "source":
            return [
                computed_row(
                    alias,
                    sources[alias].label,
                    splits[alias].total * sources[alias].quantity,
                    total,
                )
                for alias in included
            ]
        case "role":
            roles: dict[str | None, float] = {}
            for alias in included:
                role = sources[alias].role
                held = splits[alias].total * sources[alias].quantity
                roles[role] = roles.get(role, 0.0) + held
            return [
                computed_row(
                    NO_ROLE_KEY if role is None else role,
                    said("no_role", language) if role is None else role,
                    score,
                    total,
                )
                for role, score in roles.items()
            ]
        case "stage":
            totals = _stage_totals(included, sources, splits)
            named = [(stage, score) for stage, score in totals.items() if stage is not None]
            unnamed = [(stage, score) for stage, score in totals.items() if stage is None]
            if order == "ranked":
                named.sort(key=lambda item: item[1], reverse=True)
            return [
                computed_row(stage_key(stage), stage_label(stage, language), score, total)
                for stage, score in [*named, *unnamed]
            ]
        case "direct_vs_upstream":
            return _upstream_rows(included, sources, splits, total, language)
        case _:
            assert_never(by)


def rollup_table(
    block: RollupBlock,
    sources: Mapping[str, HydratedSource],
    splits: Mapping[str, StageSplit],
    method: Method | None,
    language: Language,
) -> HydratedTable:
    """The sources summed under the block's method, grouped by what its block names, each score
    times the source's quantity under it. Each source answers one stage split, which states the
    stages, the own processes and the inputs a grouping sums."""
    included = [alias for alias in block.aliases if alias in splits]
    total = sum(splits[alias].total * sources[alias].quantity for alias in included)
    parts = [f"{alias} is {sources[alias].state}" for alias in block.aliases if alias not in splits]
    if method is None:
        parts.append(f"the database holds no method {block.method_id}")
    reason = "; ".join(parts)
    unread = [alias for alias in block.aliases if sources[alias].state != "ok"]
    if method is None:
        missing_method: list[BlockCause] = ["method_missing"]
        if len(unread) == len(block.aliases):
            missing_method.append("source_unread")
        return unavailable_table(block, "unavailable", missing_method, reason)
    if len(unread) == len(block.aliases):
        return unavailable_table(block, "unavailable", ["source_unread"], reason)
    rows = keyed(_grouped_rows(block.by, included, sources, splits, total, language, block.order))
    kind = share_kind(block)
    columns = score_column(method, method.unit, kind, language)
    causes: list[BlockCause] = ["source_unread"] if unread else []
    if not rows:
        causes.append("no_rows")
        parts.append(said("reason_no_row", language, block=block.id))
    elif any(row.cells[1] is None for row in rows):
        causes.append("share_undefined")
        parts.append(said("reason_zero_total", language, block=block.id))
    reason = "; ".join(parts)
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state="partial" if unread and rows else _state_of(rows),
            causes=causes,
            reason=reason or None,
            method_id=block.method_id,
            total=total,
            columns=columns,
            rows=printed_rows(rows, columns, block.digits, language),
            notes=[
                said(LINE_KEYS[kind], language),
                *source_separate_notes(block.aliases, sources, language),
                *source_unit_notes(block.aliases, sources, language),
            ],
            separate=separate_by_none([sources[alias] for alias in included]),
        )
    )


def process_key(ref: BackgroundRef | ForegroundRef | LinkedProcessRef) -> str:
    """The key a process's row is cited by: the code of a foreground process, the id of a
    background one, and the system with the code of one inside a linked system, each as a slug so
    a narrative's `part` and `share` refs name any of them."""
    if isinstance(ref, ForegroundRef):
        return row_key(ref.code)
    if isinstance(ref, LinkedProcessRef):
        return row_key(f"{ref.product_system_id}_{ref.code}")
    return row_key(ref.id)


def rest_row(
    cut: Cut | None,
    scale: float,
    total: float,
    language: Language,
) -> list[TableRow]:
    """The row holding what the cut-off left out of a flat list, and none where it left
    nothing."""
    if cut is None or cut.below + cut.unlisted == 0:
        return []
    score = (
        cut.below_burdens + cut.below_credits + cut.unlisted_burdens + cut.unlisted_credits
    ) * scale
    return [computed_row("rest", said("rest", language), score, total)]


def _rest_split(
    total: float | None,
    burdens: float,
    credits: float,
    unit: str,
    withheld: bool,
    language: Language,
) -> str:
    """How a group of left-out parts splits into burdens and credits, as the page words it."""
    if withheld:
        return said(
            "rest_split_amounts",
            language,
            net=rendered(burdens + credits, unit, DIGITS, language),
            burdens=rendered(burdens, unit, DIGITS, language),
            credits=rendered(credits, unit, DIGITS, language),
        )
    if total is None or total == 0:
        return said("rest_no_total", language)
    net = rendered(100 * (burdens + credits) / total, "%", DIGITS, language)
    if burdens > 0 and credits < 0:
        return said(
            "rest_split",
            language,
            net=net,
            burdens=rendered(100 * burdens / total, "%", DIGITS, language),
            credits=rendered(100 * credits / total, "%", DIGITS, language),
        )
    return said("rest_together", language, net=net)


def rest_notes(
    cut: Cut | None,
    scale: float,
    total: float | None,
    length: int,
    unit: str,
    withheld: bool,
    language: Language,
    noun: str,
    nouns: str,
) -> list[str]:
    """The notes a cut list states where it leaves out burdens and credits both."""
    if cut is None:
        return []
    if not (
        cut.below_burdens + cut.unlisted_burdens > 0
        and cut.below_credits + cut.unlisted_credits < 0
    ):
        return []
    cutoff = f"{printed_amount(100 * cut.cutoff, language)}\u202f%"
    notes: list[str] = []
    if cut.below > 0:
        below_key: WordKey = "rest_below_one" if cut.below == 1 else "rest_below_many"
        notes.append(
            said(
                below_key,
                language,
                count=str(cut.below),
                noun=noun,
                nouns=nouns,
                cutoff=cutoff,
                split=_rest_split(
                    total,
                    cut.below_burdens * scale,
                    cut.below_credits * scale,
                    unit,
                    withheld,
                    language,
                ),
            )
        )
    if cut.unlisted > 0:
        unlisted_key: WordKey = "rest_unlisted_one" if cut.unlisted == 1 else "rest_unlisted_many"
        notes.append(
            said(
                unlisted_key,
                language,
                count=str(cut.unlisted),
                noun=noun,
                nouns=nouns,
                cutoff=cutoff,
                length=str(length),
                split=_rest_split(
                    total,
                    cut.unlisted_burdens * scale,
                    cut.unlisted_credits * scale,
                    unit,
                    withheld,
                    language,
                ),
            )
        )
    return notes


def scored_table(
    block: ContributionBlock,
    rows: list[TableRow],
    columns: list[TableColumn],
    total: float | None,
    cut: Cut | None,
    first_note: str,
    noun: str,
    nouns: str,
    scale: float,
    unit: str,
    language: Language,
    split: StageSplit | None,
    separate_lines: list[str],
) -> HydratedTable:
    """A table of scored rows under these columns and total: its shares withheld over no total, a
    total of zero or below or beside a credit past the rounding margin, its causes, its state, the
    first note, the notes the cut states and the lines passed for the stages reported separately."""
    counted = [row for row in rows if not row.separate]
    scores = [score for row in counted if (score := _number(row.cells[0])) is not None]
    withheld = shares_withheld(scores, total)
    unprinted = ["share"] if withheld else []
    causes: list[BlockCause] = []
    reason: str | None = None
    if not rows:
        causes.append("no_rows")
        reason = said("reason_no_row", language, block=block.id)
    elif not unprinted and any(row.cells[1] is None for row in counted):
        causes.append("share_undefined")
        reason = said("reason_zero_total", language, block=block.id)
    notes = [first_note]
    if withheld:
        notes.append(said("share_zero" if total == 0 else "share_unprinted", language))
    notes.extend(
        rest_notes(
            cut,
            scale,
            total,
            block.top_n,
            unit,
            withheld,
            language,
            noun,
            nouns,
        )
    )
    notes.extend(separate_lines)
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=state_of_printed(counted, columns, unprinted),
            causes=causes,
            reason=reason,
            method_id=block.method_id,
            total=total,
            columns=columns,
            rows=printed_rows(rows, columns, block.digits, language),
            unprinted=unprinted,
            notes=notes,
            separate=(
                [part.stage for part in split.separate if part.stage is not None]
                if split is not None
                else []
            ),
        )
    )


def _stage_rows(
    split: StageSplit,
    scale: float,
    total: float | None,
    language: Language,
    order: StageOrder,
    keys: Mapping[str | None, str],
) -> list[TableRow]:
    """The rows a contribution by stage states: the counted parts, the parts beside the
    total, and the rest of a cut list."""
    entries = stage_entries(
        [(part.stage, part) for part in split.counted],
        language,
        keys,
        by=(lambda part: part.score) if order == "ranked" else None,
    )
    rows: list[TableRow] = []
    for key, label, part in entries:
        share = part.fraction
        if split.separate:
            share = None if total is None else fraction_of(part.score * scale, total)
        rows.append(_fraction_row(key, label, part.score * scale, share))
    rows.extend(
        TableRow(
            key=keys[part.stage],
            label=separate_label(part.stage, language),
            cells=[part.score * scale, None],
            printed=[],
            separate=True,
        )
        for part in split.separate
    )
    return rows


def _separate_rows(
    split: StageSplit,
    by: str,
    scale: float,
    language: Language,
    keys: Mapping[str | None, str],
) -> list[TableRow]:
    """The rows the parts reported separately state beside a decomposition: one row each, and by
    process each avoided product under the avoided part's label."""
    last = split.separate[-1] if split.avoided and split.separate else None
    rows: list[TableRow] = []
    for part in split.separate:
        if by == "process" and part is last:
            for entry in split.avoided:
                label = f"{entry.name}, {said('taken_by', language, process=entry.taken_by_name)}"
                rows.append(
                    TableRow(
                        key=row_key(entry.name),
                        label=label,
                        cells=[entry.score * scale, None, *([None] if by == "path" else [])],
                        printed=[],
                        separate=True,
                    )
                )
            continue
        cells: list[float | str | None] = [part.score * scale, None]
        if by == "path":
            cells.append(None)
        rows.append(
            TableRow(
                key=keys[part.stage],
                label=separate_label(part.stage, language),
                cells=cells,
                printed=[],
                separate=True,
            )
        )
    return rows


def _contribution_rows(
    result: ContributionResult,
    scale: float,
    total: float | None,
    language: Language,
    order: StageOrder,
    split: StageSplit | None = None,
    keys: Mapping[str | None, str] | None = None,
) -> list[TableRow]:
    """The rows a contribution states on the axis its result decomposes by."""
    match result.by:
        case "process":
            rows = [
                _fraction_row(
                    process_key(item.ref),
                    located(item.name, item.location),
                    item.score * scale,
                    item.fraction,
                )
                for item in rows_of(result.processes, result.by)
            ]
        case "flow":
            rows = [
                _fraction_row(
                    row_key(item.flow.id),
                    f"{item.name} ({item.compartment})",
                    item.score * scale,
                    item.fraction,
                )
                for item in rows_of(result.flows, result.by)
            ]
        case "stage":
            raise Invalid("a contribution by stage holds no decomposition")
        case "path":
            return [
                TableRow(
                    key=f"n{index}",
                    label=located(node.name, node.location),
                    cells=[
                        node.score * scale,
                        None if node.fraction is None else 100 * node.fraction,
                        float(node.level),
                    ],
                    printed=[],
                )
                for index, node in enumerate(rows_of(result.root, result.by).walk(), start=1)
            ]
        case _:
            assert_never(result.by)
    if total is None:
        return rows
    return [*rows, *rest_row(result.cut, scale, total, language)]


def shares_withheld(scores: Sequence[float], total: float | None) -> bool:
    """Whether a table withholds its shares: over a total of zero or below, or with a score
    holding a credit past the rounding margin."""
    if total is None or total <= 0:
        return True
    margin = NEGLIGIBLE_SHARE * total
    return any(score < -margin for score in scores)


def separate_amounts(
    split: StageSplit,
    scale: float,
    unit: str,
    digits: int,
    language: Language,
) -> list[str]:
    """Each stage reported separately as its name and its scaled amount in parentheses, in the unit
    a
    report prints."""
    amounts: list[str] = []
    for part in split.separate:
        value = part.score * scale
        amount = rendered(value, unit, digits, language)
        amounts.append(f"{part.stage} ({amount})")
    return amounts


TAKEN_SHOWN = 4


def taken_parts(
    taken: Sequence[TakenAway],
    scale: float,
    unit: str,
    digits: int,
    language: Language,
) -> str:
    """Each amount below zero as its label and scaled amount in parentheses, largest first and
    past four the rest as a count."""
    amounts = [
        f"{one.label} ({rendered(one.score * scale, unit, digits, language)})"
        for one in taken[:TAKEN_SHOWN]
    ]
    if len(taken) > TAKEN_SHOWN:
        amounts.append(said("taken_more", language, n=str(len(taken) - TAKEN_SHOWN)))
    return ", ".join(amounts)


def taken_note(
    taken: Sequence[TakenAway],
    scale: float,
    unit: str,
    digits: int,
    language: Language,
) -> str:
    """The sentences stating each counted substitution credit and each other amount below zero a
    total counts, one sentence a kind, each only where it has something."""
    credits = [one for one in taken if one.credit]
    others = [one for one in taken if not one.credit]
    notes: list[str] = []
    if credits:
        notes.append(
            said(
                "taken_note_credit",
                language,
                parts=taken_parts(credits, scale, unit, digits, language),
            )
        )
    if others:
        notes.append(
            said(
                "taken_note",
                language,
                parts=taken_parts(others, scale, unit, digits, language),
            )
        )
    return " ".join(notes)


def separate_notes(
    split: StageSplit,
    scale: float,
    unit: str,
    digits: int,
    language: Language,
) -> list[str]:
    """The notes naming each stage reported separately with its scaled amount."""
    notes: list[str] = []
    if split.separate:
        amounts = separate_amounts(split, scale, unit, digits, language)
        notes.append(said("separate_note", language, stages=", ".join(amounts)))
    return notes


def source_separate_notes(
    aliases: Sequence[str],
    sources: Mapping[str, HydratedSource],
    language: Language,
) -> list[str]:
    """The notes stating each source's stages reported separately without amounts, and that a source
    counts
    every stage, none where every source counts every stage."""
    if not any(separate_names(sources[alias]) for alias in aliases):
        return []
    notes: list[str] = []
    for alias in aliases:
        source = sources[alias]
        names = separate_names(source)
        if names:
            stages = ", ".join(stage_label(stage, language) for stage in names)
            notes.append(said("separate_note_source", language, source=source.label, stages=stages))
        else:
            notes.append(
                said(
                    "counts_every_stage_avoided" if source.counts_avoided else "counts_every_stage",
                    language,
                    source=source.label,
                )
            )
    return notes


def source_unit_notes(
    aliases: Sequence[str],
    sources: Mapping[str, HydratedSource],
    language: Language,
) -> list[str]:
    """The notes stating each unit the sources are per, one line a unit, none where every source
    states the same unit."""
    held: dict[str, list[str]] = {}
    for alias in aliases:
        source = sources[alias]
        unit = source.unit
        if unit is None:
            continue
        held.setdefault(symbol(unit), []).append(source.label)
    if len(held) < 2:
        return []
    return [
        said("stated_per_unit", language, unit=unit, sources=", ".join(labels))
        for unit, labels in held.items()
    ]


def comparison_change_note(
    block: ComparisonBlock,
    sources: Mapping[str, HydratedSource],
    language: Language,
) -> list[str]:
    """The note naming each source whose change against the base is withheld because it counts
    otherwise or is stated per another unit, none where the comparison names no base or every
    source compares with it."""
    if block.base is None:
        return []
    base = sources[block.base]
    if base.state != "ok":
        return []
    withheld = [
        sources[alias].label
        for alias in block.aliases
        if alias != block.base
        and sources[alias].state == "ok"
        and not comparable(sources[alias], base)
    ]
    if not withheld:
        return []
    return [said("comparison_no_change", language, base=base.label, sources=", ".join(withheld))]


def contribution_table(
    block: ContributionBlock,
    source: HydratedSource,
    result: ContributionResult | StageSplit,
    method: Method,
    language: Language,
    *,
    stage_split: StageSplit | None = None,
) -> HydratedTable:
    """One source's impact decomposed over the axis its block names, every score times the
    source's quantity under the method's labels, and a path stating each node's level beside its
    score and share."""
    scale = source.quantity
    split: StageSplit | None
    if block.by == "stage":
        if not isinstance(result, StageSplit):
            raise Invalid(f"a contribution of {source.alias} by stage holds no stage split")
        split = result
        keys = stage_keys([*split.counted, *split.separate])
        total = split.total * scale
        rows = keyed(_stage_rows(split, scale, total, language, block.order, keys))
        cut = None
    else:
        if not isinstance(result, ContributionResult):
            raise Invalid(f"a contribution of {source.alias} by {block.by} holds no decomposition")
        if separate_names(source) and stage_split is None:
            raise Invalid(
                f"a contribution of {source.alias} by {block.by} over stages reported separately "
                "reads the split of the whole model"
            )
        split = stage_split
        total = result.total.value * scale
        split_keys = stage_keys([*split.counted, *split.separate]) if split is not None else {}
        base_rows = _contribution_rows(result, scale, total, language, block.order, split, None)
        extra = (
            _separate_rows(split, block.by, scale, language, split_keys)
            if split is not None
            else []
        )
        rows = keyed([*base_rows, *extra])
        cut = result.cut
    kind = share_kind(block)
    columns = score_column(method, method.unit, kind, language)
    if block.by == "path":
        columns.append(
            TableColumn(
                key="level",
                label=said("level", language),
                short_label=said("level", language),
            )
        )
    if block.by == "flow":
        noun, nouns = said("rest_flow", language), said("rest_flows", language)
    else:
        noun, nouns = said("rest_process", language), said("rest_processes", language)
    first_key: WordKey = (
        "line_own_separate"
        if kind == "own" and split is not None and split.separate
        else LINE_KEYS[kind]
    )
    avoided_part = (
        split.separate[-1] if split is not None and split.avoided and split.separate else None
    )
    separate_lines = (
        separate_notes(
            split.model_copy(update={"separate": [avoided_part]}),
            scale,
            method.unit,
            block.digits,
            language,
        )
        if block.by == "process" and split is not None and avoided_part is not None
        else []
    )
    return scored_table(
        block=block,
        rows=rows,
        columns=columns,
        total=total,
        cut=cut,
        first_note=said(first_key, language),
        noun=noun,
        nouns=nouns,
        scale=scale,
        unit=method.unit,
        language=language,
        split=split,
        separate_lines=separate_lines,
    )


def _category_units(run: Run, categories: Sequence[MonteCarloCategory]) -> str | None:
    """The unit every category of a run is stated in, and none where they state more than one."""
    units = {method_by_id(run.methods, category.method_id).unit for category in categories}
    return units.pop() if len(units) == 1 else None


def sensitivity_table(
    block: SensitivityBlock,
    source: HydratedSource,
    run: Run,
    language: Language,
) -> HydratedTable:
    """One Monte Carlo run's categories: each one's median and its 2.5th and 97.5th percentiles
    times the source's quantity, and the draws behind them."""
    result = run.result
    if result is None:
        raise Invalid(f"run {run.id} answers no result")
    scale = source.quantity
    unit = _category_units(run, result.categories)
    rows = [
        TableRow(
            key=row_key(category.method_id),
            label=short_label(method_by_id(run.methods, category.method_id)),
            unit=method_by_id(run.methods, category.method_id).unit,
            method_id=category.method_id,
            family=family_of(method_by_id(run.methods, category.method_id)),
            cells=[
                category.summary.median * scale,
                category.summary.percentiles[0] * scale,
                category.summary.percentiles[1] * scale,
                float(category.summary.n),
            ],
            printed=[],
        )
        for category in result.categories
    ]
    columns = [
        TableColumn(
            key=key,
            label=said(word, language),
            short_label=said(word, language),
            unit=unit,
        )
        for key, word in (
            ("median", "monte_carlo_median"),
            ("p2_5", "monte_carlo_p2_5"),
            ("p97_5", "monte_carlo_p97_5"),
        )
    ]
    columns.append(
        TableColumn(
            key="n",
            label=said("monte_carlo_draws", language),
            short_label=said("monte_carlo_draws", language),
        )
    )
    names = separate_names(source)
    notes = (
        [
            said(
                "separate_note",
                language,
                stages=", ".join(stage_label(stage, language) for stage in names),
            )
        ]
        if names
        else []
    )
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=_state_of(rows),
            causes=[] if rows else ["no_rows"],
            reason=None if rows else said("reason_run_no_category", language, run=str(run.id)),
            columns=columns,
            rows=printed_rows(rows, columns, block.digits, language),
            notes=notes,
            separate=names,
        )
    )


@dataclass(frozen=True)
class Unstated:
    """Why a source states no text and no number under a metadata key."""

    cause: BlockCause
    reason: str


def stated_metadata(source: HydratedSource, key: str) -> str | int | float | Unstated:
    """The text or number a source's metadata states under this key, and why it states none:
    the source holds no such key, or holds a list, an object, true, false or null."""
    if key not in source.metadata:
        return Unstated(cause="metadata_missing", reason=f"{source.alias} holds no metadata {key}")
    value: JsonValue = source.metadata[key]
    if isinstance(value, str):
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return Unstated(
            cause="figure_unstated",
            reason=f"{source.alias} metadata {key} holds no text and no number",
        )
    return value


def _metadata_cell(metadata: Mapping[str, JsonValue], key: str) -> Cell:
    """A metadata value as a cell: its text, its number, the JSON of another value, and none where
    the source states nothing under that key."""
    if key not in metadata:
        return None
    value = metadata[key]
    if isinstance(value, str):
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return json.dumps(value)
    return value


def _metadata_text(metadata: Mapping[str, JsonValue], key: str, language: Language) -> str:
    """A metadata value as printed text: its text, its number through printed_literal in the
    language, the JSON of another value, and empty where the source states nothing under that
    key."""
    cell = _metadata_cell(metadata, key)
    if cell is None:
        return ""
    if isinstance(cell, str):
        return cell
    return printed_literal(cell, language)


def _shared(sources: Sequence[HydratedSource]) -> SharedSources:
    """What every source shares: the system name, database name, quantity, unit and content hash,
    each None where the sources do not all share it, and whether all are read and current."""
    if not sources:
        return SharedSources(
            system=None,
            database=None,
            quantity=None,
            unit=None,
            content_hash=None,
            read=False,
            current=False,
        )
    first = sources[0]
    system = (
        first.name
        if first.name is not None and all(source.name == first.name for source in sources)
        else None
    )
    database = first.database.name if first.database is not None else None
    if database is not None and any(
        source.database is None or source.database.name != database for source in sources
    ):
        database = None
    quantity = (
        first.quantity if all(source.quantity == first.quantity for source in sources) else None
    )
    unit = first.unit if all(source.unit == first.unit for source in sources) else None
    content_hash = (
        first.content_hash
        if first.content_hash
        and all(source.content_hash == first.content_hash for source in sources)
        else None
    )
    return SharedSources(
        system=system,
        database=database,
        quantity=quantity,
        unit=unit,
        content_hash=content_hash,
        read=all(source.state == "ok" for source in sources),
        current=all(source.current for source in sources),
    )


def _source_table_lead(
    sources: Sequence[HydratedSource], shared: SharedSources, language: Language
) -> list[LeadRun]:
    """The one sentence stating what every source shares: its system, database, quantity with its
    unit, content hash and that all are read and current, each clause present only where every
    source shares it."""
    if not sources:
        return []
    opening = (
        said("source_table_lead_one", language)
        if len(sources) == 1
        else said("source_table_lead_many", language, n=str(len(sources)))
    )
    runs = [LeadRun(text=opening, style="plain")]
    if shared.system is not None:
        runs.append(LeadRun(text=shared.system, style="strong"))
    if shared.database is not None:
        clause = said("source_table_lead_database", language, database=shared.database)
        runs.append(LeadRun(text=clause.lstrip() if len(runs) == 1 else clause, style="plain"))
    if shared.quantity is not None and shared.unit is not None:
        clause = said(
            "source_table_lead_quantity",
            language,
            quantity=printed_amount(shared.quantity, language),
            unit=shared.unit,
        )
        runs.append(LeadRun(text=clause.lstrip(", ") if len(runs) == 1 else clause, style="plain"))
    if shared.content_hash is not None:
        clause = said("source_table_lead_hash", language)
        runs.append(LeadRun(text=clause.lstrip(", ") if len(runs) == 1 else clause, style="plain"))
        runs.append(LeadRun(text=shared.content_hash, style="code"))
    if shared.read and shared.current:
        key: WordKey = (
            "source_table_lead_read_one" if len(sources) == 1 else "source_table_lead_read"
        )
        runs.append(LeadRun(text=said(key, language), style="plain"))
    else:
        runs.append(LeadRun(text=said("source_table_lead_end", language), style="plain"))
    return runs


def source_table(
    block: SourceTableBlock,
    sources: Sequence[HydratedSource],
    language: Language,
) -> HydratedTable:
    """Each source the report pins, as one row per source after a lead stating what every source
    shares: its number, label, case and role, then each field the sources do not all share, and
    each metadata key whose every value is at most 40 characters; longer metadata is listed under
    the table by source."""
    shared = _shared(sources)
    keys = sorted({key for source in sources for key in source.metadata})
    short_keys = [
        key
        for key in keys
        if all(len(_metadata_text(source.metadata, key, language)) <= 40 for source in sources)
    ]
    long_keys = [key for key in keys if key not in short_keys]
    columns = [
        TableColumn(key="number", label="", short_label=""),
        TableColumn(
            key="label",
            label=said(SOURCE_KEYS["label"], language),
            short_label=said(SOURCE_KEYS["label"], language),
        ),
        TableColumn(
            key="variant",
            label=said(SOURCE_KEYS["variant"], language),
            short_label=said(SOURCE_KEYS["variant"], language),
        ),
        TableColumn(
            key="role",
            label=said(SOURCE_KEYS["role"], language),
            short_label=said(SOURCE_KEYS["role"], language),
        ),
    ]
    vary = {
        "system": bool(sources) and shared.system is None,
        "content_hash": bool(sources) and shared.content_hash is None,
        "quantity": bool(sources) and shared.quantity is None,
        "unit": bool(sources) and shared.unit is None,
        "state": bool(sources) and not shared.read,
        "current": bool(sources) and not shared.current,
    }
    for key in SOURCE_COLUMNS:
        if vary[key]:
            columns.append(
                TableColumn(
                    key=key,
                    label=said(SOURCE_KEYS[key], language),
                    short_label=said(SOURCE_KEYS[key], language),
                )
            )
    columns += [
        TableColumn(
            key=key,
            label=key.replace("_", " "),
            short_label=key.replace("_", " "),
        )
        for key in short_keys
    ]
    rows: list[TableRow] = []
    listed: list[ListedSource] = []
    for number, source in enumerate(sources, start=1):
        cells: list[Cell] = [
            float(number),
            source.label,
            source.variant,
            source.role,
        ]
        if vary["system"]:
            cells.append(source.name if source.name is not None else str(source.product_system_id))
        if vary["content_hash"]:
            cells.append(source.content_hash)
        if vary["quantity"]:
            cells.append(source.quantity)
        if vary["unit"]:
            cells.append(source.unit)
        if vary["state"]:
            cells.append(said(STATE_KEYS[source.state], language))
        if vary["current"]:
            cells.append(said("yes", language) if source.current else said("no", language))
        cells += [_metadata_cell(source.metadata, key) for key in short_keys]
        rows.append(TableRow(key=source.alias, label=source.label, cells=cells, printed=[]))
        fields = [
            ListedField(
                key=key.replace("_", " "),
                value=_metadata_text(source.metadata, key, language),
            )
            for key in long_keys
            if key in source.metadata
        ]
        if fields:
            listed.append(ListedSource(number=number, label=source.label, fields=fields))
    printed = printed_rows(rows, columns, DIGITS, language)
    first_metadata = len(columns) - len(short_keys)
    printed = [
        row.model_copy(
            update={
                "printed": [
                    *row.printed[:first_metadata],
                    *(_metadata_text(source.metadata, key, language) for key in short_keys),
                ]
            }
        )
        for row, source in zip(printed, sources, strict=True)
    ]
    unread = [f"{source.alias} is {source.state}" for source in sources if source.state != "ok"]
    causes: list[BlockCause] = ["source_unread"] if unread else []
    state: BlockState = "ok"
    if unread:
        state = "partial" if len(unread) < len(sources) else "unavailable"
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=state,
            causes=causes,
            reason="; ".join(unread) or None,
            columns=columns,
            rows=printed,
            lead=_source_table_lead(sources, shared, language),
            listed=listed,
        )
    )


def cited_side(source: HydratedSource) -> Side:
    """One source's boundary as a cited figure states it."""
    return Side(
        source=source.alias,
        stages_out=list(source.stages_out),
        counted=list(source.counted),
        counts_avoided=source.counts_avoided,
        separates_avoided=source.separates_avoided,
    )


def _read_sides(aliases: Sequence[str], sources: Mapping[str, HydratedSource]) -> list[Side]:
    """The sides of these sources that were read, each looked up in order."""
    return [cited_side(sources[alias]) for alias in aliases if sources[alias].state == "ok"]


def _figure_sides(
    block: ReportBlock,
    table: HydratedTable,
    row_key: str | None,
    sources: Mapping[str, HydratedSource],
) -> list[Side]:
    """Every side a figure adds from the sources that were read: one source's for a cell of a
    comparison or a row of a roll-up by source, the sources of a role for a row of a roll-up by
    role, the block's sources for every other row and total, and none for a parameter's value."""
    if table.kind == "parameter_table":
        return []
    if table.kind == "comparison_matrix" and row_key is not None:
        return _read_sides([row_key], sources)
    if table.kind == "portfolio_rollup" and isinstance(block, RollupBlock):
        aliases = list(block.aliases)
        if row_key is not None and block.by == "source":
            return _read_sides([row_key], sources)
        if row_key is not None and block.by == "role":
            role = None if row_key == NO_ROLE_KEY else row_key
            return _read_sides([alias for alias in aliases if sources[alias].role == role], sources)
        return _read_sides(aliases, sources)
    return _read_sides(aliases_of(block), sources)


def table_values(
    block: ReportBlock,
    table: HydratedTable,
    methods: Mapping[str, Method],
    sources: Mapping[str, HydratedSource],
) -> dict[str, Held]:
    """The figures a narrative may cite in this block's table: its total where it states one, and
    every cell whose term is set, keyed by that term, each carrying what its source leaves out. A
    table no cell of is cited answers none."""
    units = {column.key: column.unit for column in table.columns}
    values: dict[str, Held] = {}
    if table.total is not None and table.kind in (
        "portfolio_rollup",
        "contribution",
        "difference_attribution",
    ):
        key = f"total:{table.id}"
        unit_key = "change" if table.kind == "difference_attribution" else "score"
        sides = _figure_sides(block, table, None, sources)
        values[key] = _figure(
            key,
            table.total,
            units.get(unit_key),
            table.method_id,
            _family(table.method_id, methods),
            sides=sides,
        )
    for row in table.rows:
        sides = _figure_sides(block, table, row.key, sources)
        for column, cell, term in zip(table.columns, row.cells, row.terms, strict=True):
            number = _number(cell)
            if term is None or number is None:
                continue
            if table.kind == "sensitivity":
                count = column.key == "n"
                unit = "" if count else (column.unit if column.unit is not None else row.unit)
                values[term] = _figure(
                    term,
                    number,
                    unit,
                    row.method_id,
                    row.family,
                    count=count,
                    sides=sides,
                )
                continue
            if table.kind == "stage_matrix":
                values[term] = _figure(
                    term,
                    number,
                    row.unit,
                    row.method_id,
                    row.family,
                    sides=sides,
                )
                continue
            if table.kind == "parameter_table":
                values[term] = _figure(term, number, row.unit, None, None, sides=sides)
                continue
            method_id = column.key if table.kind == "comparison_matrix" else table.method_id
            values[term] = _figure(
                term,
                number,
                column.unit,
                method_id,
                _family(method_id, methods),
                sides=sides,
            )
    if table.kind in ("portfolio_rollup", "contribution", "difference_attribution"):
        for row in table.rows:
            if not row.separate:
                continue
            term = f"share:{table.id}:{row.key}"
            if term not in values:
                values[term] = MissingValue(
                    key=term,
                    cause="figure_unstated",
                    reason=f"{term}: the total does not hold it",
                )
    return values


def _hash_currency(
    sources: Sequence[HydratedSource], language: Language
) -> tuple[GateOutcome, str]:
    """Whether every source pins the hash its system holds now."""
    stale = [source.alias for source in sources if not source.current]
    if not stale:
        return "pass", said("gate_hash_currency_ok", language)
    return (
        "fail",
        said("gate_hash_currency_fail", language, sources=", ".join(stale)),
    )


def _method_consistency(
    tables: Sequence[HydratedTable], language: Language
) -> tuple[GateOutcome, str]:
    """Whether every table holds each score it names."""
    missing = [pair for table in tables for pair in table.missing]
    if not missing:
        return "pass", said("gate_method_consistency_ok", language)
    return (
        "fail",
        said("gate_method_consistency_fail", language, pairs=", ".join(missing)),
    )


def _database_consistency(
    sources: Sequence[HydratedSource], language: Language
) -> tuple[GateOutcome, str]:
    """Whether every source was read on one database build."""
    builds: dict[tuple[str, str | None], str] = {}
    for source in sources:
        database = source.database
        if database is not None:
            builds.setdefault(
                (database.name, database.fingerprint),
                f"{database.name} at {build_label(database.fingerprint)}",
            )
    if len(builds) > 1:
        return (
            "fail",
            said("gate_database_consistency_fail", language, builds=", ".join(builds.values())),
        )
    if not builds:
        return "pass", said("gate_database_consistency_none", language)
    return (
        "pass",
        said(
            "gate_database_consistency_ok",
            language,
            database=next(iter(builds.values())),
        ),
    )


def _source_states(
    sources: Sequence[HydratedSource], language: Language
) -> tuple[GateOutcome, str]:
    """Whether every source was read."""
    unread = [
        said(
            "gate_source_states_fail",
            language,
            alias=source.alias,
            state=source.state,
        )
        for source in sources
        if source.state != "ok"
    ]
    if not unread:
        return "pass", said("gate_source_states_ok", language)
    return "fail", "; ".join(unread)


def _prose_bindings(
    narratives: Sequence[HydratedNarrative], language: Language
) -> tuple[GateOutcome, str]:
    """Whether every narrative resolves each figure it cites and holds each claim it declares."""
    failing: list[str] = []
    for narrative in narratives:
        if narrative.prompt:
            continue
        check = narrative.check
        found = [
            *(
                said(
                    "gate_prose_typed",
                    language,
                    text=one.text,
                    start=str(one.start),
                )
                for one in check.bare_numbers
            ),
            *check.missing,
            *check.claim_errors,
        ]
        if found:
            failing.append(
                said(
                    "gate_prose_bindings_fail",
                    language,
                    narrative_id=narrative.id,
                    found="; ".join(found),
                )
            )
    if not failing:
        return "pass", said("gate_prose_bindings_ok", language)
    return "fail", "; ".join(failing)


def _printed_figure(value: float | str, unit: str) -> str:
    """One side of a moved figure as prose prints it: a text as it stands and a number with its
    unit."""
    if isinstance(value, str):
        return value
    return rendered(value, unit, DIGITS, "en")


def _figure_line(figure: MovedFigure) -> str:
    """One figure a narrative has moved past, its pinned value against the one the report holds
    now, or naming that the report no longer answers it. A figure whose unit the report answers not
    is printed without one, and a text as it stands."""
    unit = figure.unit or ""
    pinned = _printed_figure(figure.pinned, unit)
    if figure.current is None:
        return f"{figure.key} {pinned} → does not resolve"
    return f"{figure.key} {pinned} → {_printed_figure(figure.current, unit)}"


def moved_lines(
    moved: Sequence[MovedFigure], moved_sources: Sequence[MovedSource], language: Language
) -> list[str]:
    """Each pinned figure that has moved, its pinned value against the one the report holds now,
    and each source whose hash or counted stages have moved from the pinned one."""
    lines = [_figure_line(figure) for figure in moved]
    for source in moved_sources:
        if source.pinned_hash != source.current_hash or source.current_hash is None:
            lines.append(
                f"{source.alias} {source.pinned_hash[:12]} → "
                f"{'does not resolve' if source.current_hash is None else source.current_hash[:12]}"
            )
        if source.counts_other_stages:
            lines.append(said("counts_other_stages", language, source=source.alias))
    return lines


def _graded(
    block_id: str,
    staleness: StalenessGrade,
    moved: Sequence[MovedFigure],
    moved_sources: Sequence[MovedSource],
    language: Language,
) -> str:
    """One block as a check's detail names it: its grade, and each line that moved below it."""
    lines = moved_lines(moved, moved_sources, language)
    line = said(
        "gate_narrative_graded",
        language,
        narrative_id=block_id,
        grade=staleness,
    )
    return line if not lines else f"{line}: {'; '.join(lines)}"


def _narrative_staleness(
    narratives: Sequence[HydratedNarrative],
    language: Language,
    titles: Mapping[str, TitleRead],
) -> tuple[GateOutcome, str]:
    """Whether every narrative's and every title's pinned figures still hold: a rewrite or a
    broken figure fails, a review or a source rebased under the narrative warns, and the detail
    names what moved."""
    graded = [
        (
            narrative.check.staleness,
            narrative.check.moved_sources,
            _graded(
                narrative.id,
                narrative.check.staleness,
                narrative.check.moved,
                narrative.check.moved_sources,
                language,
            ),
        )
        for narrative in narratives
    ] + [
        (
            title.staleness,
            title.moved_sources,
            _graded(block_id, title.staleness, title.moved, title.moved_sources, language),
        )
        for block_id, title in titles.items()
    ]
    failing = [line for staleness, _, line in graded if staleness in ("rewrite", "broken")]
    if failing:
        return "fail", "; ".join(failing)
    reviewed = [line for staleness, sources, line in graded if staleness == "review" or sources]
    if reviewed:
        return "warn", "; ".join(reviewed)
    return "pass", said("gate_narrative_staleness_ok", language)


def _required_metadata(
    block: GateBlock,
    sources: Sequence[HydratedSource],
    language: Language,
) -> tuple[GateOutcome, str]:
    """Whether every source of a role the block names carries each key that role requires."""
    missing: list[str] = []
    for source in sources:
        role = source.role
        if role is None or role not in block.required_metadata:
            continue
        missing += [
            f"{source.alias}:{key}"
            for key in block.required_metadata[role]
            if key not in source.metadata or source.metadata[key] is None
        ]
    if not missing:
        return "pass", said("gate_required_metadata_ok", language)
    return "fail", said("gate_required_metadata_fail", language, keys=", ".join(missing))


def _finding(
    block: GateBlock,
    check: GateCheck,
    sources: Sequence[HydratedSource],
    tables: Sequence[HydratedTable],
    narratives: Sequence[HydratedNarrative],
    language: Language,
    titles: Mapping[str, TitleRead],
) -> GateFinding:
    """What one check of a gate found."""
    match check:
        case "hash_currency":
            outcome, detail = _hash_currency(sources, language)
        case "method_consistency":
            outcome, detail = _method_consistency(tables, language)
        case "database_consistency":
            outcome, detail = _database_consistency(sources, language)
        case "source_states":
            outcome, detail = _source_states(sources, language)
        case "prose_bindings":
            outcome, detail = _prose_bindings(narratives, language)
        case "narrative_staleness":
            outcome, detail = _narrative_staleness(narratives, language, titles)
        case "required_metadata":
            outcome, detail = _required_metadata(block, sources, language)
        case _:
            assert_never(check)
    return GateFinding(
        check=check,
        check_label=said(GATE_CHECK_KEYS[check], language),
        outcome=outcome,
        outcome_label=said(GATE_OUTCOME_KEYS[outcome], language),
        detail=detail,
    )


def evaluate_gate(
    block: GateBlock,
    sources: Sequence[HydratedSource],
    tables: Sequence[HydratedTable],
    narratives: Sequence[HydratedNarrative],
    language: Language,
    titles: Mapping[str, TitleRead],
) -> HydratedGate:
    """Every check the block names, each finding naming what it found, and the lines the block
    shows always and, while the gate fails, the ones it shows then."""
    findings = [
        _finding(block, check, sources, tables, narratives, language, titles)
        for check in block.checks
    ]
    passed = not any(finding.outcome == "fail" for finding in findings)
    notices = [notice.text for notice in block.notices if notice.when == "always" or not passed]
    return HydratedGate(
        kind=block.kind,
        id=block.id,
        title=block.title,
        passed=passed,
        findings=findings,
        notices=notices,
    )


def _report_open(
    document: ReportDocument,
    sources: Sequence[HydratedSource],
    blocks: Mapping[str, HydratedBlock],
    boundaries: Sequence[SourceBoundary],
    items: Mapping[str, SectionItem],
) -> list[OpenPoint]:
    """The points checking a report leaves open to a person: an undecided source, a headline
    counting a credit, and an unmarked amount below zero."""
    language = document.language
    points: list[OpenPoint] = []
    boundary_of = {boundary.alias: boundary for boundary in boundaries}
    for source in sources:
        boundary = boundary_of.get(source.alias)
        if source.state == "ok" and not source.decided and (source.counted or source.avoided):
            stages = ", ".join(source.counted)
            avoided = ", ".join(source.avoided)
            if source.counted and source.avoided:
                word: WordKey = "boundary_open_undecided_both"
            elif source.avoided:
                word = "boundary_open_undecided_avoided"
            else:
                word = "boundary_open_undecided"
            points.append(
                OpenPoint(
                    alias=source.alias,
                    block_id=None,
                    text=said(
                        word,
                        language,
                        source=source.label,
                        stages=stages,
                        avoided=avoided,
                    ),
                )
            )
        unmarked = list(dict.fromkeys(boundary.unmarked if boundary else []))
        for exchange in unmarked:
            points.append(
                OpenPoint(
                    alias=source.alias,
                    block_id=None,
                    text=said(
                        "boundary_open_negative",
                        language,
                        source=source.label,
                        exchange=exchange,
                    ),
                )
            )
    by_alias = {source.alias: source for source in sources}
    for block in document.blocks():
        if not isinstance(block, KeyResultBlock):
            continue
        source = by_alias[block.alias]
        hydrated = blocks.get(block.id)
        if not isinstance(hydrated, HydratedHeadline) or not hydrated.taken:
            continue
        boundary = boundary_of[block.alias]
        taken = boundary.taken[block.method_id]
        credits = [one for one in taken if one.credit]
        others = [one for one in taken if not one.credit]
        if credits:
            parts = taken_parts(
                credits,
                1.0,
                hydrated.unit or "",
                block.digits,
                language,
            )
            points.append(
                OpenPoint(
                    alias=source.alias,
                    block_id=block.id,
                    text=said(
                        "boundary_open_taken_credit",
                        language,
                        block=reading_of(items[block.id]),
                        parts=parts,
                        products=", ".join(boundary.counted_avoided),
                        source=source.label,
                    ),
                )
            )
        if others and not separate_names(source):
            parts = taken_parts(
                others,
                1.0,
                hydrated.unit or "",
                block.digits,
                language,
            )
            points.append(
                OpenPoint(
                    alias=source.alias,
                    block_id=block.id,
                    text=said(
                        "boundary_open_taken",
                        language,
                        block=reading_of(items[block.id]),
                        parts=parts,
                        source=source.label,
                    ),
                )
            )
    seen: set[str] = set()
    unique: list[OpenPoint] = []
    for point in points:
        if point.text in seen:
            continue
        seen.add(point.text)
        unique.append(point)
    return unique


def report_check(
    document: ReportDocument,
    seq: int,
    sources: Sequence[HydratedSource],
    blocks: Mapping[str, HydratedBlock],
    titles: Mapping[str, TitleRead],
    boundaries: Sequence[SourceBoundary],
    *,
    items: Mapping[str, SectionItem],
) -> ReportCheck:
    """What checking a report found: its sources and how many of them pin the hash their system
    holds now, each narrative's staleness and open points, each gate, and each block that draws
    no figure or no prose or whose title does not resolve; a report passes when every gate passes
    and every block draws, and a report holding no gate passes when every block draws."""
    narratives: list[NarrativeStatus] = []
    for block in blocks.values():
        if isinstance(block, HydratedNarrative):
            narratives.append(
                NarrativeStatus(
                    block_id=block.id,
                    staleness=block.check.staleness,
                    moved=block.check.moved,
                    moved_sources=block.check.moved_sources,
                    open_points=block.check.open_points,
                )
            )
        title = titles.get(block.id)
        if title is not None and (title.staleness != "none" or title.moved_sources):
            narratives.append(
                NarrativeStatus(
                    block_id=block.id,
                    staleness=title.staleness,
                    moved=title.moved,
                    moved_sources=title.moved_sources,
                    open_points=list(title.missing),
                )
            )
    gates = [block for block in blocks.values() if isinstance(block, HydratedGate)]
    incomplete: list[IncompleteBlock] = []
    for block in blocks.values():
        causes: list[BlockCause] = []
        reason = ""
        state: BlockState = "ok"
        if (
            isinstance(block, HydratedTable | HydratedHeadline | HydratedGraph)
            and block.state != "ok"
        ):
            state = block.state
            causes = list(block.causes)
            reason = block.reason or ""
        elif isinstance(block, HydratedNarrative) and block.runs is None:
            state = "unavailable"
            causes = list(block.check.causes)
            reason = "; ".join(block.check.missing)
        title = titles.get(block.id)
        if title is not None and title.printed is None:
            for cause in title.causes:
                if cause not in causes:
                    causes.append(cause)
            title_reason = "; ".join(title.missing)
            reason = title_reason if not reason else f"{reason}; {title_reason}"
        if causes:
            incomplete.append(
                IncompleteBlock(
                    block_id=block.id,
                    kind=block.kind,
                    state=state,
                    causes=causes,
                    reason=reason,
                )
            )
    return ReportCheck(
        id=document.id,
        seq=seq,
        sources=list(sources),
        sources_current=sum(1 for source in sources if source.current),
        boundaries=list(boundaries),
        narratives=narratives,
        gates=gates,
        incomplete=incomplete,
        open=_report_open(document, sources, blocks, boundaries, items),
        passed=all(gate.passed for gate in gates) and not incomplete,
    )
