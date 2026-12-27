"""What a chat's panel draws of a calculation: its title, its facts, its figure, its warnings,
its charts, its rows and its notes, every number and word printed."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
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
from ecosemantic.compute.headline import product_amount
from ecosemantic.compute.labels import (
    column_labels,
    distinct_keys,
    explained_stages,
    row_key,
    short_label,
    stage_key,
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
from ecosemantic.model.refs import ElementaryFlowRef, ForegroundRef, LinkedProcessRef
from ecosemantic.ports.reports import Language
from ecosemantic.ports.types import (
    HISTOGRAM_BINS,
    AvoidedPart,
    Cut,
    Decomposition,
    FlowHotspot,
    Hotspot,
    InventoryOrder,
    InventoryRow,
    LinkedLoop,
    MonteCarloCategory,
    MonteCarloResult,
    Score,
    TreeNode,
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
    words, rows and notes. `rows_line` says how the rows are read, before the first of them, and
    is empty where each stands for itself."""

    title: str
    facts: list[str]
    headline: Figure | None
    warnings: list[str]
    charts: list[BarsChart | DistributionChart]
    words: ReportWords
    rows_heading: str
    rows_line: str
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


def _method_fact(methods: Sequence[Method], language: Language) -> str:
    """What a panel says of the methods a result is read under: the one's family and label, or
    the families of several."""
    if len(methods) == 1:
        label = short_label(methods[0])
        family = methods[0].impact_method
        said_of = label if label.startswith(family) else f"{family} {label}"
    else:
        said_of = ", ".join(dict.fromkeys(method.impact_method for method in methods))
    return said("panel_method", language, method=said_of)


def _database_fact(names: Iterable[str], language: Language) -> str:
    """What a panel says of the databases a result stands on."""
    return said("panel_database", language, database=", ".join(dict.fromkeys(names)))


def _scored_heading(heading: str, unit: str, bars: Sequence[BarRow], language: Language) -> str:
    """The heading of a chart of parts: its axis, its unit and, where the bars print shares, what
    they are shares of."""
    if any(bar.share for bar in bars):
        return f"{heading} ({unit}, {said('panel_share_of_total', language)})"
    return f"{heading} ({unit})"


def with_places(result: ContributionResult, places: Mapping[str, str]) -> ContributionResult:
    """The result with each process at the name its database gives its location in place of the
    code. A code the database does not name stays, and so does one whose place the process's own
    name says already."""

    def worded(name: str, code: str | None) -> str | None:
        place = None if code is None else places.get(code)
        if place is None:
            return code
        place = place.removesuffix(" (the)")
        return code if place in name else place

    def node_of(node: TreeNode) -> TreeNode:
        children = [node_of(child) for child in node.children]
        if node.kind != "process":
            return node.model_copy(update={"children": children})
        location = worded(node.name, node.location)
        return node.model_copy(update={"location": location, "children": children})

    def rows[T: Hotspot | AvoidedPart](held: list[T] | None) -> list[T] | None:
        if held is None:
            return None
        return [one.model_copy(update={"location": worded(one.name, one.location)}) for one in held]

    return result.model_copy(
        update={
            "root": None if result.root is None else node_of(result.root),
            "processes": rows(result.processes),
            "avoided_products": rows(result.avoided_products),
        }
    )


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
        _method_fact(methods, language),
        _database_fact([result.database.name], language),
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
        rows_line="",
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
            staged = rows_of(result.stages, result.by)
            labels = explained_stages([item.stage for item in staged], language)
            raw = [
                _Part(stage_key(item.stage), label, item.score)
                for item, label in zip(staged, labels, strict=True)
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


def _cut_out(cut: Cut) -> _Rest | None:
    """What a cut leaves out of a list's parts, and none where it leaves out nothing."""
    count = cut.below + cut.unlisted
    if count == 0:
        return None
    burdens = cut.below_burdens + cut.unlisted_burdens
    credits = cut.below_credits + cut.unlisted_credits
    return _Rest(value=burdens + credits, count=count, burdens=burdens, credits=credits)


def _chart_parts(parts: Sequence[_Part], out: _Rest | None) -> tuple[list[_Part], _Rest | None]:
    """The parts a contribution chart draws, the largest in the order given, and the rest of
    them, with what the list left out, where there is any."""
    ranked = sorted(range(len(parts)), key=lambda index: abs(parts[index].score), reverse=True)
    chosen = set(ranked[:LARGEST])
    drawn = [part for index, part in enumerate(parts) if index in chosen]
    leftover = [part.score for index, part in enumerate(parts) if index not in chosen]
    if out is None:
        if len(leftover) == 1:
            return list(parts), None
        if not leftover:
            return drawn, None
        out = _Rest(value=0.0, count=0, burdens=0.0, credits=0.0)
    rest = _Rest(
        value=sum(leftover) + out.value,
        count=len(leftover) + out.count,
        burdens=sum(score for score in leftover if score > 0) + out.burdens,
        credits=sum(score for score in leftover if score < 0) + out.credits,
    )
    return drawn, rest


def _chain_parts(root: TreeNode) -> tuple[list[_Part], _Rest | None]:
    """What the steps of a supply chain take in and emit, largest first, each supplier once over
    every step that takes it, and the branches the tree folds under those steps: together they
    are the whole chain. The model's own processes, a linked system's among them, are the steps
    and are opened; one the tree stops at stands for all that is under it."""
    parts: dict[str, _Part] = {}
    folded: list[float] = []

    def read(node: TreeNode) -> None:
        if isinstance(node.ref, ForegroundRef | LinkedProcessRef) and node.children:
            for child in node.children:
                read(child)
            return
        if node.kind == "remainder":
            folded.append(node.score)
            return
        match node.ref:
            case ElementaryFlowRef():
                key = row_key(node.ref.id)
            case None:
                key = row_key(node.name)
            case _:
                key = process_key(node.ref)
        held = parts.get(key)
        score = node.score if held is None else held.score + node.score
        parts[key] = _Part(key=key, label=located(node.name, node.location), score=score)

    read(root)
    ranked = sorted(parts.values(), key=lambda part: abs(part.score), reverse=True)
    if not folded:
        return ranked, None
    return ranked, _Rest(
        value=sum(folded),
        count=len(folded),
        burdens=sum(score for score in folded if score > 0),
        credits=sum(score for score in folded if score < 0),
    )


def _part_bars(
    drawn: Sequence[_Part], rest: _Rest | None, base: float, withheld: bool, language: Language
) -> list[BarRow]:
    """The bars of a decomposition's drawn parts, and of the rest after them where there is any."""
    rows = [
        BarRow(
            key=part.key,
            label=part.label,
            value=part.score,
            printed=printed_number(part.score, DIGITS, language),
            share=_share_of(part.score, base, withheld, language),
        )
        for part in drawn
    ]
    if rest is None:
        return rows
    keys = distinct_keys([*(row.key for row in rows), "rest"])
    rows.append(
        BarRow(
            key=keys[-1],
            label=said("rest", language),
            value=rest.value,
            printed=printed_number(rest.value, DIGITS, language),
            share=_share_of(rest.value, base, withheld, language),
        )
    )
    return rows


def _chain_charts(
    root: TreeNode, base: float, unit: str, language: Language
) -> list[BarsChart | DistributionChart]:
    """The chart a supply chain opens on, what its steps take in and emit adding up to its total,
    and none for a chain with no step to open."""
    parts, folded = _chain_parts(root)
    if not parts or (folded is None and len(parts) == 1):
        return []
    drawn, rest = _chart_parts(parts, folded)
    scores = [part.score for part in parts] + ([] if folded is None else [folded.value])
    rows = _part_bars(drawn, rest, base, shares_withheld(scores, base), language)
    heading = _scored_heading(said("panel_comes_from", language), unit, rows, language)
    panel = bar_panel(heading=heading, rows=rows, separate=[], language=language)
    return [BarsChart(panels=[panel], total="", ring=None)]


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
    facts = [
        per,
        case,
        _method_fact([result.method], language),
        _database_fact([result.database.name], language),
    ]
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
        lines = [said("panel_rows_nest", language)] if any(row.level for row in rows) else []
        if result.truncated:
            lines.append(said("tree_deeper", language))
        return Body(
            title=title,
            facts=facts,
            headline=headline,
            warnings=warnings,
            charts=_chain_charts(root, base, unit, language),
            words=report_words(language),
            rows_heading=axis,
            rows_line=" ".join(lines),
            rows=rows,
            notes=_input_note(result.method, language),
        )
    parts = _contribution_parts(result, language)
    left_out = None if result.cut is None else _cut_out(result.cut)
    drawn, rest = _chart_parts(parts, left_out)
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
    drawn_rows = _part_bars(drawn, rest, base, withheld, language)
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
        heading = _scored_heading(axis, unit, drawn_rows, language)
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
        rows_line="",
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
        facts.append(said("panel_method", language, method=family_text))
    databases = [source.database.name for source in sources if source.database is not None]
    if databases:
        facts.append(_database_fact(databases, language))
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
        rows_line="",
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
    facts.append(_database_fact([database], language))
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
        rows_line="",
        rows=rows,
        notes=notes,
    )
