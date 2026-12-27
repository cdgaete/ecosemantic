"""What a chat's panel draws of a calculation: its title, its facts, its figure, its warnings,
its charts, its rows and its notes, every number and word printed."""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple, assert_never

from pydantic import BaseModel

from ecosemantic.compute.charts import (
    BarRow,
    BarsChart,
    Bins,
    DistributionChart,
    DrawnFigures,
    bar_panel,
    bins_of,
    distribution_panel,
)
from ecosemantic.compute.headline import method_line, product_amount
from ecosemantic.compute.labels import (
    column_labels,
    distinct_keys,
    row_key,
    stage_key,
    stage_label,
)
from ecosemantic.compute.montecarlo import constant
from ecosemantic.compute.reports import (
    DIGITS,
    Cell,
    Comparison,
    HydratedSource,
    TableRow,
    located,
    process_key,
    rows_of,
    shares_withheld,
)
from ecosemantic.compute.results import ContributionResult, ImpactResult, PinBehind
from ecosemantic.compute.words import (
    ReportWords,
    printed_change,
    printed_number,
    printed_share,
    printed_tick,
    rendered,
    report_words,
    said,
)
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method, Side, method_by_id
from ecosemantic.ports.reports import Language
from ecosemantic.ports.types import (
    HISTOGRAM_BINS,
    AvoidedPart,
    Cut,
    Decomposition,
    FlowHotspot,
    InventoryOrder,
    InventoryRow,
    LinkedLoop,
    MonteCarloCategory,
    MonteCarloResult,
    Score,
)

LARGEST = 5


class Figure(BaseModel):
    """A printed figure and its unit."""

    printed: str
    unit: str


class PanelRow(BaseModel):
    """One row of a panel: its key, label, note under it, printed value and unit, share, depth
    and whether it stands apart."""

    key: str
    label: str
    under: str
    printed: str
    unit: str
    share: str
    level: int
    separate: bool


class Body(BaseModel):
    """What a chat's panel draws of a calculation: its title, facts, headline, warnings, charts,
    words, rows and notes."""

    title: str
    facts: list[str]
    headline: Figure | None
    warnings: list[str]
    charts: list[BarsChart | DistributionChart]
    words: ReportWords
    rows_heading: str
    rows: list[PanelRow]
    notes: list[str]


class DemandLine(NamedTuple):
    """One demanded item's amount, unit, product name and whether it treats waste."""

    amount: float
    unit: str
    product: str
    treated: bool


class Listed(NamedTuple):
    """What an inventory page lists: its order, side, compartment, query, case and whether
    another page follows."""

    order: InventoryOrder
    side: Side | None
    compartment: str | None
    query: str | None
    variant: str | None
    more: bool


def _demand_text(line: DemandLine, language: Language) -> str:
    """One demanded item as a per sentence names it."""
    text = product_amount(line.amount, line.unit, line.product, language)
    return f"{text} {said('treated', language)}" if line.treated else text


def per_line(lines: Sequence[DemandLine], language: Language) -> str:
    """What a result is per, naming each demanded item and joining them as a sentence."""
    named = [_demand_text(line, language) for line in lines]
    if not named:
        raise Invalid("a demand names nothing to state a result per")
    if len(named) == 1:
        what = named[0]
    elif len(named) == 2:
        what = f"{named[0]} {said('and', language)} {named[1]}"
    else:
        what = f"{named[0]}, {named[1]} {said('and_more', language, n=str(len(named) - 2))}"
    return said("per", language, what=what)


def warnings_of(
    loops: Sequence[Sequence[str]],
    linked: Sequence[LinkedLoop],
    inside: Sequence[str],
    behind: Sequence[PinBehind],
    language: Language,
) -> list[str]:
    """The warnings a result carries, one sentence each, in order, equal sentences once."""
    sentences = [said("credit_loop", language, codes=", ".join(loop)) for loop in loops]
    sentences += [
        said("linked_credit_loop", language, codes=", ".join(loop.codes)) for loop in linked
    ]
    sentences += [said("credit_inside", language, named=name) for name in inside]
    sentences += [said("link_changed", language, name=changed.name) for changed in behind]
    return list(dict.fromkeys(sentences))


def caveat_warnings(methods: Sequence[Method], labels: Sequence[str], several: bool) -> list[str]:
    """Each method's caveat once, after its label where several methods are scored."""
    sentences = [
        f"{label}: {method.caveat}" if several else method.caveat
        for method, label in zip(methods, labels, strict=True)
        if method.caveat is not None
    ]
    return list(dict.fromkeys(sentences))


def _input_note(method: Method, language: Language) -> list[str]:
    """The note a category taken in as positive carries where it is scored alone."""
    if method.direction != "input":
        return []
    return [said("panel_input_note", language)]


def case_loops(name: str, loops: Sequence[Sequence[str]], language: Language) -> list[str]:
    """The warning for each credit loop inside a case, naming the case."""
    return [said("case_credit_loop", language, name=name, codes=", ".join(loop)) for loop in loops]


def dropped_line(result: MonteCarloResult, language: Language) -> str | None:
    """How many draws a run dropped of how many it took, and none where it dropped none."""
    if not result.dropped_draws:
        return None
    count = len(result.dropped_draws)
    taken = result.n + count
    return said("dropped_draws", language, count=str(count), taken=str(taken))


def _score_of(scores: Sequence[Score], method_id: str) -> Score:
    """The score of this method among an answer's scores, refused where none names it."""
    for score in scores:
        if score.method_id == method_id:
            return score
    raise Invalid(f"the answer holds no score for method {method_id!r}")


def _case_fact(count: int, language: Language) -> str:
    """The case fact of a result with this many variants."""
    if count == 0:
        return said("base_case", language)
    if count == 1:
        return said("case_against_one", language)
    return said("case_against_many", language, n=str(count))


def _bar_rows(result: ImpactResult, method: Method, language: Language) -> list[BarRow]:
    """The base and each variant's bar of one method, the base first with an empty share."""
    base = _score_of(result.scores, method.id)
    keys = distinct_keys(["base", *(row_key(variant.name) for variant in result.variants)])
    rows = [
        BarRow(
            key=keys[0],
            label=said("base_case", language),
            value=base.value,
            printed=printed_number(base.value, DIGITS, language),
            share="",
        )
    ]
    for index, variant in enumerate(result.variants, start=1):
        score = _score_of(variant.scores, method.id)
        rows.append(
            BarRow(
                key=keys[index],
                label=variant.name,
                value=score.value,
                printed=printed_number(score.value, DIGITS, language),
                share=printed_change(score.value, base.value, method.unit, DIGITS, language),
            )
        )
    return rows


def _draws(
    result: ImpactResult,
    category: MonteCarloCategory,
    method: Method,
    label: str,
    several: bool,
    language: Language,
) -> tuple[DistributionChart | None, str]:
    """One category's distribution chart where its draws vary, and the note it prints."""
    summary = category.summary
    prefix = f"{label}: " if several else ""
    histogram = category.histogram
    samples = category.samples
    if histogram is not None:
        if constant((histogram.low, histogram.high)):
            return None, prefix + said("same_draws", language, n=str(summary.n))
        bins = Bins(
            width=(histogram.high - histogram.low) / HISTOGRAM_BINS,
            start=histogram.low,
            counts=histogram.counts,
        )
        width = printed_number(bins.width, DIGITS, language)
    else:
        if samples is None:
            samples = category.sampled()
        if constant(samples):
            return None, prefix + said("same_draws", language, n=str(summary.n))
        bins = bins_of(samples)
        width = printed_tick(bins.width, bins.width, bins.width, language)
    reported = _score_of(result.scores, category.method_id)
    below: float | None = None
    if samples is not None:
        under = sum(
            1
            for sample in samples
            if sample < reported.value and not constant((sample, reported.value))
        )
        below = under / len(samples)
    chart = DistributionChart(
        panels=[
            distribution_panel(
                heading=f"{label} ({method.unit})" if several else "",
                unit=method.unit,
                bins=bins,
                width=width,
                figures=DrawnFigures(
                    low=summary.percentiles[0],
                    median=summary.median,
                    high=summary.percentiles[1],
                    reported=reported.value,
                    below=below,
                ),
                digits=DIGITS,
                language=language,
            )
        ]
    )
    note = said(
        "draws_between",
        language,
        n=str(summary.n),
        low=printed_number(summary.percentiles[0], DIGITS, language),
        high=printed_number(summary.percentiles[1], DIGITS, language),
        unit=method.unit,
    )
    return chart, prefix + note


def impact_body(
    title: str,
    per: str,
    result: ImpactResult,
    language: Language,
) -> Body:
    """What a panel draws of an impact: its title, facts, headline, warnings, charts, rows and
    notes."""
    methods = result.methods
    several = len(methods) > 1
    labels = column_labels(methods)
    facts = [
        per,
        _case_fact(len(result.variants), language),
        methods[0].impact_method if several else method_line(methods[0]),
        result.database.name,
    ]
    headline: Figure | None = None
    if not several and not result.variants:
        base = _score_of(result.scores, methods[0].id)
        headline = Figure(
            printed=printed_number(base.value, DIGITS, language),
            unit=base.unit,
        )
    warnings = caveat_warnings(methods, labels, several) + warnings_of(
        result.credit_loops,
        result.linked_credit_loops,
        result.credit_inside,
        result.links_behind,
        language,
    )
    for variant in result.variants:
        warnings.extend(case_loops(variant.name, variant.credit_loops, language))
    if result.uncertainty is not None:
        line = dropped_line(result.uncertainty, language)
        if line is not None:
            warnings.append(line)
    for variant in result.variants:
        if variant.uncertainty is not None:
            line = dropped_line(variant.uncertainty, language)
            if line is not None:
                warnings.append(f"{variant.name}: {line}")
    charts: list[BarsChart | DistributionChart] = []
    if result.variants:
        for method, label in zip(methods, labels, strict=True):
            panel = bar_panel(
                heading=f"{label} ({method.unit})",
                rows=_bar_rows(result, method, language),
                separate=[],
                language=language,
            )
            charts.append(BarsChart(panels=[panel], total="", ring=None))
    notes: list[str] = []
    if result.uncertainty is not None:
        labels_by_id = dict(zip([method.id for method in methods], labels, strict=True))
        for category in result.uncertainty.categories:
            method = method_by_id(methods, category.method_id)
            label = labels_by_id[method.id]
            chart, note = _draws(
                result,
                category,
                method,
                label,
                several,
                language,
            )
            if chart is not None:
                charts.append(chart)
            notes.append(note)
    if not several:
        notes.extend(_input_note(methods[0], language))
    rows: list[PanelRow] = []
    if several and not result.variants:
        keys = distinct_keys([row_key(method.id) for method in methods])
        for method, label, key in zip(methods, labels, keys, strict=True):
            base = _score_of(result.scores, method.id)
            rows.append(
                PanelRow(
                    key=key,
                    label=label,
                    under=(
                        said("panel_input_under", language) if method.direction == "input" else ""
                    ),
                    printed=printed_number(base.value, DIGITS, language),
                    unit=method.unit,
                    share="",
                    level=0,
                    separate=False,
                )
            )
    return Body(
        title=title,
        facts=facts,
        headline=headline,
        warnings=warnings,
        charts=charts,
        words=report_words(language),
        rows_heading="",
        rows=rows,
        notes=notes,
    )


class _Part(NamedTuple):
    key: str
    label: str
    score: float


class _Rest(NamedTuple):
    value: float
    count: int
    burdens: float
    credits: float


def _flow_label(item: FlowHotspot) -> str:
    """A flow's name with its compartment and, where it states one, its sub-compartment."""
    if item.sub_compartment is None:
        return f"{item.name} ({item.compartment})"
    return f"{item.name} ({item.compartment}, {item.sub_compartment})"


def _contribution_parts(result: ContributionResult, language: Language) -> list[_Part]:
    """Every part of a decomposition on its axis, with distinct keys."""
    match result.by:
        case "process":
            raw = [
                _Part(process_key(item.ref), located(item.name, item.location), item.score)
                for item in rows_of(result.processes, result.by)
            ]
        case "flow":
            raw = [
                _Part(row_key(item.flow.id), _flow_label(item), item.score)
                for item in rows_of(result.flows, result.by)
            ]
        case "stage":
            raw = [
                _Part(stage_key(item.stage), stage_label(item.stage, language), item.score)
                for item in rows_of(result.stages, result.by)
            ]
        case "path":
            raise Invalid("a contribution by path holds no flat parts")
        case _:
            assert_never(result.by)
    keys = distinct_keys([part.key for part in raw])
    return [
        _Part(key=key, label=part.label, score=part.score)
        for key, part in zip(keys, raw, strict=True)
    ]


def _chart_parts(parts: Sequence[_Part], cut: Cut | None) -> tuple[list[_Part], _Rest | None]:
    """The parts a contribution chart draws and the rest of them, where it has any."""
    ranked = sorted(range(len(parts)), key=lambda index: abs(parts[index].score), reverse=True)
    chosen = set(ranked[:LARGEST])
    drawn = [part for index, part in enumerate(parts) if index in chosen]
    leftover = [part for index, part in enumerate(parts) if index not in chosen]
    left_out = 0 if cut is None else cut.below + cut.unlisted
    if len(leftover) == 1 and left_out == 0:
        return list(parts), None
    if not leftover and left_out == 0:
        return drawn, None
    values = [part.score for part in leftover]
    if cut is not None:
        values.extend(
            [
                cut.below_burdens,
                cut.below_credits,
                cut.unlisted_burdens,
                cut.unlisted_credits,
            ]
        )
    burdens = sum(part.score for part in leftover if part.score > 0)
    credits = sum(part.score for part in leftover if part.score < 0)
    if cut is not None:
        burdens += cut.below_burdens + cut.unlisted_burdens
        credits += cut.below_credits + cut.unlisted_credits
    rest = _Rest(
        value=sum(values),
        count=len(leftover) + left_out,
        burdens=burdens,
        credits=credits,
    )
    return drawn, rest


def _share_of(score: float, base: float, withheld: bool, language: Language) -> str:
    """A score's share of its base, empty where shares are withheld."""
    if withheld:
        return ""
    return printed_share(score / base, language)


def _axis_word(by: Decomposition, language: Language) -> str:
    """The name of a decomposition's axis."""
    match by:
        case "stage":
            return said("panel_by_stage", language)
        case "process":
            return said("panel_by_process", language)
        case "flow":
            return said("panel_by_flow", language)
        case "path":
            return said("panel_along_supply_chain", language)
        case _:
            assert_never(by)


def _axis_noun(by: Decomposition, language: Language) -> str:
    """The noun the rest of a decomposition counts by its axis."""
    match by:
        case "stage":
            return said("rest_life_cycle_stages", language)
        case "process":
            return said("rest_processes", language)
        case "flow":
            return said("rest_elementary_flows", language)
        case "path":
            raise Invalid("a contribution by path holds no rest of parts")
        case _:
            assert_never(by)


def _avoided_bar_label(entry: AvoidedPart, language: Language) -> str:
    """An avoided product as a separate bar names it: its name, its location and who takes it."""
    taken = said("taken_by", language, process=entry.taken_by_name)
    return f"{located(entry.name, entry.location)}, {taken}"


def contribution_body(
    title: str,
    per: str,
    result: ContributionResult,
    behind: Sequence[PinBehind],
    language: Language,
) -> Body:
    """What a panel draws of a contribution: its title, facts, headline, warnings, chart, rows
    and notes."""
    case = result.variant if result.variant is not None else said("base_case", language)
    facts = [per, case, method_line(result.method), result.database.name]
    headline = Figure(
        printed=printed_number(result.total.value, DIGITS, language),
        unit=result.total.unit,
    )
    warnings = caveat_warnings(
        [result.method], column_labels([result.method]), False
    ) + warnings_of(
        result.credit_loops,
        result.linked_credit_loops,
        result.credit_inside,
        behind,
        language,
    )
    unit = result.method.unit
    axis = _axis_word(result.by, language)
    if result.by == "path":
        root = rows_of(result.root, result.by)
        nodes = root.walk()
        base = result.total.value
        withheld = shares_withheld([node.score for node in nodes], base)
        rows = [
            PanelRow(
                key=f"n{index}",
                label=located(node.name, node.location),
                under="",
                printed=printed_number(node.score, DIGITS, language),
                unit=unit,
                share=_share_of(node.score, base, withheld, language),
                level=node.level,
                separate=False,
            )
            for index, node in enumerate(nodes, start=1)
        ]
        notes = [said("tree_deeper", language)] if result.truncated else []
        notes.extend(_input_note(result.method, language))
        return Body(
            title=title,
            facts=facts,
            headline=headline,
            warnings=warnings,
            charts=[],
            words=report_words(language),
            rows_heading=axis,
            rows=rows,
            notes=notes,
        )
    parts = _contribution_parts(result, language)
    drawn, rest = _chart_parts(parts, result.cut)
    avoided = result.avoided_products if result.avoided_products is not None else []
    if avoided:
        if result.without_avoided is None:
            raise Invalid("a contribution with avoided products states no total without them")
        base = result.without_avoided.value
        withheld = True
        chart_total = printed_number(base, DIGITS, language)
        words = report_words(language).model_copy(
            update={"total": said("without_avoided_products", language)}
        )
    else:
        base = result.total.value
        scores = [part.score for part in parts]
        if rest is not None:
            scores.append(rest.value)
        withheld = shares_withheld(scores, base)
        chart_total = ""
        words = report_words(language)
    row_keys = distinct_keys(
        [*(part.key for part in parts), *(row_key(entry.name) for entry in avoided)]
    )
    part_rows = [
        PanelRow(
            key=part.key,
            label=part.label,
            under="",
            printed=printed_number(part.score, DIGITS, language),
            unit=unit,
            share=_share_of(part.score, base, withheld, language),
            level=0,
            separate=False,
        )
        for part in parts
    ]
    avoided_rows = [
        PanelRow(
            key=row_keys[len(parts) + index],
            label=located(entry.name, entry.location),
            under=said("taken_by", language, process=entry.taken_by_name),
            printed=printed_number(entry.score, DIGITS, language),
            unit=unit,
            share="",
            level=0,
            separate=True,
        )
        for index, entry in enumerate(avoided)
    ]
    drawn_rows = [
        BarRow(
            key=part.key,
            label=part.label,
            value=part.score,
            printed=printed_number(part.score, DIGITS, language),
            share=_share_of(part.score, base, withheld, language),
        )
        for part in drawn
    ]
    if rest is not None:
        rest_keys = distinct_keys([*(row.key for row in drawn_rows), "rest"])
        drawn_rows.append(
            BarRow(
                key=rest_keys[-1],
                label=said("rest", language),
                value=rest.value,
                printed=printed_number(rest.value, DIGITS, language),
                share=_share_of(rest.value, base, withheld, language),
            )
        )
    separate_rows = [
        BarRow(
            key=row_keys[len(parts) + index],
            label=_avoided_bar_label(entry, language),
            value=entry.score,
            printed=printed_number(entry.score, DIGITS, language),
            share="",
        )
        for index, entry in enumerate(avoided)
    ]
    charts: list[BarsChart | DistributionChart] = []
    if drawn_rows or separate_rows:
        heading = f"{axis} ({unit})"
        charts.append(
            BarsChart(
                panels=[
                    bar_panel(
                        heading=heading,
                        rows=drawn_rows,
                        separate=separate_rows,
                        language=language,
                    )
                ],
                total=chart_total,
                ring=None,
            )
        )
    notes: list[str] = []
    notes.extend(_input_note(result.method, language))
    if rest is not None and rest.burdens > 0 and rest.credits < 0:
        notes.append(
            said(
                "rest_parts",
                language,
                n=str(rest.count),
                parts=_axis_noun(result.by, language),
                burdens=rendered(rest.burdens, unit, DIGITS, language),
                credits=rendered(rest.credits, unit, DIGITS, language),
            )
        )
    return Body(
        title=title,
        facts=facts,
        headline=headline,
        warnings=warnings,
        charts=charts,
        words=words,
        rows_heading=axis,
        rows=[*part_rows, *avoided_rows],
        notes=notes,
    )


def _cell_number(cell: Cell) -> float | None:
    """A table cell as a number, and none where it holds none."""
    if cell is None or isinstance(cell, str):
        return None
    return float(cell)


def _base_source(sources: Sequence[HydratedSource]) -> HydratedSource:
    """The first source of role reference, the first source where none states it; Invalid for
    no source."""
    if not sources:
        raise Invalid("a comparison names no source")
    for source in sources:
        if source.role == "reference":
            return source
    return sources[0]


def _comparison_per(demands: Sequence[Sequence[DemandLine]], language: Language) -> str | None:
    """What every read source is per where all of them ask the same demand lines."""
    if not demands:
        return None
    first = list(demands[0])
    if not first:
        return None
    for lines in demands[1:]:
        if list(lines) != first:
            return None
    return per_line(first, language)


def _comparison_changes(
    value: Comparison, base_source: HydratedSource, base_row: TableRow | None
) -> bool:
    """Whether a change from the base is printed in any column of the comparison."""
    if base_source.state != "ok" or base_row is None:
        return False
    for index in range(len(value.table.columns)):
        if _cell_number(base_row.cells[index]) is None:
            continue
        for row in value.table.rows:
            if row.key != base_source.alias and _cell_number(row.cells[index]) is not None:
                return True
    return False


def comparison_body(
    value: Comparison,
    families: Sequence[str],
    language: Language,
    *,
    warnings: Sequence[str],
    demands: Sequence[Sequence[DemandLine]],
) -> Body:
    """What a panel draws of a comparison: its title, facts, charts and notes, with no headline or
    rows."""
    sources = value.sources
    base_source = _base_source(sources)
    rows_by_key = {row.key: row for row in value.table.rows}
    base_row = rows_by_key.get(base_source.alias)
    facts: list[str] = []
    if _comparison_changes(value, base_source, base_row):
        facts.append(said("comparison_against", language, label=base_source.label))
    per = _comparison_per(demands, language)
    if per is not None:
        facts.append(per)
    family_text = ", ".join(families)
    if family_text:
        facts.append(family_text)
    databases = ", ".join(
        dict.fromkeys(source.database.name for source in sources if source.database is not None)
    )
    if databases:
        facts.append(databases)
    notes = list(value.table.notes)
    for source in sources:
        if source.state == "ok":
            continue
        if source.reason is None:
            raise Invalid(
                f"the source {source.label!r} states no reason for the state {source.state!r}"
            )
        notes.append(
            said(
                "comparison_not_calculated",
                language,
                label=source.label,
                reason=source.reason,
            )
        )
    for source in sources:
        if source.state != "ok":
            continue
        row = rows_by_key[source.alias]
        for index, column in enumerate(value.table.columns):
            if _cell_number(row.cells[index]) is None:
                notes.append(
                    said(
                        "comparison_no_figure",
                        language,
                        label=source.label,
                        short_label=column.short_label,
                    )
                )
    charts: list[BarsChart | DistributionChart] = []
    for index, column in enumerate(value.table.columns):
        unit = "" if column.unit is None else column.unit
        base_number = None if base_row is None else _cell_number(base_row.cells[index])
        bar_rows: list[BarRow] = []
        for row in value.table.rows:
            number = _cell_number(row.cells[index])
            if number is None:
                continue
            share = ""
            if row.key != base_source.alias and base_number is not None:
                share = printed_change(number, base_number, unit, DIGITS, language)
            bar_rows.append(
                BarRow(
                    key=row.key,
                    label=row.label,
                    value=number,
                    printed=printed_number(number, DIGITS, language),
                    share=share,
                )
            )
        if not bar_rows:
            continue
        heading = (
            column.short_label if column.unit is None else f"{column.short_label} ({column.unit})"
        )
        panel = bar_panel(
            heading=heading,
            rows=bar_rows,
            separate=[],
            language=language,
        )
        charts.append(BarsChart(panels=[panel], total="", ring=None))
    return Body(
        title=said("comparison_title", language, n=str(len(sources))),
        facts=facts,
        headline=None,
        warnings=list(warnings),
        charts=charts,
        words=report_words(language),
        rows_heading="",
        rows=[],
        notes=notes,
    )


def _inventory_under(item: InventoryRow) -> str:
    """A flow's compartment, sub-compartment and source code, those it states, joined by dots."""
    parts = [item.compartment]
    if item.sub_compartment is not None:
        parts.append(item.sub_compartment)
    if item.source is not None:
        parts.append(item.source.code)
    return " \u00b7 ".join(parts)


def _inventory_scope(listed: Listed, language: Language) -> str:
    """What an inventory page lists: every flow or what narrows it."""
    parts: list[str] = []
    if listed.side == "input":
        parts.append(said("inventory_inputs", language))
    elif listed.side == "output":
        parts.append(said("inventory_outputs", language))
    if listed.compartment is not None:
        parts.append(listed.compartment)
    if listed.query is not None:
        parts.append(said("inventory_named", language, query=listed.query))
    if not parts:
        return said("inventory_every", language)
    return ", ".join(parts)


def _inventory_order_word(order: InventoryOrder, language: Language) -> str:
    """The words naming an inventory page's order."""
    match order:
        case "compartment":
            return said("inventory_by_compartment", language)
        case "amount":
            return said("inventory_largest_first", language)
        case _:
            assert_never(order)


def inventory_body(
    title: str,
    per: str,
    database: str,
    items: Sequence[InventoryRow],
    listed: Listed,
    warnings: Sequence[str],
    language: Language,
) -> Body:
    """What a panel draws of an inventory page: its title, facts, warnings, flow rows and any
    note."""
    case = listed.variant if listed.variant is not None else said("base_case", language)
    facts = [
        per,
        case,
        _inventory_scope(listed, language),
        _inventory_order_word(listed.order, language),
    ]
    if listed.more:
        facts.append(said("inventory_more", language))
    facts.append(database)
    notes: list[str] = []
    if not items:
        narrowed = (
            listed.side is not None or listed.compartment is not None or listed.query is not None
        )
        if narrowed:
            notes.append(said("inventory_empty_narrowed", language))
        else:
            notes.append(said("inventory_empty", language))
    keys = distinct_keys([row_key(item.flow.id) for item in items])
    rows = [
        PanelRow(
            key=key,
            label=item.name,
            under=_inventory_under(item),
            printed=printed_number(item.amount, DIGITS, language),
            unit=item.unit,
            share="",
            level=0,
            separate=False,
        )
        for key, item in zip(keys, items, strict=True)
    ]
    return Body(
        title=title,
        facts=facts,
        headline=None,
        warnings=list(warnings),
        charts=[],
        words=report_words(language),
        rows_heading="",
        rows=rows,
        notes=notes,
    )
