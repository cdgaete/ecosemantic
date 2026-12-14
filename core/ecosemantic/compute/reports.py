"""The shapes a report hydrates to: its sources, its tables, its gates and its prose.

Every figure these shapes carry comes from a pinned product system through the engine. A source
answers its state, and a block over a source the engine could not read answers `partial` or
`unavailable` naming it, never a number it does not have. `HydratedSource.reason` is None exactly
when its state is `ok`, and `HydratedReport.blocks` is keyed by block id.

The builders below turn one block and the results the engine answered into one table: every score
cell is the engine's value scaled by the source's quantity, and a share is read from the result
where it holds one, computed only where the table sums several results. `table_values` names the
figures a narrative may cite in such a table, `evaluate_gate` evaluates the checks a gate block
names, `report_check` states what checking a hydrated report found, and `moved_lines` names each
figure and source a narrative's pins have moved past.
"""

from __future__ import annotations

import json
import math
import uuid
from collections.abc import Mapping, Sequence
from typing import Annotated, Literal, assert_never, get_args

from pydantic import BaseModel, Field, JsonValue, model_validator

from ecosemantic.compute.labels import column_labels, full_label, short_hash, short_label
from ecosemantic.compute.results import ContributionResult
from ecosemantic.errors import Invalid, build_label
from ecosemantic.model.entities import Method, method_by_id
from ecosemantic.model.refs import (
    Database,
    ForegroundRef,
    LinkedProcessRef,
    slug,
)
from ecosemantic.ports.reports import (
    BlockKind,
    BlockWidth,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    GateCheck,
    ReportBlock,
    ReportDocument,
    ReportLogEntry,
    RollupBlock,
    RollupGrouping,
    SensitivityBlock,
    SourceTableBlock,
    UpstreamPart,
)
from ecosemantic.ports.types import (
    Hotspot,
    MonteCarloCategory,
    Run,
    Score,
    fraction_of,
)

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
]
BlockState = Literal["ok", "partial", "unavailable", "not_available"]
GateOutcome = Literal["pass", "warn", "fail"]
StalenessGrade = Literal["none", "review", "rewrite", "broken"]
Cell = float | str | None
TextKind = Literal["text"]


class HydratedSource(BaseModel):
    """A source as the store and the engine answered it: the state it was found in, and what was
    read of it where anything was."""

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


class TableColumn(BaseModel):
    """One column of a hydrated table: the key its cells are cited by, the label it is named by,
    the short one where the full one is long, and the unit its cells are stated in."""

    key: str
    label: str
    short_label: str
    unit: str | None = None


class TableRow(BaseModel):
    """One row of a hydrated table: the key its figures are cited by, one cell a column, and each
    cell as its column prints it, with the term a narrative cites each cell by."""

    key: str
    label: str
    cells: list[Cell]
    printed: list[str]
    terms: list[str | None] = Field(default_factory=list)


class HydratedTable(BaseModel):
    """A block that answers figures: its rows, the state it could be read in, and what it lacks.

    `missing` names each source or row the table could not answer."""

    form: Literal["table"] = "table"
    kind: BlockKind
    id: str
    title: str
    state: BlockState
    reason: str | None = None
    method_id: str | None = None
    total: float | None = None
    columns: list[TableColumn] = Field(default_factory=list)
    rows: list[TableRow] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)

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
    outcome: GateOutcome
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


class PlaceholderValue(BaseModel):
    """A figure a narrative cites: its value, the unit it is stated in, and the method it came
    from."""

    key: str
    value: float
    unit: str
    method_id: str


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
    pinned: float
    current: float | None
    unit: str | None
    grade: StalenessGrade


class MovedSource(BaseModel):
    """A source alias whose hash the report holds now differs from the one the narrative pinned,
    or which the report holds not."""

    alias: str
    pinned_hash: str
    current_hash: str | None


class NarrativeCheck(BaseModel):
    """A narrative checked against the figures a hydrated report holds."""

    rendered: str | None
    terms: dict[str, PlaceholderValue]
    missing: list[str]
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


class HydratedNarrative(BaseModel):
    """A narrative block, the result of checking its prose, the runs it is drawn from, its body as
    the text and placeholders it holds, and the line each figure and source it has moved past
    states."""

    form: Literal["prose"] = "prose"
    kind: BlockKind
    id: str
    title: str
    check: NarrativeCheck
    runs: list[ProseRun] | None = None
    parts: list[BodyPart]
    moved: list[str]


HydratedBlock = Annotated[
    HydratedTable | HydratedGate | HydratedNarrative, Field(discriminator="form")
]


FigureLabel = Literal["figure", "table"]
ChartKind = Literal["bars", "interval"]


class SectionItem(BaseModel):
    """One block of a section as it is read: the number it takes, whether it is drawn as a figure
    or as a table, the caption it is read by, the footnote that states where its figures came
    from, and the width it spans."""

    id: str
    number: str | None
    label: FigureLabel | None
    caption: str
    footnote: str | None
    chart: ChartKind | None
    table: bool
    width: BlockWidth


class HydratedSection(BaseModel):
    """One numbered section of a report: the group it shows and each block the group holds, in
    the order it holds them."""

    id: str
    number: str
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


class ReportCheck(BaseModel):
    """What checking a report found: each source's state and how many pin their current hash, each
    narrative's staleness and each gate's findings."""

    id: uuid.UUID
    seq: int
    sources: list[HydratedSource]
    sources_current: int
    narratives: list[NarrativeStatus]
    gates: list[HydratedGate]
    passed: bool


class LookState(BaseModel):
    """The look a report names, whether this server holds it, and the look each name it holds."""

    name: str
    held: bool
    looks: list[str]


def look_state(name: str, looks: Sequence[str]) -> LookState:
    """The look a report names, read against the looks a server holds."""
    return LookState(name=name, held=name in looks, looks=list(looks))


class HydratedReport(BaseModel):
    """A report and everything its blocks answered: each source's state, each block keyed by its
    id, every figure its prose may cite with the placeholder that cites it, every method its blocks
    name, the sections it is read in, the line it introduces itself by, what checking it found, and
    the log of the writes it stood at."""

    document: ReportDocument
    look: LookState
    seq: int
    log: list[ReportLogEntry]
    sources: list[HydratedSource]
    blocks: dict[str, HydratedBlock]
    values: dict[str, PlaceholderValue]
    figures: list[CitedFigure]
    methods: list[ReportMethod]
    sections: list[HydratedSection]
    about: str
    check: ReportCheck


class Comparison(BaseModel):
    """Sources compared, and the table that compares them."""

    sources: list[HydratedSource]
    table: HydratedTable


NO_STAGE_KEY = "no_stage"
NO_STAGE_LABEL = "no stage"
UPSTREAM_LABELS = {"linked": "linked systems"}
DIGITS = 3
SOURCE_COLUMNS = (
    "system",
    "content_hash",
    "current",
    "quantity",
    "unit",
    "role",
    "variant",
    "state",
)
SOURCE_LABELS = {
    "system": "product system",
    "content_hash": "hash",
    "current": "current",
    "quantity": "quantity",
    "unit": "unit",
    "role": "role",
    "variant": "case",
    "state": "state",
}


def significant(value: float, digits: int) -> str:
    """A number printed with so many significant figures: plain between 1e-3 and 1e6, and in
    scientific notation beyond either end."""
    if value == 0:
        return "0"
    magnitude = abs(value)
    if 1e-3 <= magnitude < 1e6:
        exponent = math.floor(math.log10(magnitude))
        decimals = digits - 1 - exponent
        return f"{round(value, decimals):.{max(0, decimals)}f}"
    return f"{value:.{digits - 1}e}"


def rendered(value: float, unit: str, digits: int) -> str:
    """A figure as prose states it: its number and its unit, the shares written without a space."""
    text = significant(value, digits)
    if unit == "%":
        return f"{text}%"
    if unit == "pp":
        return f"{text} pp"
    if unit == "×":
        return f"{text}×"
    return f"{text} {unit}"


def row_key(identifier: str) -> str:
    """The key a row is cited by: the identifier as a slug, and `row` where it holds no letter or
    digit."""
    return slug(identifier, "_") or "row"


def keyed(rows: list[TableRow]) -> list[TableRow]:
    """The rows with the keys two of them share told apart: the first row of a key keeps it and
    each later one takes the suffix `_2`, `_3` and so on, in row order."""
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.key] = counts.get(row.key, 0) + 1
    taken: dict[str, int] = {}
    answer: list[TableRow] = []
    for row in rows:
        if counts[row.key] == 1:
            answer.append(row)
            continue
        taken[row.key] = taken.get(row.key, 0) + 1
        order = taken[row.key]
        answer.append(row if order == 1 else row.model_copy(update={"key": f"{row.key}_{order}"}))
    return answer


def printed_cell(cell: Cell, column: TableColumn) -> str:
    """A cell as its column prints it: nothing for a cell holding no figure, a text as it stands
    but a content hash shortened, a count as a whole number, a share as a percentage, and a number
    to three significant figures."""
    if cell is None:
        return ""
    if isinstance(cell, str):
        return short_hash(cell) if column.key == "content_hash" else cell
    if column.key in ("level", "n"):
        return str(int(cell))
    if column.unit == "%":
        return rendered(cell, "%", DIGITS)
    return significant(cell, DIGITS)


def printed_rows(rows: Sequence[TableRow], columns: Sequence[TableColumn]) -> list[TableRow]:
    """The rows carrying each of their cells as its column prints it."""
    return [
        row.model_copy(
            update={
                "printed": [
                    printed_cell(cell, column)
                    for cell, column in zip(row.cells, columns, strict=True)
                ]
            }
        )
        for row in rows
    ]


def _number(cell: Cell) -> float | None:
    """The number a cell holds, and none for a cell holding a text or nothing."""
    if cell is None or isinstance(cell, str):
        return None
    return float(cell)


def cited(table: HydratedTable) -> HydratedTable:
    """The table with each cell naming the term a narrative cites it by, and none for a cell no
    value names: a comparison's cell by its row and column, a roll-up's and a decomposition's score
    and share by its block and row, and none in a decomposition over paths and in a study or a
    source table."""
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
            named = parts and number is not None and not levels and index < 2
            terms.append(
                f"{'part' if index == 0 else 'share'}:{table.id}:{row.key}" if named else None
            )
        rows.append(row.model_copy(update={"terms": terms}))
    return table.model_copy(update={"rows": rows})


def _state_of(rows: list[TableRow]) -> BlockState:
    """The state a table of figures answers: ok when every cell holds a number, unavailable when
    none does, and partial otherwise."""
    numbers = [_number(cell) for row in rows for cell in row.cells]
    if numbers and all(number is not None for number in numbers):
        return "ok"
    if any(number is not None for number in numbers):
        return "partial"
    return "unavailable"


def _rows[T](carried: T | None, by: str) -> T:
    """The rows a decomposition carries on its axis; Invalid for one that carries none."""
    if carried is None:
        raise Invalid(f"the decomposition by {by} carries none of its rows")
    return carried


def _located(name: str, location: str | None) -> str:
    """A name with its location in brackets, and alone where it states none."""
    return name if location is None else f"{name} [{location}]"


def _fraction_row(key: str, label: str, score: float, fraction: float | None) -> TableRow:
    """A row stating a score and the share the result holds for it, which the table reads rather
    than recomputes."""
    return TableRow(
        key=key,
        label=label,
        cells=[score, None if fraction is None else 100 * fraction],
        printed=[],
    )


def _computed_row(key: str, label: str, score: float, total: float) -> TableRow:
    """A row stating a score and its share of a total the table sums, none over a total of zero
    that nothing is a share of."""
    share = fraction_of(score, total)
    return TableRow(
        key=key, label=label, cells=[score, None if share is None else 100 * share], printed=[]
    )


def _figure(key: str, value: float, unit: str | None, method_id: str | None) -> PlaceholderValue:
    """A figure a narrative cites, its unit and its method blank where the table names neither."""
    return PlaceholderValue(key=key, value=value, unit=unit or "", method_id=method_id or "")


def _score_column(method: Method, unit: str | None) -> list[TableColumn]:
    """The two columns a table of scores carries: the score under the method's labels, stated in
    its unit, and its share."""
    return [
        TableColumn(
            key="score",
            label=full_label(method),
            short_label=short_label(method),
            unit=unit,
        ),
        TableColumn(key="share", label="share", short_label="share", unit="%"),
    ]


def unavailable_table(block: ReportBlock, state: BlockState, reason: str) -> HydratedTable:
    """A block that answers no rows, and why it answers none."""
    return HydratedTable(
        kind=block.kind, id=block.id, title=block.title, state=state, reason=reason
    )


def comparison_table(
    block: ComparisonBlock,
    sources: Mapping[str, HydratedSource],
    scores: Mapping[str, Mapping[str, Score]],
    methods: Mapping[str, Method],
) -> HydratedTable:
    """One row per source and one column per method, each cell the source's score of that method
    scaled by its quantity, and none where the source was not read or holds no such score. The
    rows are named by the label each source is told apart by in the report and the columns by the
    labels of the methods they are scored under."""
    columns = _method_columns(block.method_ids, methods)
    rows: list[TableRow] = []
    missing: list[str] = []
    parts: list[str] = []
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
        if source.state != "ok":
            parts.append(f"{alias} is {source.state}")
        rows.append(TableRow(key=alias, label=source.label, cells=cells, printed=[]))
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=_state_of(rows),
            reason="; ".join(parts) or None,
            columns=columns,
            rows=printed_rows(rows, columns),
            missing=missing,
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


def _stage_key(stage: str | None) -> str:
    """The key a stage's row is cited by, `no_stage` for the processes stating no stage."""
    return NO_STAGE_KEY if stage is None else row_key(stage)


def _stage_label(stage: str | None) -> str:
    """The label a stage's row states."""
    return NO_STAGE_LABEL if stage is None else stage


def _stage_totals(
    included: Sequence[str],
    sources: Mapping[str, HydratedSource],
    decomposed: Mapping[str, ContributionResult],
) -> dict[str | None, float]:
    """Each stage's score over the sources, scaled by each source's quantity, in the order the
    sources meet the stages."""
    totals: dict[str | None, float] = {}
    for alias in included:
        result = decomposed[alias]
        for part in _rows(result.stages, result.by):
            totals[part.stage] = totals.get(part.stage, 0.0) + part.score * sources[alias].quantity
    return totals


def _upstream_rows(
    included: Sequence[str],
    sources: Mapping[str, HydratedSource],
    decomposed: Mapping[str, ContributionResult],
    total: float,
) -> list[TableRow]:
    """The three parts a stage decomposition splits the total into: what the sources' own
    processes emit, what they draw from the systems they link, and what they draw from the
    background, each scaled by the source's quantity."""
    sums = {part: 0.0 for part in get_args(UpstreamPart)}
    for alias in included:
        result = decomposed[alias]
        quantity = sources[alias].quantity
        for part in _rows(result.stages, result.by):
            for process in part.processes:
                sums["direct"] += process.direct * quantity
                for one in process.inputs:
                    kind = "linked" if isinstance(one.ref, LinkedProcessRef) else "background"
                    sums[kind] += one.score * quantity
    return [
        _computed_row(part, UPSTREAM_LABELS.get(part, part), sums[part], total)
        for part in get_args(UpstreamPart)
    ]


def _grouped_rows(
    by: RollupGrouping,
    included: Sequence[str],
    sources: Mapping[str, HydratedSource],
    decomposed: Mapping[str, ContributionResult],
    total: float,
) -> list[TableRow]:
    """The rows a roll-up states, grouped by what its block names."""
    match by:
        case "source":
            return [
                _computed_row(
                    alias,
                    sources[alias].label,
                    decomposed[alias].total.value * sources[alias].quantity,
                    total,
                )
                for alias in included
            ]
        case "role":
            roles: dict[str, float] = {}
            for alias in included:
                role = sources[alias].role
                if role is None:
                    continue
                held = decomposed[alias].total.value * sources[alias].quantity
                roles[role] = roles.get(role, 0.0) + held
            return [_computed_row(role, role, score, total) for role, score in roles.items()]
        case "stage":
            return [
                _computed_row(_stage_key(stage), _stage_label(stage), score, total)
                for stage, score in _stage_totals(included, sources, decomposed).items()
            ]
        case "direct_vs_upstream":
            return _upstream_rows(included, sources, decomposed, total)
        case _:
            assert_never(by)


def rollup_table(
    block: RollupBlock,
    sources: Mapping[str, HydratedSource],
    decomposed: Mapping[str, ContributionResult],
    method: Method | None,
) -> HydratedTable:
    """The sources summed under the block's method, grouped by what its block names, each score
    scaled by the source's quantity under it. Each source answers one stage decomposition at
    cutoff 0, which states the stages, the own processes and the inputs a grouping sums."""
    included = [alias for alias in block.aliases if alias in decomposed]
    total = sum(decomposed[alias].total.value * sources[alias].quantity for alias in included)
    parts = [
        f"{alias} is {sources[alias].state}" for alias in block.aliases if alias not in decomposed
    ]
    if method is None:
        parts.append(f"the database holds no method {block.method_id}")
    if block.by == "role":
        parts += [f"{alias} names no role" for alias in included if sources[alias].role is None]
    reason = "; ".join(parts)
    if method is None or not included:
        return unavailable_table(block, "unavailable", reason)
    rows = keyed(_grouped_rows(block.by, included, sources, decomposed, total))
    columns = _score_column(method, method.unit)
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=_state_of(rows),
            reason=reason or None,
            method_id=block.method_id,
            total=total,
            columns=columns,
            rows=printed_rows(rows, columns),
        )
    )


def _process_key(item: Hotspot) -> str:
    """The key a hotspot's row is cited by: the code of a foreground process, the id of a
    background one, and the system with the code of one inside a linked system, each as a slug so
    a narrative's `part` and `share` refs name any of them."""
    ref = item.ref
    if isinstance(ref, ForegroundRef):
        return row_key(ref.code)
    if isinstance(ref, LinkedProcessRef):
        return row_key(f"{ref.product_system_id}_{ref.code}")
    return row_key(ref.id)


def _rest_row(result: ContributionResult, quantity: float, total: float) -> list[TableRow]:
    """The row holding what the cut-off left out of a flat list, and none where it left
    nothing."""
    cut = result.cut
    if cut is None or cut.below + cut.unlisted == 0:
        return []
    score = (cut.below_score + cut.unlisted_score) * quantity
    return [_computed_row("rest", "rest", score, total)]


def _contribution_rows(result: ContributionResult, quantity: float, total: float) -> list[TableRow]:
    """The rows a contribution states on the axis its result decomposes by."""
    match result.by:
        case "process":
            rows = [
                _fraction_row(
                    _process_key(item),
                    _located(item.name, item.location),
                    item.score * quantity,
                    item.fraction,
                )
                for item in _rows(result.processes, result.by)
            ]
        case "flow":
            rows = [
                _fraction_row(
                    row_key(item.flow.id),
                    f"{item.name} ({item.compartment})",
                    item.score * quantity,
                    item.fraction,
                )
                for item in _rows(result.flows, result.by)
            ]
        case "stage":
            rows = [
                _fraction_row(
                    _stage_key(part.stage),
                    _stage_label(part.stage),
                    part.score * quantity,
                    part.fraction,
                )
                for part in _rows(result.stages, result.by)
            ]
        case "path":
            return [
                TableRow(
                    key=f"n{index}",
                    label=_located(node.name, node.location),
                    cells=[
                        node.score * quantity,
                        None if node.fraction is None else 100 * node.fraction,
                        float(node.level),
                    ],
                    printed=[],
                )
                for index, node in enumerate(_rows(result.root, result.by).walk(), start=1)
            ]
        case _:
            assert_never(result.by)
    return [*rows, *_rest_row(result, quantity, total)]


def contribution_table(
    block: ContributionBlock,
    source: HydratedSource,
    result: ContributionResult,
    method: Method,
) -> HydratedTable:
    """One source's impact decomposed over the axis its block names, every score scaled by the
    source's quantity under the method's labels, and a path stating each node's level beside its
    score and share."""
    quantity = source.quantity
    total = result.total.value * quantity
    rows = keyed(_contribution_rows(result, quantity, total))
    columns = _score_column(method, result.total.unit)
    if result.by == "path":
        columns.append(TableColumn(key="level", label="level", short_label="level"))
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=_state_of(rows),
            method_id=block.method_id,
            total=total,
            columns=columns,
            rows=printed_rows(rows, columns),
        )
    )


def _category_units(run: Run, categories: Sequence[MonteCarloCategory]) -> str | None:
    """The unit every category of a run is stated in, and none where they state more than one."""
    units = {method_by_id(run.methods, category.method_id).unit for category in categories}
    return units.pop() if len(units) == 1 else None


def sensitivity_table(block: SensitivityBlock, source: HydratedSource, run: Run) -> HydratedTable:
    """One Monte Carlo run's categories: each one's median and its 2.5th and 97.5th percentiles
    scaled by the source's quantity, and the draws behind them."""
    result = run.result
    if result is None:
        raise Invalid(f"run {run.id} answers no result")
    quantity = source.quantity
    unit = _category_units(run, result.categories)
    rows = [
        TableRow(
            key=row_key(category.method_id),
            label=short_label(method_by_id(run.methods, category.method_id)),
            cells=[
                category.summary.median * quantity,
                category.summary.percentiles[0] * quantity,
                category.summary.percentiles[1] * quantity,
                float(category.summary.n),
            ],
            printed=[],
        )
        for category in result.categories
    ]
    columns = [
        TableColumn(key=key, label=label, short_label=label, unit=unit)
        for key, label in (
            ("median", "median"),
            ("p2_5", "2.5th percentile"),
            ("p97_5", "97.5th percentile"),
        )
    ]
    columns.append(TableColumn(key="n", label="draws", short_label="draws"))
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=_state_of(rows),
            columns=columns,
            rows=printed_rows(rows, columns),
        )
    )


def _metadata_cell(metadata: Mapping[str, JsonValue], key: str) -> Cell:
    """A metadata value as a cell: its text, the JSON of another value, and none where the source
    states nothing under that key."""
    if key not in metadata:
        return None
    value = metadata[key]
    return value if isinstance(value, str) else json.dumps(value)


def source_table(block: SourceTableBlock, sources: Sequence[HydratedSource]) -> HydratedTable:
    """Each source the report pins, named by its product system's name or by its id where the
    store answered no name, with the hash it pins, whether that hash is its current one, its
    quantity, unit, role, variant and state, and one column per metadata key any of them states."""
    keys = sorted({key for source in sources for key in source.metadata})
    columns = [
        TableColumn(key=key, label=SOURCE_LABELS[key], short_label=SOURCE_LABELS[key])
        for key in SOURCE_COLUMNS
    ]
    columns += [TableColumn(key=key, label=key, short_label=key) for key in keys]
    rows = [
        TableRow(
            key=source.alias,
            label=source.alias,
            cells=[
                source.name if source.name is not None else str(source.product_system_id),
                source.content_hash,
                "yes" if source.current else "no",
                source.quantity,
                source.unit,
                source.role,
                source.variant,
                source.state,
                *[_metadata_cell(source.metadata, key) for key in keys],
            ],
            printed=[],
        )
        for source in sources
    ]
    unread = [f"{source.alias} is {source.state}" for source in sources if source.state != "ok"]
    if not unread:
        state: BlockState = "ok"
    else:
        state = "partial" if len(unread) < len(sources) else "unavailable"
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=state,
            reason="; ".join(unread) or None,
            columns=columns,
            rows=printed_rows(rows, columns),
        )
    )


def table_values(table: HydratedTable) -> dict[str, PlaceholderValue]:
    """The figures a narrative may cite in this table: its total where it states one, and every cell
    whose term is set, keyed by that term. A table no cell of is cited answers none."""
    units = {column.key: column.unit for column in table.columns}
    values: dict[str, PlaceholderValue] = {}
    if table.total is not None and table.kind in ("portfolio_rollup", "contribution"):
        key = f"total:{table.id}"
        values[key] = _figure(key, table.total, units.get("score"), table.method_id)
    for row in table.rows:
        for column, cell, term in zip(table.columns, row.cells, row.terms, strict=True):
            number = _number(cell)
            if term is None or number is None:
                continue
            method_id = column.key if table.kind == "comparison_matrix" else table.method_id
            values[term] = _figure(term, number, column.unit, method_id)
    return values


def _hash_currency(sources: Sequence[HydratedSource]) -> tuple[GateOutcome, str]:
    """Whether every source pins the hash its system holds now."""
    stale = [source.alias for source in sources if not source.current]
    if not stale:
        return "pass", "every source is at its current hash"
    return "fail", f"{', '.join(stale)} pins a hash the system has moved past"


def _method_consistency(tables: Sequence[HydratedTable]) -> tuple[GateOutcome, str]:
    """Whether every table holds each score it names."""
    missing = [pair for table in tables for pair in table.missing]
    if not missing:
        return "pass", "every table holds each score it names"
    return "fail", f"no score for {', '.join(missing)}"


def _database_consistency(sources: Sequence[HydratedSource]) -> tuple[GateOutcome, str]:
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
        return "fail", f"sources were read on {', '.join(builds.values())}"
    if not builds:
        return "pass", "no source names a database"
    return "pass", f"every source was read on {next(iter(builds.values()))}"


def _source_states(sources: Sequence[HydratedSource]) -> tuple[GateOutcome, str]:
    """Whether every source was read."""
    unread = [f"{source.alias} is {source.state}" for source in sources if source.state != "ok"]
    if not unread:
        return "pass", "every source was read"
    return "fail", "; ".join(unread)


def _prose_bindings(narratives: Sequence[HydratedNarrative]) -> tuple[GateOutcome, str]:
    """Whether every narrative resolves each figure it cites and holds each claim it declares."""
    failing: list[str] = []
    for narrative in narratives:
        check = narrative.check
        found = [
            *(f"{one.text} at {one.start} is typed, not cited" for one in check.bare_numbers),
            *check.missing,
            *check.claim_errors,
        ]
        if found:
            failing.append(f"{narrative.id}: {'; '.join(found)}")
    if not failing:
        return "pass", "every narrative cites figures alone and holds its claims"
    return "fail", "; ".join(failing)


def _figure_line(figure: MovedFigure) -> str:
    """One figure a narrative has moved past, its pinned value against the one the report holds
    now, or naming that the report no longer answers it. A figure whose unit the report answers not
    is printed without one."""
    unit = figure.unit or ""
    pinned = rendered(figure.pinned, unit, DIGITS).strip()
    if figure.current is None:
        return f"{figure.key} {pinned} → does not resolve"
    return f"{figure.key} {pinned} → {rendered(figure.current, unit, DIGITS)}"


def moved_lines(check: NarrativeCheck) -> list[str]:
    """Each figure a narrative's pins have moved past, its pinned value against the one the report
    holds now, and each source whose hash the report holds now differs from the pinned one."""
    return [
        *(_figure_line(figure) for figure in check.moved),
        *(
            f"{source.alias} {source.pinned_hash[:12]} → "
            f"{'does not resolve' if source.current_hash is None else source.current_hash[:12]}"
            for source in check.moved_sources
        ),
    ]


def _graded(narrative: HydratedNarrative) -> str:
    """One narrative as a check's detail names it: its grade, and each line that moved below it."""
    moved = moved_lines(narrative.check)
    line = f"{narrative.id} is {narrative.check.staleness}"
    return line if not moved else f"{line}: {'; '.join(moved)}"


def _narrative_staleness(
    narratives: Sequence[HydratedNarrative],
) -> tuple[GateOutcome, str]:
    """Whether every narrative's pinned figures still hold: a rewrite or a broken figure fails, a
    review or a source rebased under the narrative warns, and the detail names what moved."""
    failing = [
        narrative for narrative in narratives if narrative.check.staleness in ("rewrite", "broken")
    ]
    if failing:
        return "fail", "; ".join(_graded(narrative) for narrative in failing)
    reviewed = [
        narrative
        for narrative in narratives
        if narrative.check.staleness == "review" or narrative.check.moved_sources
    ]
    if reviewed:
        return "warn", "; ".join(_graded(narrative) for narrative in reviewed)
    return "pass", "every narrative holds its pinned figures"


def _required_metadata(
    block: GateBlock, sources: Sequence[HydratedSource]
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
        return "pass", "every source carries the metadata its role requires"
    return "fail", f"missing {', '.join(missing)}"


def _finding(
    block: GateBlock,
    check: GateCheck,
    sources: Sequence[HydratedSource],
    tables: Sequence[HydratedTable],
    narratives: Sequence[HydratedNarrative],
) -> GateFinding:
    """What one check of a gate found."""
    match check:
        case "hash_currency":
            outcome, detail = _hash_currency(sources)
        case "method_consistency":
            outcome, detail = _method_consistency(tables)
        case "database_consistency":
            outcome, detail = _database_consistency(sources)
        case "source_states":
            outcome, detail = _source_states(sources)
        case "prose_bindings":
            outcome, detail = _prose_bindings(narratives)
        case "narrative_staleness":
            outcome, detail = _narrative_staleness(narratives)
        case "required_metadata":
            outcome, detail = _required_metadata(block, sources)
        case _:
            assert_never(check)
    return GateFinding(check=check, outcome=outcome, detail=detail)


def evaluate_gate(
    block: GateBlock,
    sources: Sequence[HydratedSource],
    tables: Sequence[HydratedTable],
    narratives: Sequence[HydratedNarrative],
) -> HydratedGate:
    """Every check the block names, each finding naming what it found, and the lines the block
    shows always and, while the gate fails, the ones it shows then."""
    findings = [_finding(block, check, sources, tables, narratives) for check in block.checks]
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


def report_check(
    document: ReportDocument,
    seq: int,
    sources: Sequence[HydratedSource],
    blocks: Mapping[str, HydratedBlock],
) -> ReportCheck:
    """What checking a report found: its sources and how many of them pin the hash their system
    holds now, each narrative's staleness and open points, and each gate; a report holding no
    gate passes."""
    narratives = [
        NarrativeStatus(
            block_id=block.id,
            staleness=block.check.staleness,
            moved=block.check.moved,
            moved_sources=block.check.moved_sources,
            open_points=block.check.open_points,
        )
        for block in blocks.values()
        if isinstance(block, HydratedNarrative)
    ]
    gates = [block for block in blocks.values() if isinstance(block, HydratedGate)]
    return ReportCheck(
        id=document.id,
        seq=seq,
        sources=list(sources),
        sources_current=sum(1 for source in sources if source.current),
        narratives=narratives,
        gates=gates,
        passed=all(gate.passed for gate in gates),
    )
