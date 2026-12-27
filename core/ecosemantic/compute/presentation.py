"""The order a hydrated report is read in: its opening and its numbered sections, the caption each
block is read by, the footnote that states where a block's figures came from, the line the report
introduces itself by, a narrative's prose as the runs of text and cited figures it is drawn from,
and the draft a report that does not pass opens with.

A block that answers no row, and one that is unavailable or not available, takes no number, no
caption label, no chart and no table: it draws its reason instead. A chart is drawn only from a
block that is ok, every cell of it a number, so a partial block draws as its table. A block drawn
as a figure is numbered, and so is one drawn as a table; prose and a gate take no number. A
narrative holding a term the report answers no figure for is drawn as no run at all, so no half
sentence reaches the page. The opening and each block of it take no number.

Every block that draws no figure or no prose carries the reader's line of its causes on the item
it is read by, one sentence per cause in the order the causes hold, and a block that draws
carries none.

A report that does not pass carries the heading and the lines it opens with, one line for each
item that draws nothing and one for each gate whose own check fails; a report that passes carries
no draft.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import assert_never, cast

from ecosemantic.compute.charts import (
    Chart,
    IntervalChart,
    WaterfallChart,
    bars_chart,
    distribution_chart,
    interval_chart,
    points_chart,
    ring_of,
    steps_chart,
    waterfall_chart,
)
from ecosemantic.compute.labels import column_labels, full_label, short_label, stage_label
from ecosemantic.compute.narrative import (
    ALIAS_REF_KINDS,
    Operator,
    Placed,
    Ref,
    Term,
    parse_ref,
    placeholder_of,
    placeholders,
    printed_value,
    term_value,
    unresolved,
)
from ecosemantic.compute.reports import (
    DIGITS,
    BlockCause,
    BodyPart,
    ChartKind,
    Cited,
    CitedFigure,
    Draft,
    DraftGroup,
    DraftLine,
    DraftNext,
    DraftPart,
    FigureLabel,
    FigureRun,
    Held,
    HydratedBlock,
    HydratedGate,
    HydratedGraph,
    HydratedHeadline,
    HydratedNarrative,
    HydratedSection,
    HydratedSource,
    HydratedTable,
    MissingValue,
    PlaceholderPart,
    ProseRun,
    ReportCheck,
    ReportMethod,
    RunDraws,
    SectionItem,
    TextPart,
    TextRun,
    comparison_change_note,
    separate_names,
    table_layout,
)
from ecosemantic.compute.stage_layout import DRAWING_WIDTH, LABEL_SIZE
from ecosemantic.compute.titles import TitleRead
from ecosemantic.compute.words import WordKey, rendered, said
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    ContributionView,
    GateBlock,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportBlock,
    ReportDocument,
    RollupBlock,
    RollupGrouping,
    SensitivityBlock,
    SensitivityMode,
    ShowAs,
    SourceTableBlock,
    StageMatrixBlock,
    aliases_of,
    methods_of,
)

ROLLUP_KEYS: dict[RollupGrouping, WordKey] = {
    "source": "rollup_source",
    "role": "rollup_role",
    "stage": "rollup_stage",
    "direct_vs_upstream": "rollup_parts",
}
CONTRIBUTION_KEYS: dict[ContributionView, WordKey] = {
    "process": "contribution_process",
    "path": "contribution_path",
    "flow": "contribution_flow",
    "stage": "contribution_stage",
    "sankey": "contribution_sankey",
}
STUDY_KEYS: dict[SensitivityMode, WordKey] = {
    "tornado": "study_tornado",
    "curve": "study_curve",
    "breakeven": "study_breakeven",
}
OPERATOR_KEYS: dict[Operator, WordKey] = {
    "sum": "operator_sum",
    "difference": "operator_difference",
    "percent": "operator_percent",
    "change": "operator_change",
    "factor": "operator_factor",
}
GAP_KEYS: dict[BlockCause, WordKey] = {
    "outside_the_engine": "gap_outside_the_engine",
    "source_unread": "gap_source_unread",
    "method_missing": "gap_method_missing",
    "score_missing": "gap_score_missing",
    "share_undefined": "gap_share_undefined",
    "no_rows": "gap_no_rows",
    "prompt_unanswered": "gap_prompt_unanswered",
    "run_missing": "gap_run_missing",
    "run_moved": "gap_run_moved",
    "run_unfinished": "gap_run_unfinished",
    "run_other_demand": "gap_run_other_demand",
    "run_other_boundary": "gap_run_other_boundary",
    "variant_without_run": "gap_variant_without_run",
    "figure_missing": "gap_figure_missing",
    "figure_unstated": "gap_figure_unstated",
    "metadata_missing": "gap_metadata_missing",
    "no_stages": "gap_no_stages",
    "stage_missing": "gap_stage_missing",
    "parameter_missing": "gap_parameter_missing",
    "sources_differ": "gap_sources_differ",
    "does_not_close": "gap_does_not_close",
}
GAP_LINES: dict[BlockCause, str] = {cause: said(key, "en") for cause, key in GAP_KEYS.items()}
DRAFT_INCOMPLETE = said("draft_incomplete", "en")
DRAFT_CHECK_FAILS = said("draft_check_fails", "en")
GATE_FAILS = said("gate_fails", "en")
HELD_BY_SOURCES: frozenset[BlockCause] = frozenset(
    {
        "source_unread",
        "run_missing",
        "run_moved",
        "run_unfinished",
        "run_other_demand",
        "run_other_boundary",
        "variant_without_run",
    }
)
HALF_GUTTER = 17.0


def _indicator(method_id: str, methods: Mapping[str, Method]) -> str:
    """A method's short label, and its id where the databases hold no method under it."""
    method = methods.get(method_id)
    return method_id if method is None else short_label(method)


def caption_of(
    block: ReportBlock,
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    language: Language,
) -> str:
    """The caption a block is read by: its own title where it states one, and otherwise the
    indicator it is scored under, the source it reads and the axis it states."""
    if block.title.strip():
        return block.title
    match block:
        case ComparisonBlock():
            return said("comparison_caption", language)
        case RollupBlock():
            return said(
                "caption_rollup",
                language,
                indicator=_indicator(block.method_id, methods),
                axis=said(ROLLUP_KEYS[block.by], language),
            )
        case ContributionBlock():
            if block.stage is not None:
                held = sources[block.alias]
                return said(
                    "caption_stage_inputs_separate"
                    if block.stage in separate_names(held)
                    else "caption_stage_inputs",
                    language,
                    indicator=_indicator(block.method_id, methods),
                    source=held.label,
                    stage=block.stage,
                )
            return said(
                "caption_contribution",
                language,
                indicator=_indicator(block.method_id, methods),
                source=sources[block.alias].label,
                axis=said(CONTRIBUTION_KEYS[block.by], language),
            )
        case AttributionBlock():
            if block.by == "stage":
                return said(
                    "caption_attribution_stage",
                    language,
                    indicator=_indicator(block.method_id, methods),
                    other=sources[block.other_alias].label,
                    base=sources[block.base_alias].label,
                    axis=said("contribution_stage", language),
                )
            return said(
                "caption_attribution",
                language,
                indicator=_indicator(block.method_id, methods),
                other=sources[block.other_alias].label,
                base=sources[block.base_alias].label,
            )
        case SensitivityBlock():
            label = sources[block.alias].label
            if block.mode == "monte_carlo":
                study = said("monte_carlo_caption", language)
            else:
                study = said(STUDY_KEYS[block.mode], language)
            return said("caption_study", language, study=study, source=label)
        case SourceTableBlock():
            return said("source_table_caption", language)
        case StageMatrixBlock():
            return said("caption_matrix", language, source=sources[block.alias].label)
        case ParameterTableBlock():
            return said("caption_parameter", language, source=sources[block.alias].label)
        case KeyResultBlock():
            return said(
                "caption_headline",
                language,
                indicator=_indicator(block.method_id, methods),
                source=sources[block.alias].label,
            )
        case ModelGraphBlock():
            return said(
                "caption_graph",
                language,
                indicator=_indicator(block.method_id, methods),
                source=sources[block.alias].label,
            )
        case GateBlock():
            return said("gate_caption", language)
        case ProductImageBlock():
            return said("caption_image", language)
        case NarrativeBlock():
            return ""
        case _:
            assert_never(block)


def _show_as(block: ReportBlock) -> ShowAs | None:
    """The form a block asks to be drawn in, and None for a block that asks for none."""
    if isinstance(
        block,
        GateBlock
        | KeyResultBlock
        | ModelGraphBlock
        | NarrativeBlock
        | ParameterTableBlock
        | ProductImageBlock
        | SourceTableBlock
        | StageMatrixBlock,
    ):
        return None
    return block.show_as


def _chart_width(block: ReportBlock) -> float:
    """The width a block's chart draws in: the full drawing or half of it less the gutter."""
    return DRAWING_WIDTH if block.width == "full" else (DRAWING_WIDTH - HALF_GUTTER) / 2


def _chart(block: ReportBlock, hydrated: HydratedBlock) -> ChartKind | None:
    """The chart a block draws: none where it asks for a table, holds no row or is not ok, none for
    a contribution over paths, an interval for a study, and bars for two or more rows."""
    show = _show_as(block)
    if show is None or show == "table":
        return None
    if not isinstance(hydrated, HydratedTable) or not hydrated.rows or hydrated.state != "ok":
        return None
    if isinstance(block, ContributionBlock) and block.by == "path":
        return None
    if isinstance(block, SensitivityBlock):
        return "interval"
    counted = [row for row in hydrated.rows if not row.separate]
    if not counted:
        return None
    return None if len(counted) == 1 else "bars"


def _attribution_charts(
    block: AttributionBlock,
    table: HydratedTable,
    sources: Mapping[str, HydratedSource],
    language: Language,
) -> list[Chart]:
    """The charts an attribution draws: none where it names no axis, holds no row, is not ok or
    no stage changes; its steps form where it asks for a table; else what waterfall_chart
    chooses, with the steps form beside a waterfall where it asks for both."""
    if block.by is None or not table.rows or table.state != "ok":
        return []
    change_index = next(
        (index for index, column in enumerate(table.columns) if column.key == "change"), None
    )
    if change_index is None or not any(
        isinstance(row.cells[change_index], (int, float)) and row.cells[change_index] != 0
        for row in table.rows
        if not row.separate
    ):
        return []
    base_label = sources[block.base_alias].label
    other_label = sources[block.other_alias].label
    digits = _digits(block)
    if _show_as(block) == "table":
        return [steps_chart(table, base_label, other_label, digits, language)]
    chart = waterfall_chart(
        table, base_label, other_label, _chart_width(block), LABEL_SIZE, digits, language
    )
    if _show_as(block) == "both" and isinstance(chart, WaterfallChart):
        return [chart, steps_chart(table, base_label, other_label, digits, language)]
    return [chart]


def _comparison_charts(
    block: ComparisonBlock,
    table: HydratedTable,
    sources: Mapping[str, HydratedSource],
    language: Language,
) -> list[Chart]:
    """The points a comparison with a base draws over two or more rows while the base holds a
    value under every method, also where the table is partial; none where it asks for a table or
    the base lacks a method."""
    if block.base is None or _show_as(block) not in ("chart", "both"):
        return []
    if table.state not in ("ok", "partial") or len(table.rows) < 2:
        return []
    base = next((row for row in table.rows if row.key == block.base), None)
    if base is None or not table.columns:
        return []
    if any(cell is None or isinstance(cell, str) for cell in base.cells):
        return []
    return [points_chart(block, table, sources, language)]


def _sensitivity_charts(
    block: SensitivityBlock,
    table: HydratedTable,
    sources: Mapping[str, HydratedSource],
    draws: RunDraws | None,
    language: Language,
) -> list[Chart]:
    """The distribution of a Monte Carlo run's draws where the block asks for one and its
    categories hold samples, and otherwise the study's interval chart."""
    if _chart(block, table) != "interval":
        return []
    if (
        block.draw == "distribution"
        and draws is not None
        and list(draws.categories)
        and all(category.samples for category in draws.categories)
    ):
        return [distribution_chart(block, table, draws, sources[block.alias].quantity, language)]
    return [interval_chart(table, language)]


def charted(
    block: ReportBlock,
    table: HydratedTable,
    sources: Mapping[str, HydratedSource],
    language: Language,
    draws: RunDraws | None = None,
) -> HydratedTable:
    """The table with the chart it draws where its block asks for one, and none otherwise."""
    drawn: list[Chart]
    if isinstance(block, AttributionBlock):
        drawn = _attribution_charts(block, table, sources, language)
    elif isinstance(block, ComparisonBlock) and block.base is not None:
        drawn = _comparison_charts(block, table, sources, language)
    elif isinstance(block, SensitivityBlock):
        drawn = _sensitivity_charts(block, table, sources, draws, language)
        if block.draw == "distribution" and len(drawn) == 1 and isinstance(drawn[0], IntervalChart):
            return table.model_copy(
                update={
                    "drawn": drawn,
                    "notes": [*table.notes, said("samples_missing", language)],
                }
            )
    else:
        kind = _chart(block, table)
        if kind == "bars":
            ring = (
                ring_of(table, language)
                if isinstance(block, ContributionBlock) and block.by == "stage"
                else None
            )
            drawn = [bars_chart(table, _digits(block), language, ring)]
        elif kind == "interval":
            drawn = [interval_chart(table, language)]
        else:
            drawn = []
    if isinstance(block, ComparisonBlock) and block.base is not None and drawn:
        return table.model_copy(
            update={
                "drawn": drawn,
                "notes": [*table.notes, *comparison_change_note(block, sources, language)],
            }
        )
    return table.model_copy(update={"drawn": drawn})


def _drawn_as_table(block: ReportBlock, hydrated: HydratedBlock, chart: ChartKind | None) -> bool:
    """Whether a block draws a table beside or instead of a chart: it holds a row, it is neither
    unavailable nor not available, and it draws no chart or asks for both."""
    if not isinstance(hydrated, HydratedTable) or not hydrated.rows:
        return False
    if hydrated.state in ("unavailable", "not_available"):
        return False
    if isinstance(block, AttributionBlock):
        return chart is None
    return chart is None or _show_as(block) == "both"


def _total_unit(table: HydratedTable) -> str:
    """The unit the score column of a table states, which its total is stated in."""
    key = "change" if table.kind == "difference_attribution" else "score"
    for column in table.columns:
        if column.key == key:
            if column.unit is None:
                raise Invalid(f"table {table.id} states a total in no unit")
            return column.unit
    raise Invalid(f"table {table.id} states a total and holds no {key} column")


def _block_aliases(block: ReportBlock, sources: Mapping[str, HydratedSource]) -> list[str]:
    """The aliases a block reads, which is every alias of the report for a source table."""
    if isinstance(block, SourceTableBlock):
        return list(sources)
    return [alias for alias in aliases_of(block) if alias in sources]


def _databases(sources: Iterable[HydratedSource]) -> list[str]:
    """The name of each database these sources were read on, the first appearance first."""
    names: list[str] = []
    for source in sources:
        database = source.database
        if database is not None and database.name not in names:
            names.append(database.name)
    return names


def _digits(block: ReportBlock) -> int:
    """The number of significant figures a block prints its cells and its note's total to."""
    figured = (
        ComparisonBlock,
        RollupBlock,
        ContributionBlock,
        AttributionBlock,
        SensitivityBlock,
        StageMatrixBlock,
        ParameterTableBlock,
    )
    if isinstance(block, figured):
        return block.digits
    return DIGITS


def _method_families(block: ReportBlock, methods: Mapping[str, Method]) -> list[str]:
    """Each method family a block names once, in the order it first names it: alone under a
    comparison, whose headings name every category, and with the short label of each category
    named otherwise."""
    families: dict[str, list[str]] = {}
    comparison = isinstance(block, ComparisonBlock)
    for method_id in methods_of(block):
        method = methods.get(method_id)
        if method is None:
            continue
        labels = families.setdefault(method.impact_method, [])
        if not comparison:
            labels.append(short_label(method))
    if comparison:
        return list(families)
    return [f"{family}: {', '.join(labels)}" for family, labels in families.items()]


def _footnote(
    block: ReportBlock,
    hydrated: HydratedBlock,
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    language: Language,
) -> str | None:
    """Where a block's figures came from: its total, each method family it names once with the
    short label of each category its headings do not name, and the name of each database its
    sources were read on; None where it states none of them."""
    parts: list[str] = []
    if isinstance(hydrated, HydratedTable) and hydrated.total is not None:
        figure = rendered(hydrated.total, _total_unit(hydrated), _digits(block), language)
        parts.append(said("footnote_total", language, figure=figure))
    parts += _method_families(block, methods)
    parts += _databases(sources[alias] for alias in _block_aliases(block, sources))
    return " · ".join(parts) or None


def _gap(hydrated: HydratedBlock, title: TitleRead, language: Language) -> str | None:
    """The reader's line of a block that draws no figure or no prose or whose title does not
    resolve: the sentence of each cause in the order the causes hold, then the title's own where
    the title does not resolve, joined by a space; None where the block draws and its title
    resolves."""
    causes: list[BlockCause] = []
    if (
        isinstance(hydrated, HydratedTable | HydratedHeadline | HydratedGraph)
        and hydrated.state != "ok"
    ):
        causes = list(hydrated.causes)
    elif isinstance(hydrated, HydratedNarrative) and hydrated.runs is None:
        causes = list(hydrated.check.causes)
    sentences = [said(GAP_KEYS[cause], language) for cause in causes]
    if title.printed is None:
        sentences.append(said("gap_title_missing", language))
    if not sentences:
        return None
    return " ".join(sentences)


def _item(
    block: ReportBlock,
    blocks: Mapping[str, HydratedBlock],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    language: Language,
    titles: Mapping[str, TitleRead],
) -> SectionItem:
    """One block of a section, numbered once its section numbers it."""
    hydrated = blocks[block.id]
    title = titles[block.id]
    chart: ChartKind | None = None
    if isinstance(hydrated, HydratedTable) and hydrated.drawn:
        chart = hydrated.drawn[0].form
    table = _drawn_as_table(block, hydrated, chart)
    label: FigureLabel | None
    if isinstance(hydrated, HydratedGraph) and hydrated.state == "ok" or chart is not None:
        label = "figure"
    elif table:
        label = "table"
    else:
        label = None
    layout = (
        table_layout(hydrated)
        if isinstance(hydrated, HydratedTable) and (table or chart is not None)
        else None
    )
    return SectionItem(
        id=block.id,
        number=None,
        label=label,
        caption=caption_of(block, sources, methods, language),
        footnote=_footnote(block, hydrated, sources, methods, language),
        chart=chart,
        table=table,
        width=block.width,
        layout=layout,
        gap=_gap(hydrated, title, language),
    )


def sections_of(
    document: ReportDocument,
    blocks: Mapping[str, HydratedBlock],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    language: Language,
    titles: Mapping[str, TitleRead],
) -> list[HydratedSection]:
    """The report as its numbered sections: the first group that is not the opening is section 1,
    and within it each block drawn as a figure or a table takes the number n then one counting
    from 1, while prose and a gate take none."""
    numbers = document.numbered()
    sections: list[HydratedSection] = []
    for group in document.groups:
        held = numbers[group.id]
        index = held.printed
        if index is None:
            continue
        items = [_item(block, blocks, sources, methods, language, titles) for block in group.blocks]
        numbered: list[SectionItem] = []
        for item in items:
            if item.label is None:
                numbered.append(item)
                continue
            counted = sum(1 for held in numbered if held.label is not None) + 1
            numbered.append(item.model_copy(update={"number": f"{index}.{counted}"}))
        sections.append(
            HydratedSection(
                id=group.id,
                number=index,
                appendix=held.appendix,
                title=group.title,
                description=group.description,
                items=numbered,
            )
        )
    return sections


def opening_of(
    document: ReportDocument,
    blocks: Mapping[str, HydratedBlock],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    language: Language,
    titles: Mapping[str, TitleRead],
) -> HydratedSection | None:
    """The report's opening group as the section it is read by, no number on the section and none
    on a block of it; None where the report holds no opening."""
    for group in document.groups:
        if group.place != "opening":
            continue
        return HydratedSection(
            id=group.id,
            number=None,
            appendix=False,
            title=group.title,
            description=group.description,
            items=[
                _item(block, blocks, sources, methods, language, titles) for block in group.blocks
            ],
        )
    return None


def whole_of(
    opening: HydratedSection | None, sections: Sequence[HydratedSection]
) -> list[HydratedSection]:
    """The opening where the report holds one, then its sections."""
    return list(sections) if opening is None else [opening, *sections]


def draft_of(
    sections: Sequence[HydratedSection],
    blocks: Mapping[str, HydratedBlock],
    check: ReportCheck,
    language: Language,
) -> Draft | None:
    """The heading, the lines and the groups a report that does not pass opens with, and the next
    step its groups call for: one line for each item that draws nothing and one for each gate
    whose own check fails, in section order, a line of the opening naming its title alone; None
    while the report passes."""
    if check.passed:
        return None
    entries = {entry.block_id: entry for entry in check.incomplete}
    lines: list[DraftLine] = []
    grouped: dict[str, list[DraftPart]] = {}
    gapped = False
    for section in sections:
        named = section.title if section.number is None else f"{section.number} {section.title}"
        for item in section.items:
            where = f"{named} — "
            gap = item.gap
            if gap is not None:
                gapped = True
                caption = item.caption or item.id
                name = f"{where}{caption}"
                lines.append(
                    DraftLine(section_id=section.id, block_id=item.id, text=f"{name}: {gap}")
                )
                entry = entries[item.id]
                key: WordKey = (
                    "gap_title_missing" if entry.state == "ok" else GAP_KEYS[entry.causes[0]]
                )
                grouped.setdefault(said(key, language), []).append(
                    DraftPart(
                        section_id=section.id,
                        block_id=item.id,
                        name=name,
                        reason=entry.reason if entry.reason else None,
                    )
                )
            block = blocks[item.id]
            if isinstance(block, HydratedGate) and not block.passed:
                named_gate = block.id if block.title == "" else block.title
                name = f"{where}{named_gate}"
                lines.append(
                    DraftLine(
                        section_id=section.id,
                        block_id=item.id,
                        text=f"{name}: {said('gate_fails', language)}",
                    )
                )
                grouped.setdefault(said("group_gate_fails", language), []).append(
                    DraftPart(section_id=section.id, block_id=item.id, name=name, reason=None)
                )
    groups = [
        DraftGroup(
            text=text,
            count=(
                said("draft_part_one", language)
                if len(parts) == 1
                else said("draft_part_many", language, n=str(len(parts)))
            ),
            parts=parts,
        )
        for text, parts in grouped.items()
    ]
    if any(cause in HELD_BY_SOURCES for entry in check.incomplete for cause in entry.causes):
        next_step: DraftNext = "sources"
    elif all(gate.passed for gate in check.gates) and all(
        cause == "prompt_unanswered" for entry in check.incomplete for cause in entry.causes
    ):
        next_step = "write"
    else:
        next_step = "review"
    heading = said("draft_incomplete" if gapped else "draft_check_fails", language)
    return Draft(heading=heading, lines=lines, groups=groups, next=next_step)


def about_of(
    document: ReportDocument,
    sources: Sequence[HydratedSource],
    methods: Mapping[str, Method],
    language: Language,
) -> str:
    """The line a report introduces itself by: the databases its sources were read on, the method
    families its blocks name, and how many sources it pins; a part that holds nothing is left
    out."""
    families: list[str] = []
    for block in document.blocks():
        for method_id in methods_of(block):
            method = methods.get(method_id)
            if method is not None and method.impact_method not in families:
                families.append(method.impact_method)
    count = (
        said("source_count_one", language)
        if len(sources) == 1
        else said("source_count_many", language, n=str(len(sources)))
    )
    parts = [", ".join(_databases(sources)), ", ".join(families), count]
    return " · ".join(part for part in parts if part)


def _row_label(table: HydratedTable, key: str) -> str:
    """The label of the row a term cites, refused where the table holds no row of that key."""
    for row in table.rows:
        if row.key == key:
            return row.label
    raise Invalid(f"the table {table.id} holds no row {key}")


def _column_label(table: HydratedTable, key: str) -> str:
    """The word a term's column prints in the table's head, refused where the table holds no
    column of that key."""
    for column in table.columns:
        if column.key == key:
            return column.short_label
    raise Invalid(f"the table {table.id} holds no column {key}")


def _column_words(table: HydratedTable, key: str) -> str:
    """The full words a term's column states, refused where the table holds no column of that
    key."""
    for column in table.columns:
        if column.key == key:
            return column.label
    raise Invalid(f"the table {table.id} holds no column {key}")


def _figure_label(
    ref: Ref,
    table: HydratedTable,
    caption: str,
    source: HydratedSource | None,
    separate: Sequence[str],
    language: Language,
) -> str:
    """The label a figure is cited by: the caption of the total it is, the label of the row it is a
    part of, the label of the row whose share it is, the row and the full words of its column for a
    matrix with its source, the word of its column beside the label of its row and source where it
    is a run's figure, and what a total leaves out where stages are reported separately."""
    if table.kind == "stage_matrix":
        if source is None:
            raise Invalid(f"the table {table.id} names no source")
        row = _row_label(table, cast("str", ref.method_id))
        column = "total" if ref.kind == "total" else cast("str", ref.part)
        label = said(
            "figure_matrix_label",
            language,
            row=row,
            source=source.label,
            column=_column_words(table, column),
        )
        if ref.kind == "total":
            return _separate_label(label, separate, language)
        return label
    if ref.kind == "total":
        return _separate_label(
            said("figure_total_label", language, caption=caption),
            separate or table.separate,
            language,
        )
    row = _row_label(table, cast("str", ref.part))
    if ref.kind == "run":
        if source is None:
            raise Invalid(f"the table {table.id} names no source")
        label = said(
            "figure_run_label",
            language,
            column=_column_label(table, cast("str", ref.column)),
            row=row,
            source=source.label,
        )
        return _separate_label(label, separate or separate_names(source), language)
    return row if ref.kind == "part" else said("figure_share_label", language, row=row)


def _separate_label(label: str, separate: Sequence[str], language: Language) -> str:
    """A figure's label with the stages its source leaves out named where it leaves any."""
    if not separate:
        return label
    stages = ", ".join(stage_label(stage, language) for stage in separate)
    return said("figure_separate_label", language, caption=label, stages=stages)


def _cite(
    ref: Ref,
    value: Cited,
    blocks: Mapping[str, ReportBlock],
    tables: Mapping[str, HydratedTable],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    captions: Mapping[str, str],
    language: Language,
) -> CitedFigure:
    """One figure a term reads: the label it is read by, the figure as prose prints it, and the
    block and the source it was read from."""
    if ref.kind in ALIAS_REF_KINDS:
        block_id: str | None = None
        alias: str | None = ref.owner
        if ref.kind == "meta":
            label = said(
                "figure_metadata_label",
                language,
                key=cast("str", ref.name).replace("_", " "),
                source=sources[ref.owner].label,
            )
        elif ref.kind == "param":
            label = said(
                "figure_parameter_label",
                language,
                name=cast("str", ref.name),
                source=sources[ref.owner].label,
            )
        else:
            held = sources[ref.owner]
            label = f"{held.label}, {_indicator(cast('str', ref.method_id), methods)}"
            label = _separate_label(label, separate_names(held), language)
    else:
        names = aliases_of(blocks[ref.owner])
        block_id = ref.owner
        alias = names[0] if len(names) == 1 else None
        held_source = None if alias is None else sources[alias]
        separate: list[str] = []
        for one in aliases_of(blocks[ref.owner]):
            if one not in sources:
                continue
            for name in separate_names(sources[one]):
                if name not in separate:
                    separate.append(name)
        label = _figure_label(
            ref,
            tables[ref.owner],
            captions[ref.owner],
            held_source,
            separate,
            language,
        )
    source = None if alias is None else sources.get(alias)
    return CitedFigure(
        key=ref.text,
        placeholder=placeholder_of(ref.text),
        label=label,
        printed=printed_value(value, DIGITS, language),
        block_id=block_id,
        alias=alias,
        content_hash=None if source is None else source.content_hash,
        short_hash=None if source is None else source.short_hash,
    )


def _category_of(
    ref: Ref, tables: Mapping[str, HydratedTable], methods: Mapping[str, Method]
) -> str | None:
    """The short label of the category a figure is scored under, and None where it names none."""
    if ref.kind == "score":
        method_id = ref.method_id
    elif ref.kind in ("total", "part", "share"):
        table = tables.get(ref.owner)
        if ref.method_id is not None:
            method_id = ref.method_id
        else:
            method_id = None if table is None else table.method_id
    else:
        return None
    if method_id is None:
        return None
    method = methods.get(method_id)
    return None if method is None else short_label(method)


def _derivation(
    term: Term,
    cites: Sequence[CitedFigure],
    categories: Sequence[str | None],
    language: Language,
) -> str:
    """What a figure is derived from: the one figure it states, or the operator over all the
    figures it joins, naming each category where the operands' categories differ."""
    if term.operator is None:
        return f"{cites[0].label} {cites[0].printed}"
    differing = len({category for category in categories if category is not None}) > 1
    labels = [
        f"{cite.label}, {category}"
        if differing and category is not None and category not in cite.label
        else cite.label
        for cite, category in zip(cites, categories, strict=True)
    ]
    parts = [f"{label} {cite.printed}" for label, cite in zip(labels, cites, strict=True)]
    operator = said(OPERATOR_KEYS[term.operator], language)
    if len(parts) > 2:
        return said(
            "derivation_many",
            language,
            operator=operator,
            figures=", ".join(parts[:-1]),
            last=parts[-1],
        )
    return said(
        "derivation",
        language,
        operator=operator,
        left_label=labels[0],
        left=cites[0].printed,
        right_label=labels[1],
        right=cites[1].printed,
    )


def _spans(body: str) -> list[str | Placed]:
    """A body as the runs it is made of, in the order it stands: the text between its placeholders,
    each non-empty, and each placeholder."""
    spans: list[str | Placed] = []
    at = 0
    for placed in placeholders(body):
        if placed.start > at:
            spans.append(body[at : placed.start])
        spans.append(placed)
        at = placed.end
    if at < len(body):
        spans.append(body[at:])
    return spans


def body_parts(
    block: NarrativeBlock,
    values: Mapping[str, Held],
    language: Language,
) -> list[BodyPart]:
    """A narrative's body as the text it holds and each placeholder it stands, the placeholder
    carrying the term it states and the figure prose prints it as, and none while the term does
    not resolve."""
    parts: list[BodyPart] = []
    for span in _spans(block.body):
        if isinstance(span, str):
            parts.append(TextPart(text=span))
            continue
        why = unresolved(span.term, values)
        printed = None
        if why is None:
            held = term_value(span.term, values, language)
            printed = printed_value(held, span.term.digits, language)
        parts.append(
            PlaceholderPart(
                source=block.body[span.start : span.end],
                term=span.term.text,
                printed=printed,
            )
        )
    return parts


def report_figures(
    values: Mapping[str, Cited],
    blocks: Mapping[str, ReportBlock],
    tables: Mapping[str, HydratedTable],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    captions: Mapping[str, str],
    language: Language,
) -> list[CitedFigure]:
    """Every figure the report holds, with the placeholder that cites it, in the order the values
    hold them."""
    return [
        _cite(parse_ref(key), value, blocks, tables, sources, methods, captions, language)
        for key, value in values.items()
    ]


def report_methods(document: ReportDocument, methods: Mapping[str, Method]) -> list[ReportMethod]:
    """Every method a block of the document names, first named first: the short label it is picked
    by, its full label, its unit and its family, and its id alone where the databases hold no such
    method."""
    named = list(dict.fromkeys(one for block in document.blocks() for one in methods_of(block)))
    held = [methods[one] for one in named if one in methods]
    labels = dict(zip([method.id for method in held], column_labels(held), strict=True))
    return [
        ReportMethod(
            id=one,
            short_label=labels.get(one, one),
            label=full_label(methods[one]) if one in methods else one,
            unit=None if one not in methods else methods[one].unit,
            family=None if one not in methods else methods[one].impact_method,
        )
        for one in named
    ]


def prose_runs(
    block: NarrativeBlock,
    values: Mapping[str, Held],
    blocks: Mapping[str, ReportBlock],
    tables: Mapping[str, HydratedTable],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    captions: Mapping[str, str],
    language: Language,
) -> list[ProseRun] | None:
    """A narrative's body as the runs it is drawn from: the text between its placeholders, and each
    placeholder as the figure it cites with what that figure was read from. None while a term
    answers no figure, so a narrative that does not resolve draws no half sentence; none for a
    prompt, which draws no half sentence either."""
    if block.prompt:
        return None
    spans = _spans(block.body)
    if any(unresolved(span.term, values) is not None for span in spans if isinstance(span, Placed)):
        return None
    runs: list[ProseRun] = []
    for span in spans:
        if isinstance(span, str):
            runs.append(TextRun(text=span))
            continue
        one = span
        held = term_value(one.term, values, language)
        cites: list[CitedFigure] = []
        for ref in one.term.refs:
            value = values[ref.text]
            if isinstance(value, MissingValue):
                return None
            cites.append(_cite(ref, value, blocks, tables, sources, methods, captions, language))
        categories = [_category_of(ref, tables, methods) for ref in one.term.refs]
        derivation = _derivation(one.term, cites, categories, language)
        runs.append(
            FigureRun(
                text=printed_value(held, one.term.digits, language),
                term=one.term.text,
                derivation=derivation,
                cites=cites,
            )
        )
    return runs
