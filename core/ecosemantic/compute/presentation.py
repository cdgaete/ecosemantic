"""The order a hydrated report is read in: its numbered sections, the caption each block is read
by, the footnote that states where a block's figures came from, the line the report introduces
itself by, and a narrative's prose as the runs of text and cited figures it is drawn from.

A block that answers no row takes no number, no caption label and no chart: it draws its reason
instead. A block drawn as a figure is numbered, and so is one drawn as a table; prose and a gate
take no number. A narrative holding a term the report answers no figure for is drawn as no run at
all, so no half sentence reaches the page.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import assert_never, cast

from ecosemantic.compute.labels import column_labels, full_label, short_label
from ecosemantic.compute.narrative import (
    Operator,
    Placed,
    Ref,
    Term,
    parse_ref,
    placeholder_of,
    placeholders,
    term_value,
    unresolved,
)
from ecosemantic.compute.reports import (
    DIGITS,
    BodyPart,
    ChartKind,
    CitedFigure,
    FigureLabel,
    FigureRun,
    HydratedBlock,
    HydratedSection,
    HydratedSource,
    HydratedTable,
    PlaceholderPart,
    PlaceholderValue,
    ProseRun,
    ReportMethod,
    SectionItem,
    TextPart,
    TextRun,
    rendered,
)
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    ContributionView,
    GateBlock,
    NarrativeBlock,
    ReportBlock,
    ReportDocument,
    RollupBlock,
    RollupGrouping,
    SensitivityBlock,
    SensitivityMode,
    ShowAs,
    SourceTableBlock,
    aliases_of,
)

COMPARISON_CAPTION = "Scores of each source"
SOURCE_TABLE_CAPTION = "Sources"
GATE_CAPTION = "Consistency check"
MONTE_CARLO_CAPTION = "Monte Carlo spread"
ROLLUP_WORDS: dict[RollupGrouping, str] = {
    "source": "source",
    "role": "role",
    "stage": "life-cycle stage",
    "direct_vs_upstream": "direct and upstream parts",
}
CONTRIBUTION_WORDS: dict[ContributionView, str] = {
    "process": "process",
    "path": "supply path",
    "flow": "elementary flow",
    "stage": "life-cycle stage",
    "sankey": "flow diagram",
}
STUDY_WORDS: dict[SensitivityMode, str] = {
    "tornado": "Tornado",
    "curve": "Curve",
    "breakeven": "Breakeven point",
}
OPERATOR_WORDS: dict[Operator, str] = {
    "sum": "sum",
    "difference": "difference",
    "percent": "percentage",
    "change": "change",
    "factor": "ratio",
}


def _indicator(method_id: str, methods: Mapping[str, Method]) -> str:
    """A method's short label, and its id where the databases hold no method under it."""
    method = methods.get(method_id)
    return method_id if method is None else short_label(method)


def caption_of(
    block: ReportBlock, sources: Mapping[str, HydratedSource], methods: Mapping[str, Method]
) -> str:
    """The caption a block is read by: its own title where it states one, and otherwise the
    indicator it is scored under, the source it reads and the axis it states."""
    if block.title.strip():
        return block.title
    match block:
        case ComparisonBlock():
            return COMPARISON_CAPTION
        case RollupBlock():
            return f"{_indicator(block.method_id, methods)} by {ROLLUP_WORDS[block.by]}"
        case ContributionBlock():
            return (
                f"{_indicator(block.method_id, methods)} of {sources[block.alias].label}, "
                f"by {CONTRIBUTION_WORDS[block.by]}"
            )
        case AttributionBlock():
            return (
                f"{_indicator(block.method_id, methods)}: {sources[block.other_alias].label} "
                f"against {sources[block.base_alias].label}"
            )
        case SensitivityBlock():
            label = sources[block.alias].label
            if block.mode == "monte_carlo":
                return f"{MONTE_CARLO_CAPTION} of {label}"
            return f"{STUDY_WORDS[block.mode]} of {label}"
        case SourceTableBlock():
            return SOURCE_TABLE_CAPTION
        case GateBlock():
            return GATE_CAPTION
        case NarrativeBlock():
            return ""
        case _:
            assert_never(block)


def _show_as(block: ReportBlock) -> ShowAs | None:
    """The form a block asks to be drawn in, and None for a block that asks for none."""
    if isinstance(block, GateBlock | NarrativeBlock | SourceTableBlock):
        return None
    return block.show_as


def _chart(block: ReportBlock, hydrated: HydratedBlock) -> ChartKind | None:
    """The chart a block draws: none where it asks for a table or holds no row, none for a
    contribution over paths, an interval for a study, and bars for two or more rows."""
    show = _show_as(block)
    if show is None or show == "table":
        return None
    if not isinstance(hydrated, HydratedTable) or not hydrated.rows:
        return None
    if isinstance(block, ContributionBlock) and block.by == "path":
        return None
    if isinstance(block, SensitivityBlock):
        return "interval"
    return None if len(hydrated.rows) == 1 else "bars"


def _drawn_as_table(block: ReportBlock, hydrated: HydratedBlock, chart: ChartKind | None) -> bool:
    """Whether a block draws a table beside or instead of a chart: it holds a row, and it draws no
    chart or asks for both."""
    if not isinstance(hydrated, HydratedTable) or not hydrated.rows:
        return False
    return chart is None or _show_as(block) == "both"


def _total_unit(table: HydratedTable) -> str:
    """The unit the score column of a table states, which its total is stated in."""
    for column in table.columns:
        if column.key == "score":
            if column.unit is None:
                raise Invalid(f"table {table.id} states a total in no unit")
            return column.unit
    raise Invalid(f"table {table.id} states a total and holds no score column")


def _method_ids(block: ReportBlock) -> list[str]:
    """The methods a block is scored under, in the order it names them."""
    if isinstance(block, ComparisonBlock):
        return list(block.method_ids)
    if isinstance(block, AttributionBlock | ContributionBlock | RollupBlock):
        return [block.method_id]
    return []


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


def _footnote(
    block: ReportBlock,
    hydrated: HydratedBlock,
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
) -> str | None:
    """Where a block's figures came from: its total, the full label of each method it names and
    the name of each database its sources were read on; None where it states none of them."""
    parts: list[str] = []
    if isinstance(hydrated, HydratedTable) and hydrated.total is not None:
        parts.append(f"Total {rendered(hydrated.total, _total_unit(hydrated), DIGITS)}")
    parts += [full_label(methods[one]) for one in _method_ids(block) if one in methods]
    parts += _databases(sources[alias] for alias in _block_aliases(block, sources))
    return " · ".join(parts) or None


def _item(
    block: ReportBlock,
    blocks: Mapping[str, HydratedBlock],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
) -> SectionItem:
    """One block of a section, numbered once its section numbers it."""
    hydrated = blocks[block.id]
    chart = _chart(block, hydrated)
    table = _drawn_as_table(block, hydrated, chart)
    if chart is not None:
        label: FigureLabel | None = "figure"
    elif table:
        label = "table"
    else:
        label = None
    return SectionItem(
        id=block.id,
        number=None,
        label=label,
        caption=caption_of(block, sources, methods),
        footnote=_footnote(block, hydrated, sources, methods),
        chart=chart,
        table=table,
        width=block.width,
    )


def sections_of(
    document: ReportDocument,
    blocks: Mapping[str, HydratedBlock],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
) -> list[HydratedSection]:
    """The report as its numbered sections: group n is section n, and within it each block drawn
    as a figure or a table takes the number n then one counting from 1, while prose and a gate
    take none."""
    sections: list[HydratedSection] = []
    for index, group in enumerate(document.groups, start=1):
        items = [_item(block, blocks, sources, methods) for block in group.blocks]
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
                number=str(index),
                title=group.title,
                description=group.description,
                items=numbered,
            )
        )
    return sections


def about_of(
    document: ReportDocument,
    sources: Sequence[HydratedSource],
    methods: Mapping[str, Method],
) -> str:
    """The line a report introduces itself by: the databases its sources were read on, the method
    families its blocks name, and how many sources it pins; a part that holds nothing is left
    out."""
    families: list[str] = []
    for block in document.blocks():
        for method_id in _method_ids(block):
            method = methods.get(method_id)
            if method is not None and method.impact_method not in families:
                families.append(method.impact_method)
    count = "1 source" if len(sources) == 1 else f"{len(sources)} sources"
    parts = [", ".join(_databases(sources)), ", ".join(families), count]
    return " · ".join(part for part in parts if part)


def _row_label(table: HydratedTable, key: str) -> str:
    """The label of the row a term cites, refused where the table holds no row of that key."""
    for row in table.rows:
        if row.key == key:
            return row.label
    raise Invalid(f"the table {table.id} holds no row {key}")


def _figure_label(ref: Ref, table: HydratedTable, caption: str) -> str:
    """The label a figure is cited by: the caption of the total it is, the label of the row it is a
    part of, and the label of the row whose share it is."""
    if ref.kind == "total":
        return f"total of {caption}"
    row = _row_label(table, cast("str", ref.part))
    return row if ref.kind == "part" else f"share of {row}"


def _cite(
    ref: Ref,
    value: PlaceholderValue,
    blocks: Mapping[str, ReportBlock],
    tables: Mapping[str, HydratedTable],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    captions: Mapping[str, str],
) -> CitedFigure:
    """One figure a term reads: the label it is read by, the figure as prose prints it, and the
    block and the source it was read from."""
    if ref.kind == "score":
        block_id: str | None = None
        alias: str | None = ref.owner
        label = f"{sources[ref.owner].label}, {_indicator(cast('str', ref.method_id), methods)}"
    else:
        names = aliases_of(blocks[ref.owner])
        block_id = ref.owner
        alias = names[0] if len(names) == 1 else None
        label = _figure_label(ref, tables[ref.owner], captions[ref.owner])
    source = None if alias is None else sources.get(alias)
    return CitedFigure(
        key=ref.text,
        placeholder=placeholder_of(ref.text),
        label=label,
        printed=rendered(value.value, value.unit, DIGITS),
        block_id=block_id,
        alias=alias,
        content_hash=None if source is None else source.content_hash,
        short_hash=None if source is None else source.short_hash,
    )


def _derivation(term: Term, cites: Sequence[CitedFigure]) -> str:
    """What a figure is derived from: the one figure it states, or the operator over the two it
    joins."""
    if term.operator is None:
        return f"{cites[0].label} {cites[0].printed}"
    left, right = cites
    return (
        f"{OPERATOR_WORDS[term.operator]} of {left.label} {left.printed} and "
        f"{right.label} {right.printed}"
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


def body_parts(block: NarrativeBlock, values: Mapping[str, PlaceholderValue]) -> list[BodyPart]:
    """A narrative's body as the text it holds and each placeholder it stands, the placeholder
    carrying the term it states and the figure prose prints it as, and none while the term does
    not resolve."""
    parts: list[BodyPart] = []
    for span in _spans(block.body):
        if isinstance(span, str):
            parts.append(TextPart(text=span))
            continue
        reason = unresolved(span.term, values)
        printed = None
        if reason is None:
            held = term_value(span.term, values)
            printed = rendered(held.value, held.unit, span.term.digits)
        parts.append(
            PlaceholderPart(
                source=block.body[span.start : span.end],
                term=span.term.text,
                printed=printed,
            )
        )
    return parts


def report_figures(
    values: Mapping[str, PlaceholderValue],
    blocks: Mapping[str, ReportBlock],
    tables: Mapping[str, HydratedTable],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    captions: Mapping[str, str],
) -> list[CitedFigure]:
    """Every figure the report holds, with the placeholder that cites it, in the order the values
    hold them."""
    return [
        _cite(parse_ref(key), value, blocks, tables, sources, methods, captions)
        for key, value in values.items()
    ]


def report_methods(document: ReportDocument, methods: Mapping[str, Method]) -> list[ReportMethod]:
    """Every method a block of the document names, first named first: the short label it is picked
    by, its full label, its unit and its family, and its id alone where the databases hold no such
    method."""
    named = list(dict.fromkeys(one for block in document.blocks() for one in _method_ids(block)))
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
    values: Mapping[str, PlaceholderValue],
    blocks: Mapping[str, ReportBlock],
    tables: Mapping[str, HydratedTable],
    sources: Mapping[str, HydratedSource],
    methods: Mapping[str, Method],
    captions: Mapping[str, str],
) -> list[ProseRun] | None:
    """A narrative's body as the runs it is drawn from: the text between its placeholders, and each
    placeholder as the figure it cites with what that figure was read from. None while a term
    answers no figure, so a narrative that does not resolve draws no half sentence."""
    spans = _spans(block.body)
    if any(unresolved(span.term, values) is not None for span in spans if isinstance(span, Placed)):
        return None
    runs: list[ProseRun] = []
    for span in spans:
        if isinstance(span, str):
            runs.append(TextRun(text=span))
            continue
        one = span
        held = term_value(one.term, values)
        cites = [
            _cite(ref, values[ref.text], blocks, tables, sources, methods, captions)
            for ref in one.term.refs
        ]
        runs.append(
            FigureRun(
                text=rendered(held.value, held.unit, one.term.digits),
                term=one.term.text,
                derivation=_derivation(one.term, cites),
                cites=cites,
            )
        )
    return runs
