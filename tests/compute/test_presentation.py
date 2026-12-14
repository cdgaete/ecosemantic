from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence

import pytest

from ecosemantic.compute.narrative import verify_narrative
from ecosemantic.compute.presentation import (
    about_of,
    body_parts,
    caption_of,
    prose_runs,
    report_figures,
    report_methods,
    sections_of,
)
from ecosemantic.compute.reports import (
    FigureRun,
    HydratedBlock,
    HydratedNarrative,
    HydratedSource,
    NarrativeCheck,
    PlaceholderPart,
    ReportMethod,
    SectionItem,
    TextPart,
    comparison_table,
    contribution_table,
    evaluate_gate,
    sensitivity_table,
    source_table,
    table_values,
    unavailable_table,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import ForegroundRef
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    ContributionView,
    GateBlock,
    NamedGroup,
    NarrativeBlock,
    ReportBlock,
    ReportDocument,
    RollupBlock,
    RollupGrouping,
    SensitivityBlock,
    SensitivityMode,
    SourceRef,
    SourceTableBlock,
)
from ecosemantic.ports.types import TreeNode
from tests.compute.test_reports import (
    FIXTURE_DATABASE,
    GWP,
    GWP_FULL,
    HASH,
    WATER,
    category,
    hotspot,
    no_cut,
    run_of,
    score,
    source,
)

ECOINVENT = FIXTURE_DATABASE.model_copy(update={"name": "ecoinvent-3.13-cutoff"})
METHODS = {GWP.id: GWP, WATER.id: WATER}
RUN = uuid.UUID(int=11)


def source_ref(alias: str) -> SourceRef:
    return SourceRef(
        alias=alias,
        product_system_id=uuid.uuid5(uuid.NAMESPACE_DNS, alias),
        content_hash=HASH,
    )


def document_of(groups: list[NamedGroup], aliases: Sequence[str] = ("base",)) -> ReportDocument:
    return ReportDocument(
        id=uuid.UUID(int=3),
        title="Study",
        sources=[source_ref(alias) for alias in aliases],
        groups=groups,
    )


def report_of(blocks: Sequence[ReportBlock], aliases: Sequence[str] = ("base",)) -> ReportDocument:
    return document_of(
        [NamedGroup(id="findings", title="Findings", blocks=list(blocks))], aliases=aliases
    )


def prose(block_id: str = "read", title: str = "") -> HydratedNarrative:
    return HydratedNarrative(
        kind="narrative",
        id=block_id,
        title=title,
        check=NarrativeCheck(
            rendered=None,
            terms={},
            missing=[],
            bare_numbers=[],
            claim_errors=[],
            staleness="none",
            moved=[],
            moved_sources=[],
            open_points=[],
        ),
        parts=[TextPart(text="It scores 4.2 kg CO2-Eq.")],
        moved=[],
    )


def by_process(parts: Sequence[float], method: Method = GWP) -> ContributionResult:
    """One decomposition of the total over a foreground process each, in the order given."""
    total = sum(parts)
    return ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=method,
        total=score(total, method),
        credit_loops=[],
        processes=[
            hotspot(ForegroundRef(code=f"process {index}"), part, part / total)
            for index, part in enumerate(parts, start=1)
        ],
        cut=no_cut(),
    )


def item_of(
    block: ReportBlock,
    hydrated: HydratedBlock,
    aliases: Sequence[str] = ("base",),
    sources: Mapping[str, HydratedSource] | None = None,
    methods: Mapping[str, Method] | None = None,
) -> SectionItem:
    """The one item a report holding this block in its only group numbers."""
    document = report_of([block], aliases=aliases)
    held = {alias: source(alias) for alias in aliases} if sources is None else sources
    [section] = sections_of(
        document, {block.id: hydrated}, held, METHODS if methods is None else methods
    )
    [item] = section.items
    return item


def test_figures_and_tables_are_numbered_within_their_section() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    comparison = ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id])
    written = NarrativeBlock(id="read", body="It scores 4.2 kg CO2-Eq.")
    gate = GateBlock(id="gate", checks=["source_states"])
    sources = [source("base")]
    blocks: dict[str, HydratedBlock] = {
        "sources": source_table(SourceTableBlock(id="sources"), sources),
        "checks": evaluate_gate(GateBlock(id="checks", checks=["source_states"]), sources, [], []),
        "read": prose(),
        "parts": contribution_table(block, source("base"), by_process([2.0, 1.5, 0.5]), GWP),
        "scores": comparison_table(
            comparison, {"base": source("base")}, {"base": {GWP.id: score(4.0)}}, METHODS
        ),
        "gate": evaluate_gate(gate, sources, [], []),
    }
    document = document_of(
        [
            NamedGroup(id="sources", title="Sources", blocks=[SourceTableBlock(id="sources")]),
            NamedGroup(
                id="checks",
                title="Checks",
                blocks=[GateBlock(id="checks", checks=["source_states"])],
            ),
            NamedGroup(id="findings", title="Findings", blocks=[written, block, comparison, gate]),
        ]
    )
    sections = sections_of(document, blocks, {"base": source("base")}, METHODS)
    assert [(section.number, section.id, section.title) for section in sections] == [
        ("1", "sources", "Sources"),
        ("2", "checks", "Checks"),
        ("3", "findings", "Findings"),
    ]
    assert [(item.number, item.label) for item in sections[0].items] == [("1.1", "table")]
    assert [(item.number, item.label) for item in sections[1].items] == [(None, None)]
    assert [(item.number, item.label) for item in sections[2].items] == [
        (None, None),
        ("3.1", "figure"),
        ("3.2", "table"),
        (None, None),
    ]


def test_a_table_of_one_row_draws_no_chart() -> None:
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="chart"
    )
    table = contribution_table(block, source("base"), by_process([4.0]), GWP)
    item = item_of(block, table)
    assert (item.chart, item.table, item.label) == (None, True, "table")


def test_a_monte_carlo_spread_of_one_row_draws_its_interval() -> None:
    block = SensitivityBlock(id="spread", alias="base", mode="monte_carlo", run_id=RUN)
    table = sensitivity_table(block, source("base"), run_of([category(GWP, 4.2)], [GWP]))
    item = item_of(block, table)
    assert (item.chart, item.table, item.label) == ("interval", False, "figure")


def test_a_block_that_answers_nothing_draws_neither() -> None:
    block = SensitivityBlock(id="spread", alias="base", mode="tornado")
    table = unavailable_table(
        block,
        "not_available",
        "a tornado study is a calculation the calculation port does not offer",
    )
    item = item_of(block, table)
    assert (item.chart, item.table, item.label, item.number) == (None, False, None, None)


def test_a_block_shown_as_both_draws_a_chart_and_its_table() -> None:
    block = ComparisonBlock(id="scores", aliases=["a", "b"], method_ids=[GWP.id], show_as="both")
    sources = {"a": source("a"), "b": source("b")}
    scores = {"a": {GWP.id: score(4.0)}, "b": {GWP.id: score(2.0)}}
    item = item_of(block, comparison_table(block, sources, scores, METHODS), aliases=["a", "b"])
    assert (item.chart, item.table, item.label) == ("bars", True, "figure")


def test_a_contribution_by_path_draws_its_table() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="path")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        root=TreeNode(name="widget", location=None, score=4.0, fraction=1.0, level=0),
    )
    table = contribution_table(block, source("base"), result, GWP)
    item = item_of(block, table)
    assert (item.chart, item.table, item.label) == (None, True, "table")


def test_a_caption_names_the_indicator_the_source_and_the_axis() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="stage")
    assert (
        caption_of(block, {"base": source("base")}, METHODS)
        == "Climate change: fossil, GWP100 of base, by life-cycle stage"
    )
    titled = block.model_copy(update={"title": "Where the impact comes from"})
    assert caption_of(titled, {"base": source("base")}, METHODS) == "Where the impact comes from"


@pytest.mark.parametrize(
    ("by", "word"),
    [
        ("source", "source"),
        ("role", "role"),
        ("stage", "life-cycle stage"),
        ("direct_vs_upstream", "direct and upstream parts"),
    ],
)
def test_a_caption_of_a_roll_up_names_its_axis(by: RollupGrouping, word: str) -> None:
    block = RollupBlock(id="roll", aliases=["base"], method_id=GWP.id, by=by)
    assert (
        caption_of(block, {"base": source("base")}, METHODS)
        == f"Climate change: fossil, GWP100 by {word}"
    )


@pytest.mark.parametrize(
    ("by", "word"),
    [
        ("process", "process"),
        ("path", "supply path"),
        ("flow", "elementary flow"),
        ("stage", "life-cycle stage"),
        ("sankey", "flow diagram"),
    ],
)
def test_a_caption_of_a_contribution_names_its_axis(by: ContributionView, word: str) -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by=by)
    assert (
        caption_of(block, {"base": source("base")}, METHODS)
        == f"Climate change: fossil, GWP100 of base, by {word}"
    )


def test_a_caption_of_a_comparison_names_the_scores_it_states() -> None:
    block = ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id])
    assert caption_of(block, {"base": source("base")}, METHODS) == "Scores of each source"


def test_a_caption_of_a_difference_names_the_other_against_the_base() -> None:
    block = AttributionBlock(id="gap", base_alias="base", other_alias="other", method_id=GWP.id)
    sources = {"base": source("base"), "other": source("other", label="PPA solar 60%")}
    assert (
        caption_of(block, sources, METHODS)
        == "Climate change: fossil, GWP100: PPA solar 60% against base"
    )


@pytest.mark.parametrize(
    ("mode", "run_id", "caption"),
    [
        ("monte_carlo", RUN, "Monte Carlo spread of base"),
        ("tornado", None, "Tornado of base"),
        ("curve", None, "Curve of base"),
        ("breakeven", None, "Breakeven point of base"),
    ],
)
def test_a_caption_of_a_study_names_its_mode(
    mode: SensitivityMode, run_id: uuid.UUID | None, caption: str
) -> None:
    block = SensitivityBlock(id="spread", alias="base", mode=mode, run_id=run_id)
    assert caption_of(block, {"base": source("base")}, METHODS) == caption


def test_a_caption_of_a_source_table_a_gate_and_prose() -> None:
    held = {"base": source("base")}
    assert caption_of(SourceTableBlock(id="sources"), held, METHODS) == "Sources"
    assert (
        caption_of(GateBlock(id="gate", checks=["source_states"]), held, METHODS)
        == "Consistency check"
    )
    assert (
        caption_of(NarrativeBlock(id="read", body="It scores 4.2 kg CO2-Eq."), held, METHODS) == ""
    )


def test_a_caption_names_the_method_id_where_the_databases_hold_none() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id="m_0123456789", by="process")
    assert caption_of(block, {"base": source("base")}, {}) == "m_0123456789 of base, by process"


def test_a_footnote_names_the_total_the_method_and_the_database() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    table = contribution_table(block, source("base", database=ECOINVENT), by_process([4.9657]), GWP)
    item = item_of(block, table, sources={"base": source("base", database=ECOINVENT)})
    assert item.footnote == (
        "Total 4.97 kg CO2-Eq · IPCC 2021 > climate change: fossil > global warming potential "
        "(GWP100) · ecoinvent-3.13-cutoff"
    )


def test_a_footnote_of_a_block_that_names_nothing_is_none() -> None:
    block = NarrativeBlock(id="read", body="It scores 4.2 kg CO2-Eq.")
    item = item_of(block, prose(), sources={"base": source("base")})
    assert (item.footnote, item.chart, item.table, item.label) == (None, None, False, None)


def test_the_about_line_names_databases_families_and_sources() -> None:
    aliases = [f"s{index}" for index in range(1, 12)]
    blocks = [
        ComparisonBlock(id="scores", aliases=[aliases[0]], method_ids=[GWP.id]),
        RollupBlock(id="roll", aliases=[aliases[1]], method_id=WATER.id, by="source"),
    ]
    document = report_of(blocks, aliases=aliases)
    sources = [source(alias, database=ECOINVENT) for alias in aliases]
    assert (
        about_of(document, sources, METHODS)
        == "ecoinvent-3.13-cutoff · IPCC 2021, EF v3.1 · 11 sources"
    )


def test_the_about_line_leaves_out_a_part_that_holds_nothing() -> None:
    document = report_of([SourceTableBlock(id="sources")])
    assert about_of(document, [source("base", database=None)], METHODS) == "1 source"


def test_the_about_line_of_a_report_holding_no_source_states_none() -> None:
    document = document_of([NamedGroup(id="findings", title="Findings")], aliases=())
    assert about_of(document, [], METHODS) == "0 sources"


def test_prose_runs_rejoin_into_the_rendered_text() -> None:
    block = ContributionBlock(id="clima", alias="base", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[
            hotspot(
                ForegroundRef(code="sen"),
                1.48568,
                0.37142,
                name="Suministro eléctrico",
                location=None,
            ),
            hotspot(
                ForegroundRef(code="mine"),
                1.3592,
                0.3398,
                name="Extracción minera",
                location=None,
            ),
        ],
        cut=no_cut(),
    )
    held = source("base")
    table = contribution_table(block, held, result, GWP)
    narrative = NarrativeBlock(
        id="read",
        body="Two stages make {{sum(share:clima:sen,share:clima:mine)}} of the score.",
    )
    values = table_values(table)
    runs = prose_runs(
        narrative,
        values,
        {"clima": block},
        {"clima": table},
        {"base": held},
        METHODS,
        {"clima": caption_of(block, {"base": held}, METHODS)},
    )
    assert runs is not None
    assert [run.kind for run in runs] == ["text", "figure", "text"]
    check = verify_narrative(narrative, values, {"base": HASH})
    assert "".join(run.text for run in runs) == check.rendered
    assert check.rendered == "Two stages make 71.1% of the score."
    figure = runs[1]
    assert isinstance(figure, FigureRun)
    assert figure.text == "71.1%"
    assert figure.term == "sum(share:clima:sen,share:clima:mine)"
    assert figure.derivation == (
        "sum of share of Suministro eléctrico 37.1% and share of Extracción minera 34.0%"
    )
    assert [
        (cite.block_id, cite.alias, cite.content_hash, cite.short_hash, cite.printed, cite.label)
        for cite in figure.cites
    ] == [
        ("clima", "base", HASH, held.short_hash, "37.1%", "share of Suministro eléctrico"),
        ("clima", "base", HASH, held.short_hash, "34.0%", "share of Extracción minera"),
    ]


def test_a_score_cite_names_its_source_and_indicator() -> None:
    block = ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id])
    held = source("base")
    table = comparison_table(block, {"base": held}, {"base": {GWP.id: score(4.158)}}, METHODS)
    narrative = NarrativeBlock(id="read", body=f"{{{{score:base:{GWP.id}}}}}")
    runs = prose_runs(
        narrative,
        table_values(table),
        {"scores": block},
        {"scores": table},
        {"base": held},
        METHODS,
        {"scores": caption_of(block, {"base": held}, METHODS)},
    )
    assert runs is not None
    [figure] = runs
    assert isinstance(figure, FigureRun)
    [cite] = figure.cites
    assert (cite.label, cite.block_id, cite.alias, cite.content_hash, cite.short_hash) == (
        "base, Climate change: fossil, GWP100",
        None,
        "base",
        HASH,
        held.short_hash,
    )
    assert figure.text == "4.16 kg CO2-Eq"
    assert figure.derivation == "base, Climate change: fossil, GWP100 4.16 kg CO2-Eq"


def test_a_narrative_with_a_term_that_does_not_resolve_has_no_runs() -> None:
    narrative = NarrativeBlock(id="read", body="It scores {{score:base:m_0000000000}}.")
    runs = prose_runs(narrative, {}, {}, {}, {"base": source("base")}, METHODS, {})
    assert runs is None
    assert verify_narrative(narrative, {}, {"base": HASH}).rendered is None


def by_mining_and_power() -> ContributionResult:
    """One decomposition of a score of four over the two processes a body cites."""
    return ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[
            hotspot(ForegroundRef(code="mining"), 1.36, 0.34, name="Mining", location=None),
            hotspot(ForegroundRef(code="power"), 1.44, 0.36, name="Power", location=None),
        ],
        cut=no_cut(),
    )


def test_a_narrative_body_is_its_parts_joined() -> None:
    block = ContributionBlock(id="c", alias="base", method_id=GWP.id, by="process")
    table = contribution_table(block, source("base"), by_mining_and_power(), GWP)
    values = table_values(table)
    body = (
        "Mining is {{share:c:mining|2}} of {{total:c}}.\n"
        "Both {{sum(share:c:mining,share:c:power)}} {x}"
    )
    parts = body_parts(NarrativeBlock(id="read", body=body), values)
    assert [part.kind for part in parts] == [
        "text",
        "placeholder",
        "text",
        "placeholder",
        "text",
        "placeholder",
        "text",
    ]
    assert (
        "".join(part.text if isinstance(part, TextPart) else part.source for part in parts) == body
    )
    share, total, summed = (part for part in parts if isinstance(part, PlaceholderPart))
    assert (share.source, share.term, share.printed) == (
        "{{share:c:mining|2}}",
        "share:c:mining",
        "34%",
    )
    assert (total.source, total.term, total.printed) == (
        "{{total:c}}",
        "total:c",
        "4.00 kg CO2-Eq",
    )
    assert (summed.source, summed.term, summed.printed) == (
        "{{sum(share:c:mining,share:c:power)}}",
        "sum(share:c:mining,share:c:power)",
        "70.0%",
    )
    [stray] = body_parts(NarrativeBlock(id="read", body="{{share:c:nowhere}}"), values)
    assert isinstance(stray, PlaceholderPart)
    assert (stray.source, stray.term, stray.printed) == (
        "{{share:c:nowhere}}",
        "share:c:nowhere",
        None,
    )


def test_every_figure_carries_the_placeholder_that_cites_it() -> None:
    block = ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id])
    held = source("base")
    table = comparison_table(block, {"base": held}, {"base": {GWP.id: score(4.158)}}, METHODS)
    values = table_values(table)
    figures = report_figures(
        values,
        {"scores": block},
        {"scores": table},
        {"base": held},
        METHODS,
        {"scores": caption_of(block, {"base": held}, METHODS)},
    )
    assert [figure.key for figure in figures] == list(values)
    assert [figure.placeholder for figure in figures] == ["{{" + key + "}}" for key in values]


def test_each_method_a_block_names_carries_its_short_label() -> None:
    document = report_of(
        [
            ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id]),
            ContributionBlock(id="parts", alias="base", method_id="m_0123456789", by="process"),
        ]
    )
    assert report_methods(document, METHODS) == [
        ReportMethod(
            id=GWP.id,
            short_label="Climate change: fossil, GWP100",
            label=GWP_FULL,
            unit="kg CO2-Eq",
            family="IPCC 2021",
        ),
        ReportMethod(
            id="m_0123456789",
            short_label="m_0123456789",
            label="m_0123456789",
            unit=None,
            family=None,
        ),
    ]
