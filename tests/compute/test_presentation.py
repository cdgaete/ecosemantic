from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import get_args

import pytest
from pydantic import ValidationError

from ecosemantic.compute.labels import row_key
from ecosemantic.compute.narrative import verify_narrative
from ecosemantic.compute.presentation import (
    DRAFT_CHECK_FAILS,
    DRAFT_INCOMPLETE,
    GAP_LINES,
    GATE_FAILS,
    about_of,
    body_parts,
    caption_of,
    charted,
    draft_of,
    opening_of,
    prose_runs,
    report_figures,
    report_methods,
    sections_of,
)
from ecosemantic.compute.reports import (
    BlockCause,
    CitedText,
    Draft,
    DraftLine,
    FigureRun,
    HydratedBlock,
    HydratedNarrative,
    HydratedSource,
    HydratedTable,
    MissingValue,
    NarrativeCheck,
    PlaceholderPart,
    PlaceholderValue,
    ReportMethod,
    SectionItem,
    TableColumn,
    TableLayout,
    TableRow,
    TextPart,
    TextRun,
    comparison_table,
    evaluate_gate,
    reading_of,
    report_check,
    sensitivity_table,
    source_table,
    table_layout,
    table_values,
    unavailable_table,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stage_matrix import matrix_table
from ecosemantic.compute.titles import title_of
from ecosemantic.compute.words import said
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import ForegroundRef
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    ContributionView,
    GateBlock,
    Language,
    NamedGroup,
    NarrativeBlock,
    ReportBlock,
    ReportDocument,
    RollupBlock,
    RollupGrouping,
    SensitivityBlock,
    SensitivityMode,
    ShowAs,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
)
from ecosemantic.ports.types import TreeNode
from tests.compute.test_reports import (
    FIXTURE_DATABASE,
    GWP,
    GWP_FULL,
    HASH,
    WATER,
    _legacy_split,
    attribution_table,
    category,
    contribution_table,
    hotspot,
    no_cut,
    rollup_table,
    run_of,
    score,
    source,
    stage_part,
    staged,
    titles_of,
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


def document_of(
    groups: list[NamedGroup],
    aliases: Sequence[str] = ("base",),
    settings: LookSettings | None = None,
) -> ReportDocument:
    return ReportDocument(
        id=uuid.UUID(int=3),
        title="Study",
        sources=[source_ref(alias) for alias in aliases],
        groups=groups,
        settings=LookSettings() if settings is None else settings,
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
        prompt="",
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


def drawn_prose(block_id: str = "read") -> HydratedNarrative:
    """A narrative whose every term resolved, so it draws its prose."""
    return HydratedNarrative(
        kind="narrative",
        id=block_id,
        title="",
        prompt="",
        check=NarrativeCheck(
            rendered="It scores 4.2 kg CO2-Eq.",
            terms={},
            missing=[],
            causes=[],
            bare_numbers=[],
            claim_errors=[],
            staleness="none",
            moved=[],
            moved_sources=[],
            open_points=[],
        ),
        runs=[TextRun(text="It scores 4.2 kg CO2-Eq.")],
        parts=[TextPart(text="It scores 4.2 kg CO2-Eq.")],
        moved=[],
    )


def missing_prose(block_id: str = "read") -> HydratedNarrative:
    """A narrative holding a term the report answers no figure for, so it draws no prose."""
    return HydratedNarrative(
        kind="narrative",
        id=block_id,
        title="",
        prompt="",
        check=NarrativeCheck(
            rendered=None,
            terms={},
            missing=["score:base:m_0000000000: the values hold no such figure"],
            causes=["figure_missing"],
            bare_numbers=[],
            claim_errors=[],
            staleness="none",
            moved=[],
            moved_sources=[],
            open_points=[],
        ),
        parts=[TextPart(text="It scores.")],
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
    if isinstance(hydrated, HydratedTable):
        hydrated = charted(block, hydrated, held, "en")
    [section] = sections_of(
        document,
        {block.id: hydrated},
        held,
        METHODS if methods is None else methods,
        "en",
        titles_of(document),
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
        "sources": source_table(SourceTableBlock(id="sources"), sources, "en"),
        "checks": evaluate_gate(
            GateBlock(id="checks", checks=["source_states"]), sources, [], [], "en", {}
        ),
        "read": prose(),
        "parts": charted(
            block,
            contribution_table(block, source("base"), by_process([2.0, 1.5, 0.5]), GWP, "en"),
            {"base": source("base")},
            "en",
        ),
        "scores": comparison_table(
            comparison, {"base": source("base")}, {"base": {GWP.id: score(4.0)}}, METHODS, "en"
        ),
        "gate": evaluate_gate(gate, sources, [], [], "en", {}),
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
    sections = sections_of(
        document, blocks, {"base": source("base")}, METHODS, "en", titles_of(document)
    )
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


def opening_document() -> ReportDocument:
    """A report whose opening holds a source table and whose only section holds prose and a
    contribution."""
    return document_of(
        [
            NamedGroup(
                id="front",
                title="Page 1",
                place="opening",
                blocks=[SourceTableBlock(id="pinned")],
            ),
            NamedGroup(
                id="findings",
                title="Findings",
                blocks=[
                    NarrativeBlock(id="read", body="It scores 4.2 kg CO2-Eq."),
                    ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process"),
                ],
            ),
        ]
    )


def opening_blocks() -> dict[str, HydratedBlock]:
    """Every block of `opening_document` as hydration answers it."""
    parts = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    return {
        "pinned": source_table(SourceTableBlock(id="pinned"), [source("base")], "en"),
        "read": prose(),
        "parts": contribution_table(parts, source("base"), by_process([2.0, 1.5, 0.5]), GWP, "en"),
    }


def test_the_section_after_the_opening_is_number_one_and_its_first_figure_one_point_one() -> None:
    sections = sections_of(
        opening_document(),
        opening_blocks(),
        {"base": source("base")},
        METHODS,
        "en",
        titles_of(opening_document()),
    )
    assert [(section.number, section.id) for section in sections] == [("1", "findings")]
    assert [item.number for item in sections[0].items] == [None, "1.1"]


def test_an_appendix_letters_its_section_and_its_figures_and_names_it_in_the_draft() -> None:
    table_block = SourceTableBlock(id="pinned")
    parts = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    spread = SensitivityBlock(id="spread", alias="base", mode="tornado")
    document = document_of(
        [
            NamedGroup(id="body", title="Body"),
            NamedGroup(id="annex", title="Annex", blocks=[table_block, parts, spread]),
        ],
        settings=LookSettings(appendix="annex"),
    )
    blocks: dict[str, HydratedBlock] = {
        "pinned": source_table(table_block, [source("base")], "en"),
        "parts": charted(
            parts,
            contribution_table(parts, source("base"), by_process([2.0, 1.5, 0.5]), GWP, "en"),
            {"base": source("base")},
            "en",
        ),
        "spread": unavailable_table(
            spread,
            "not_available",
            ["outside_the_engine"],
            "a tornado study is a calculation the calculation port does not offer",
        ),
    }
    sections = sections_of(
        document, blocks, {"base": source("base")}, METHODS, "en", titles_of(document)
    )
    assert [(section.number, section.id, section.appendix) for section in sections] == [
        ("1", "body", False),
        ("A", "annex", True),
    ]
    annex = sections[1]
    assert [(item.number, item.label) for item in annex.items] == [
        ("A.1", "table"),
        ("A.2", "figure"),
        (None, None),
    ]
    assert reading_of(annex.items[0]) == f"A.1 {annex.items[0].caption}"
    check = report_check(document, 2, [source("base")], blocks, {}, [], items={})
    assert not check.passed
    draft = draft_of(sections, blocks, check, "en")
    assert draft is not None
    [line] = draft.lines
    assert line.block_id == "spread"
    assert line.text.startswith("A ")


def test_the_opening_takes_no_number_on_itself_or_on_its_table() -> None:
    opening = opening_of(
        opening_document(),
        opening_blocks(),
        {"base": source("base")},
        METHODS,
        "en",
        titles_of(opening_document()),
    )
    assert opening is not None
    assert (opening.id, opening.number, opening.title) == ("front", None, "Page 1")
    [item] = opening.items
    assert (item.label, item.number) == ("table", None)


def test_a_report_of_sections_alone_holds_no_opening() -> None:
    document = report_of([SourceTableBlock(id="pinned")])
    blocks: dict[str, HydratedBlock] = {
        "pinned": source_table(SourceTableBlock(id="pinned"), [source("base")], "en")
    }
    assert (
        opening_of(document, blocks, {"base": source("base")}, METHODS, "en", titles_of(document))
        is None
    )


def test_a_draft_line_in_the_opening_names_its_title_alone() -> None:
    spread = SensitivityBlock(id="spread", alias="base", mode="tornado")
    document = document_of(
        [
            NamedGroup(id="front", title="Page 1", place="opening", blocks=[spread]),
            NamedGroup(id="findings", title="Findings", blocks=[SourceTableBlock(id="pinned")]),
        ]
    )
    blocks: dict[str, HydratedBlock] = {
        "spread": unavailable_table(
            spread,
            "not_available",
            ["outside_the_engine"],
            "a tornado study is a calculation the calculation port does not offer",
        ),
        "pinned": source_table(SourceTableBlock(id="pinned"), [source("base")], "en"),
    }
    held = {"base": source("base")}
    opening = opening_of(document, blocks, held, METHODS, "en", titles_of(document))
    assert opening is not None
    sections = sections_of(document, blocks, held, METHODS, "en", titles_of(document))
    check = report_check(document, 2, [source("base")], blocks, {}, [], items={})
    assert not check.passed
    [item] = opening.items
    draft = draft_of([opening, *sections], blocks, check, "en")
    assert draft is not None
    assert draft.lines == [
        DraftLine(
            section_id="front",
            block_id="spread",
            text=f"Page 1 — {item.caption}: {item.gap}",
        )
    ]


def indicator_methods(count: int) -> dict[str, Method]:
    return {
        one.id: one
        for one in (
            Method.of(
                (FIXTURE_DATABASE.name, "EF v3.1", f"category {index}", f"indicator {index}"),
                "kg CO2-Eq",
                direction=None,
                caveat=None,
            )
            for index in range(count)
        )
    }


def comparison_item(sources_count: int, method_count: int) -> SectionItem:
    aliases = [f"s{index}" for index in range(sources_count)]
    held = {alias: source(alias) for alias in aliases}
    methods = indicator_methods(method_count)
    ids = list(methods)
    block = ComparisonBlock(id="scores", aliases=aliases, method_ids=ids)
    scores = {alias: {one: score(4.0, methods[one]) for one in ids} for alias in aliases}
    table = comparison_table(block, held, scores, methods, "en")
    item = item_of(block, table, aliases=aliases, sources=held, methods=methods)
    assert table_layout(table) == item.layout
    return item


def test_eleven_sources_by_twenty_five_methods_is_transposed_wide_and_one_part() -> None:
    layout = comparison_item(11, 25).layout
    assert layout == TableLayout(transposed=True, wide=True, parts=[list(range(11))])


def test_a_comparison_of_eleven_sources_by_two_methods_is_neither_transposed_nor_wide() -> None:
    layout = comparison_item(11, 2).layout
    assert layout == TableLayout(transposed=False, wide=False, parts=[[0, 1]])


def test_a_comparison_of_one_source_by_twenty_five_methods_is_transposed_and_not_wide() -> None:
    layout = comparison_item(1, 25).layout
    assert layout == TableLayout(transposed=True, wide=False, parts=[[0]])


def test_a_contribution_of_eight_value_columns_is_wide_and_not_transposed() -> None:
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="table"
    )
    columns = [
        TableColumn(
            key=f"c{index}", label=f"column {index}", short_label=f"column {index}", unit="kg"
        )
        for index in range(8)
    ]
    rows = [TableRow(key="row", label="row", cells=[1.0] * 8, printed=["1.00"] * 8)]
    table = HydratedTable(
        kind="contribution", id="parts", title="", state="ok", columns=columns, rows=rows
    )
    item = item_of(block, table)
    assert item.layout == TableLayout(transposed=False, wide=True, parts=[list(range(8))])


def test_thirty_value_columns_in_a_comparison_split_into_three_parts_repeating_the_first() -> None:
    layout = comparison_item(30, 30).layout
    assert layout == TableLayout(
        transposed=False,
        wide=True,
        parts=[[*range(12)], [0, *range(12, 23)], [0, *range(23, 30)]],
    )


def test_prose_and_a_gate_take_no_layout() -> None:
    written = item_of(
        NarrativeBlock(id="read", body="It scores."),
        drawn_prose(),
        sources={"base": source("base")},
    )
    assert written.layout is None
    block = GateBlock(id="gate", checks=["source_states"])
    gate = evaluate_gate(block, [source("base")], [], [], "en", {})
    assert item_of(block, gate).layout is None


def test_a_table_of_one_row_draws_no_chart() -> None:
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="chart"
    )
    table = contribution_table(block, source("base"), by_process([4.0]), GWP, "en")
    item = item_of(block, table)
    assert (item.chart, item.table, item.label) == (None, True, "table")


def test_a_table_of_one_counted_row_with_a_stage_reported_separately_draws_no_chart() -> None:
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="stage", show_as="chart"
    )
    held = source("base", apart=["D"])
    result = staged(1.0, [stage_part("A", 3.0, 1.0), stage_part("D", -2.0, 1.0)])
    table = contribution_table(block, held, result, GWP, "en")
    item = item_of(block, table, sources={"base": held})
    assert len(table.rows) == 2 and table.rows[1].separate
    assert (item.chart, item.table, item.label) == (None, True, "table")


def test_a_monte_carlo_spread_of_one_row_draws_its_interval() -> None:
    block = SensitivityBlock(id="spread", alias="base", mode="monte_carlo", run_id=RUN)
    table = sensitivity_table(block, source("base"), run_of([category(GWP, 4.2)], [GWP]), "en")
    item = item_of(block, table)
    assert (item.chart, item.table, item.label) == ("interval", False, "figure")


def test_a_block_that_answers_nothing_draws_neither() -> None:
    block = SensitivityBlock(id="spread", alias="base", mode="tornado")
    table = unavailable_table(
        block,
        "not_available",
        ["outside_the_engine"],
        "a tornado study is a calculation the calculation port does not offer",
    )
    item = item_of(block, table)
    assert (item.chart, item.table, item.label, item.number) == (None, False, None, None)


@pytest.mark.parametrize("show_as", ["chart", "table", "both"])
def test_a_comparison_whose_sources_were_not_read_draws_its_reason_alone(show_as: ShowAs) -> None:
    block = ComparisonBlock(id="scores", aliases=["a", "b"], method_ids=[GWP.id], show_as=show_as)
    sources = {alias: source(alias, state="other_build") for alias in ("a", "b")}
    table = comparison_table(block, sources, {}, METHODS, "en")
    item = item_of(block, table, aliases=["a", "b"], sources=sources)
    # two rows, each cell None: the rows are there, no number is
    assert (table.state, len(table.rows)) == ("unavailable", 2)
    assert (item.chart, item.table, item.label, item.number) == (None, False, None, None)


def test_a_comparison_missing_a_score_draws_its_table_and_no_chart() -> None:
    block = ComparisonBlock(id="scores", aliases=["a", "b"], method_ids=[GWP.id], show_as="chart")
    sources = {"a": source("a"), "b": source("b", state="other_build")}
    table = comparison_table(block, sources, {"a": {GWP.id: score(4.0)}}, METHODS, "en")
    item = item_of(block, table, aliases=["a", "b"], sources=sources)
    assert table.state == "partial"
    assert (item.chart, item.table, item.label) == (None, True, "table")


def test_a_block_shown_as_both_draws_a_chart_and_its_table() -> None:
    block = ComparisonBlock(id="scores", aliases=["a", "b"], method_ids=[GWP.id], show_as="both")
    sources = {"a": source("a"), "b": source("b")}
    scores = {"a": {GWP.id: score(4.0)}, "b": {GWP.id: score(2.0)}}
    item = item_of(
        block, comparison_table(block, sources, scores, METHODS, "en"), aliases=["a", "b"]
    )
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
    table = contribution_table(block, source("base"), result, GWP, "en")
    item = item_of(block, table)
    assert (item.chart, item.table, item.label) == (None, True, "table")


def test_a_caption_names_the_indicator_the_source_and_the_axis() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="stage")
    assert (
        caption_of(block, {"base": source("base")}, METHODS, "en")
        == "Climate change: fossil, GWP100 of base, by life-cycle stage"
    )
    titled = block.model_copy(update={"title": "Where the impact comes from"})
    assert (
        caption_of(titled, {"base": source("base")}, METHODS, "en") == "Where the impact comes from"
    )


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
        caption_of(block, {"base": source("base")}, METHODS, "en")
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
        caption_of(block, {"base": source("base")}, METHODS, "en")
        == f"Climate change: fossil, GWP100 of base, by {word}"
    )


def test_a_caption_of_a_comparison_names_the_scores_it_states() -> None:
    block = ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id])
    assert caption_of(block, {"base": source("base")}, METHODS, "en") == "Scores of each source"


def test_a_caption_of_a_difference_names_the_other_against_the_base() -> None:
    block = AttributionBlock(id="gap", base_alias="base", other_alias="other", method_id=GWP.id)
    sources = {"base": source("base"), "other": source("other", label="PPA solar 60%")}
    assert (
        caption_of(block, sources, METHODS, "en")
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
    assert caption_of(block, {"base": source("base")}, METHODS, "en") == caption


def test_a_caption_of_a_source_table_a_gate_and_prose() -> None:
    held = {"base": source("base")}
    assert caption_of(SourceTableBlock(id="sources"), held, METHODS, "en") == "Sources"
    assert (
        caption_of(GateBlock(id="gate", checks=["source_states"]), held, METHODS, "en")
        == "Consistency check"
    )
    assert (
        caption_of(NarrativeBlock(id="read", body="It scores 4.2 kg CO2-Eq."), held, METHODS, "en")
        == ""
    )


def test_a_caption_of_a_stage_matrix_names_its_source_and_language() -> None:
    block = StageMatrixBlock(id="matrix", alias="base", method_ids=[GWP.id])
    held = {"base": source("base")}
    assert caption_of(block, held, METHODS, "en") == "Results of base by life-cycle stage"
    assert caption_of(block, held, METHODS, "es") == (
        "Resultados de base por etapa del ciclo de vida"
    )


def test_a_stage_matrix_has_no_chart_and_names_its_methods() -> None:
    block = StageMatrixBlock(id="matrix", alias="base", method_ids=[GWP.id, WATER.id])
    assert report_methods(report_of([block]), METHODS) == report_methods(
        report_of(
            [
                ContributionBlock(id="g", alias="base", method_id=GWP.id, by="process"),
                ContributionBlock(id="w", alias="base", method_id=WATER.id, by="process"),
            ]
        ),
        METHODS,
    )
    result = staged(
        4.158, [stage_part("materials", 1.668, 4.158), stage_part("assembly", 2.49, 4.158)]
    )
    held = source("base")
    split = _legacy_split(result, held)
    table = matrix_table(block, held, {GWP.id: split, WATER.id: split}, METHODS, "en")
    item = item_of(block, table)
    assert item.chart is None and item.table is True


def test_a_stage_matrix_cell_and_total_are_labelled_by_row_and_column() -> None:
    block = StageMatrixBlock(
        id="matrix", alias="base", method_ids=[GWP.id], labels={GWP.id: "Carbon"}
    )
    held = source("base")
    result = staged(
        4.158, [stage_part("materials", 1.668, 4.158), stage_part("assembly", 2.49, 4.158)]
    )
    table = matrix_table(block, held, {GWP.id: _legacy_split(result, held)}, METHODS, "en")
    narrative = NarrativeBlock(
        id="read",
        body=f"{{{{part:matrix:{GWP.id}:assembly}}}} and {{{{total:matrix:{GWP.id}}}}}",
    )
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, {"base": held}),
        {"matrix": block},
        {"matrix": table},
        {"base": held},
        METHODS,
        {"matrix": caption_of(block, {"base": held}, METHODS, "en")},
        "en",
    )
    assert runs is not None
    figures = [run for run in runs if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "Carbon of base, assembly",
        "Carbon of base, Total",
    ]
    assert all(GWP.unit in figure.text for figure in figures)


def test_two_matrices_over_two_sources_label_each_figure_by_its_source_label() -> None:
    blocks = {
        "one": StageMatrixBlock(
            id="one",
            alias="a",
            method_ids=[GWP.id],
            labels={GWP.id: "GWP-fossil"},
            stages=["materials", "assembly"],
        ),
        "two": StageMatrixBlock(
            id="two",
            alias="b",
            method_ids=[GWP.id],
            labels={GWP.id: "GWP-fossil"},
            stages=["materials", "assembly"],
        ),
    }
    result = staged(
        3.658,
        [
            stage_part("materials", 1.668, 3.658),
            stage_part("assembly", 2.49, 3.658),
            stage_part("D", -0.5, 3.658),
        ],
    )
    held = {
        "a": source("a", label="Viga laminada"),
        "b": source("b", label="Viga maciza"),
    }
    tables = {
        block_id: matrix_table(
            block,
            held[block.alias],
            {GWP.id: _legacy_split(result, held[block.alias])},
            METHODS,
            "en",
        )
        for block_id, block in blocks.items()
    }
    narrative = NarrativeBlock(
        id="read",
        body=(
            f"{{{{part:one:{GWP.id}:assembly}}}} "
            f"{{{{total:one:{GWP.id}}}}} "
            f"{{{{part:two:{GWP.id}:assembly}}}} "
            f"{{{{total:two:{GWP.id}}}}}"
        ),
    )
    runs = prose_runs(
        narrative,
        table_values(blocks["one"], tables["one"], METHODS, held)
        | table_values(blocks["two"], tables["two"], METHODS, held),
        blocks,
        tables,
        held,
        METHODS,
        {block_id: caption_of(block, held, METHODS, "en") for block_id, block in blocks.items()},
        "en",
    )
    assert runs is not None
    figures = [run for run in runs if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "GWP-fossil of Viga laminada, assembly",
        "GWP-fossil of Viga laminada, Total of materials, assembly",
        "GWP-fossil of Viga maciza, assembly",
        "GWP-fossil of Viga maciza, Total of materials, assembly",
    ]


def test_a_matrix_total_figure_names_what_its_source_reports_separately() -> None:
    block = StageMatrixBlock(
        id="matrix", alias="base", method_ids=[GWP.id], labels={GWP.id: "Carbon"}
    )
    held = source("base", apart=["D"], avoided_label="Avoided products", separates_avoided=True)
    result = staged(
        4.158,
        [
            stage_part("materials", 1.668, 4.158),
            stage_part("assembly", 2.49, 4.158),
            stage_part("D", -0.5, 4.158),
        ],
    )
    table = matrix_table(block, held, {GWP.id: _legacy_split(result, held)}, METHODS, "en")
    narrative = NarrativeBlock(id="read", body=f"{{{{total:matrix:{GWP.id}}}}}")
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, {"base": held}),
        {"matrix": block},
        {"matrix": table},
        {"base": held},
        METHODS,
        {"matrix": caption_of(block, {"base": held}, METHODS, "en")},
        "en",
    )
    assert runs is not None
    figures = [run for run in runs if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "Carbon of base, Total, materials to assembly, with D, Avoided products reported separately"
    ]


def test_a_run_figure_is_labelled_by_its_column_row_and_source_label() -> None:
    held = source("base", label="Viga laminada")
    block = SensitivityBlock(id="spread", alias="base", mode="monte_carlo", run_id=RUN)
    table = sensitivity_table(block, held, run_of([category(GWP, 4.2)], [GWP]), "en")
    narrative = NarrativeBlock(id="read", body=f"{{{{run:spread:{row_key(GWP.id)}:median}}}}")
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, {held.alias: held}),
        {"spread": block},
        {"spread": table},
        {held.alias: held},
        METHODS,
        {"spread": caption_of(block, {held.alias: held}, METHODS, "en")},
        "en",
    )
    assert runs is not None
    figures = [run for run in runs if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "median of Climate change: fossil, GWP100, Viga laminada"
    ]


def test_a_total_with_a_stage_reported_separately_names_the_stage_it_leaves_out() -> None:
    block = ContributionBlock(
        id="parts", title="Footprint", alias="base", method_id=GWP.id, by="stage"
    )
    held = source("base", apart=["D"])
    result = staged(
        2.0,
        [stage_part("A", 3.0, 2.0), stage_part("B", 1.0, 2.0), stage_part("D", -2.0, 2.0)],
    )
    table = contribution_table(block, held, result, GWP, "en")
    narrative = NarrativeBlock(id="read", body="{{total:parts}}")
    english = prose_runs(
        narrative,
        table_values(block, table, METHODS, {"base": held}),
        {"parts": block},
        {"parts": table},
        {"base": held},
        METHODS,
        {"parts": caption_of(block, {"base": held}, METHODS, "en")},
        "en",
    )
    assert english is not None
    figures = [run for run in english if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "total of Footprint, with D reported separately"
    ]
    spanish = prose_runs(
        narrative,
        table_values(block, table, METHODS, {"base": held}),
        {"parts": block},
        {"parts": table},
        {"base": held},
        METHODS,
        {"parts": caption_of(block, {"base": held}, METHODS, "es")},
        "es",
    )
    assert spanish is not None
    figures = [run for run in spanish if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "total de Footprint, con D informado por separado"
    ]


def test_a_rollup_total_names_each_stage_left_out_by_one_source_and_counted_by_none() -> None:
    block = RollupBlock(
        id="roll", title="Footprint", aliases=["g", "h"], method_id=GWP.id, by="source"
    )
    sources = {
        "g": source("g", apart=["A1-A3"], counted=["C4"]),
        "h": source("h", apart=["D"], counted=["C4"]),
    }
    decomposed = {
        "g": staged(
            2.0,
            [
                stage_part("C4", 2.0, 2.0),
                stage_part("A1-A3", 1.0, 2.0),
                stage_part("D", 1.0, 2.0),
            ],
        ),
        "h": staged(
            2.0,
            [
                stage_part("C4", 2.0, 2.0),
                stage_part("A1-A3", 1.0, 2.0),
                stage_part("D", -1.0, 2.0),
            ],
        ),
    }
    table = rollup_table(block, sources, decomposed, GWP, "es")
    narrative = NarrativeBlock(id="read", body="{{total:roll}}")
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, sources),
        {"roll": block},
        {"roll": table},
        sources,
        METHODS,
        {"roll": caption_of(block, sources, METHODS, "es")},
        "es",
    )
    assert runs is not None
    figures = [run for run in runs if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "total de Footprint, con A1-A3, D informado por separado"
    ]


def test_a_rollup_total_whose_sources_all_leave_d_out_names_it_once() -> None:
    block = RollupBlock(
        id="roll", title="Footprint", aliases=["g", "h"], method_id=GWP.id, by="source"
    )
    sources = {
        "g": source("g", apart=["D"], counted=["A1-A3"]),
        "h": source("h", apart=["D"], counted=["A1-A3"]),
    }
    decomposed = {
        alias: staged(
            2.0,
            [
                stage_part("A1-A3", 2.0, 2.0),
                stage_part("D", -1.0, 2.0),
            ],
        )
        for alias in sources
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    narrative = NarrativeBlock(id="read", body="{{total:roll}}")
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, sources),
        {"roll": block},
        {"roll": table},
        sources,
        METHODS,
        {"roll": caption_of(block, sources, METHODS, "en")},
        "en",
    )
    assert runs is not None
    figures = [run for run in runs if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        "total of Footprint, with D reported separately"
    ]


def test_two_matrix_totals_whose_heads_fall_back_to_total_name_their_stages() -> None:
    names = [f"Very long stage name number {index:02d}" for index in range(8)]
    result = staged(float(len(names)), [stage_part(name, 1.0, float(len(names))) for name in names])
    blocks = {
        "one": StageMatrixBlock(
            id="one",
            alias="base",
            method_ids=[GWP.id],
            labels={GWP.id: "GWP-fossil"},
            stages=names[:3],
        ),
        "two": StageMatrixBlock(
            id="two",
            alias="base",
            method_ids=[GWP.id],
            labels={GWP.id: "GWP-fossil"},
            stages=names[3:6],
        ),
    }
    held = source("base")
    tables = {
        block_id: matrix_table(block, held, {GWP.id: _legacy_split(result, held)}, METHODS, "en")
        for block_id, block in blocks.items()
    }
    for table in tables.values():
        assert table.columns[-1].short_label == "Total"
    narrative = NarrativeBlock(
        id="read",
        body=f"{{{{total:one:{GWP.id}}}}} {{{{total:two:{GWP.id}}}}}",
    )
    runs = prose_runs(
        narrative,
        table_values(blocks["one"], tables["one"], METHODS, {"base": held})
        | table_values(blocks["two"], tables["two"], METHODS, {"base": held}),
        blocks,
        tables,
        {"base": held},
        METHODS,
        {
            block_id: caption_of(block, {"base": held}, METHODS, "en")
            for block_id, block in blocks.items()
        },
        "en",
    )
    assert runs is not None
    figures = [run for run in runs if isinstance(run, FigureRun)]
    assert [figure.cites[0].label for figure in figures] == [
        f"GWP-fossil of base, Total of {', '.join(names[:3])}",
        f"GWP-fossil of base, Total of {', '.join(names[3:6])}",
    ]


def test_a_caption_names_the_method_id_where_the_databases_hold_none() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id="m_0123456789", by="process")
    assert (
        caption_of(block, {"base": source("base")}, {}, "en") == "m_0123456789 of base, by process"
    )


def test_a_footnote_names_the_total_the_method_and_the_database() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    table = contribution_table(
        block, source("base", database=ECOINVENT), by_process([4.9657]), GWP, "en"
    )
    item = item_of(block, table, sources={"base": source("base", database=ECOINVENT)})
    assert item.footnote == (
        "Total 4.97 kg CO2-Eq · IPCC 2021: Climate change: fossil, GWP100 · ecoinvent-3.13-cutoff"
    )


def test_a_footnote_names_a_method_family_once_under_a_comparison() -> None:
    methods = {
        one.id: one
        for one in (
            Method.of(
                (FIXTURE_DATABASE.name, "EF v3.1", f"category {index}", f"indicator {index}"),
                "kg CO2-Eq",
                direction=None,
                caveat=None,
            )
            for index in range(25)
        )
    }
    ids = list(methods)
    block = ComparisonBlock(id="scores", aliases=["base"], method_ids=ids)
    held = {"base": source("base", database=ECOINVENT)}
    scores = {"base": {one: score(4.0, methods[one]) for one in ids}}
    table = comparison_table(block, held, scores, methods, "en")
    item = item_of(block, table, sources=held, methods=methods)
    assert item.footnote == "EF v3.1 · ecoinvent-3.13-cutoff"
    assert ">" not in item.footnote


def test_a_footnote_prints_a_spanish_report_s_total_in_spanish() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    held = {"base": source("base")}
    table = contribution_table(block, held["base"], by_process([4.9657]), GWP, "es")
    document = report_of([block])
    [section] = sections_of(document, {block.id: table}, held, METHODS, "es", titles_of(document))
    [item] = section.items
    assert item.footnote == (
        "Total 4,97 kg CO2-Eq · IPCC 2021: Climate change: fossil, GWP100 · fixture"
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
        about_of(document, sources, METHODS, "en")
        == "ecoinvent-3.13-cutoff · IPCC 2021, EF v3.1 · 11 sources"
    )


def test_the_about_line_leaves_out_a_part_that_holds_nothing() -> None:
    document = report_of([SourceTableBlock(id="sources")])
    assert about_of(document, [source("base", database=None)], METHODS, "en") == "1 source"


def test_the_about_line_of_a_report_holding_no_source_states_none() -> None:
    document = document_of([NamedGroup(id="findings", title="Findings")], aliases=())
    assert about_of(document, [], METHODS, "en") == "0 sources"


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
    table = contribution_table(block, held, result, GWP, "en")
    narrative = NarrativeBlock(
        id="read",
        body="Two stages make {{sum(share:clima:sen,share:clima:mine)}} of the score.",
    )
    values = table_values(block, table, METHODS, {"base": held})
    runs = prose_runs(
        narrative,
        values,
        {"clima": block},
        {"clima": table},
        {"base": held},
        METHODS,
        {"clima": caption_of(block, {"base": held}, METHODS, "en")},
        "en",
    )
    assert runs is not None
    assert [run.kind for run in runs] == ["text", "figure", "text"]
    check = verify_narrative(narrative, values, {"base": HASH}, {})
    assert "".join(run.text for run in runs) == check.rendered
    assert check.rendered == "Two stages make 71.1\u202f% of the score."
    figure = runs[1]
    assert isinstance(figure, FigureRun)
    assert figure.text == "71.1\u202f%"
    assert figure.term == "sum(share:clima:sen,share:clima:mine)"
    assert figure.derivation == (
        "sum of share of Suministro eléctrico 37.1\u202f% and share of Extracción minera "
        "34.0\u202f%"
    )
    assert [
        (cite.block_id, cite.alias, cite.content_hash, cite.short_hash, cite.printed, cite.label)
        for cite in figure.cites
    ] == [
        ("clima", "base", HASH, held.short_hash, "37.1\u202f%", "share of Suministro eléctrico"),
        ("clima", "base", HASH, held.short_hash, "34.0\u202f%", "share of Extracción minera"),
    ]


def test_a_score_cite_names_its_source_and_indicator() -> None:
    block = ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id])
    held = source("base")
    table = comparison_table(block, {"base": held}, {"base": {GWP.id: score(4.158)}}, METHODS, "en")
    narrative = NarrativeBlock(id="read", body=f"{{{{score:base:{GWP.id}}}}}")
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, {"base": held}),
        {"scores": block},
        {"scores": table},
        {"base": held},
        METHODS,
        {"scores": caption_of(block, {"base": held}, METHODS, "en")},
        "en",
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
    runs = prose_runs(narrative, {}, {}, {}, {"base": source("base")}, METHODS, {}, "en")
    assert runs is None
    assert verify_narrative(narrative, {}, {"base": HASH}, {}).rendered is None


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
    table = contribution_table(block, source("base"), by_mining_and_power(), GWP, "en")
    values = table_values(block, table, METHODS, {"base": source("base")})
    body = (
        "Mining is {{share:c:mining|2}} of {{total:c}}.\n"
        "Both {{sum(share:c:mining,share:c:power)}} {x}"
    )
    parts = body_parts(NarrativeBlock(id="read", body=body), values, "en")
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
        "34\u202f%",
    )
    assert (total.source, total.term, total.printed) == (
        "{{total:c}}",
        "total:c",
        "4.00 kg CO2-Eq",
    )
    assert (summed.source, summed.term, summed.printed) == (
        "{{sum(share:c:mining,share:c:power)}}",
        "sum(share:c:mining,share:c:power)",
        "70.0\u202f%",
    )
    [stray] = body_parts(NarrativeBlock(id="read", body="{{share:c:nowhere}}"), values, "en")
    assert isinstance(stray, PlaceholderPart)
    assert (stray.source, stray.term, stray.printed) == (
        "{{share:c:nowhere}}",
        "share:c:nowhere",
        None,
    )


def test_every_figure_carries_the_placeholder_that_cites_it() -> None:
    block = ComparisonBlock(id="scores", aliases=["base"], method_ids=[GWP.id])
    held = source("base")
    table = comparison_table(block, {"base": held}, {"base": {GWP.id: score(4.158)}}, METHODS, "en")
    values = table_values(block, table, METHODS, {"base": held})
    figures = report_figures(
        values,
        {"scores": block},
        {"scores": table},
        {"base": held},
        METHODS,
        {"scores": caption_of(block, {"base": held}, METHODS, "en")},
        "en",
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


def test_every_cause_has_its_reader_line() -> None:
    assert set(GAP_LINES) == set(get_args(BlockCause))
    assert GAP_LINES["run_missing"] == (
        "The uncertainty simulation this figure reads is not held by the engine."
    )
    assert GAP_LINES["parameter_missing"] == (
        "This figure names a parameter the model does not hold."
    )
    assert said("gap_parameter_missing", "es") == (
        "Esta figura nombra un parámetro que el modelo no tiene."
    )


def test_a_boundary_difference_gap_names_the_stages_they_count_in_both_languages() -> None:
    block = AttributionBlock(
        id="why", base_alias="a", other_alias="b", method_id=GWP.id, by="stage"
    )
    sources = {"a": source("a", apart=[]), "b": source("b", apart=["D"])}
    table = attribution_table(
        block,
        sources["a"],
        sources["b"],
        staged(2.0, [stage_part("A", 2.0, 2.0)]),
        staged(2.0, [stage_part("A", 3.0, 2.0), stage_part("D", -1.0, 2.0)]),
        GWP,
        "en",
    )
    assert table.causes == ["sources_differ"]
    document = report_of([block], aliases=["a", "b"])
    for language, sentence in (
        (
            "en",
            "The two cases are not compared: they differ in unit, quantity, product, database "
            "version or the stages they count.",
        ),
        (
            "es",
            "Los dos casos no se comparan: difieren en la unidad, la cantidad, el producto, la "
            "versión de la base de datos o las etapas que cuentan.",
        ),
    ):
        [section] = sections_of(
            document,
            {block.id: table},
            sources,
            METHODS,
            language,
            titles_of(document),
        )
        [item] = section.items
        assert item.gap == sentence


def test_an_item_that_draws_nothing_carries_one_sentence_per_cause_in_order() -> None:
    block = ComparisonBlock(id="scores", aliases=["a", "b"], method_ids=[GWP.id, WATER.id])
    sources = {"a": source("a", state="other_build"), "b": source("b")}
    table = comparison_table(block, sources, {"b": {GWP.id: score(4.0)}}, METHODS, "en")
    assert table.causes == ["source_unread", "score_missing"]
    item = item_of(block, table, aliases=["a", "b"], sources=sources)
    assert item.gap == " ".join([GAP_LINES["source_unread"], GAP_LINES["score_missing"]])


def test_an_item_that_draws_carries_no_gap() -> None:
    parts = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    drawn = item_of(parts, contribution_table(parts, source("base"), by_process([4.0]), GWP, "en"))
    gate = GateBlock(id="gate", checks=["source_states"])
    checked = item_of(gate, evaluate_gate(gate, [source("base")], [], [], "en", {}))
    written = item_of(NarrativeBlock(id="read", body="It scores 4.2 kg CO2-Eq."), drawn_prose())
    assert (drawn.gap, checked.gap, written.gap) == (None, None, None)


def test_a_narrative_that_draws_no_prose_carries_its_gap() -> None:
    item = item_of(NarrativeBlock(id="read", body="It scores."), missing_prose())
    assert item.gap == GAP_LINES["figure_missing"]


TITLE_GAP = (
    "The title of this block is not shown: it cites a figure the report does not hold or cannot "
    "work out."
)


def test_a_drawn_chart_whose_title_only_does_not_resolve_carries_the_titles_sentence_alone() -> (
    None
):
    block = ContributionBlock(
        id="parts", title="Total {{total:parts}}", alias="base", method_id=GWP.id, by="process"
    )
    held = source("base")
    table = charted(
        block,
        contribution_table(block, held, by_process([2.0, 2.0]), GWP, "en"),
        {"base": held},
        "en",
    )
    document = report_of([block])
    titles = {block.id: title_of(block.title, {}, None, {}, {}, "en")}
    [section] = sections_of(
        document, {block.id: table}, {"base": held}, METHODS, "en", titles=titles
    )
    [item] = section.items
    assert (item.chart, item.label) == ("bars", "figure")
    assert item.gap == TITLE_GAP


def test_a_narrative_whose_prose_and_title_both_break_carries_both_sentences_prose_first() -> None:
    block = NarrativeBlock(
        id="read", title="Total {{total:read}}", body="The score is {{score:gone:gwp}}."
    )
    document = report_of([block])
    titles = {block.id: title_of(block.title, {}, None, {}, {}, "en")}
    [section] = sections_of(
        document,
        {block.id: missing_prose()},
        {"base": source("base")},
        METHODS,
        "en",
        titles=titles,
    )
    [item] = section.items
    assert item.gap == GAP_LINES["figure_missing"] + " " + TITLE_GAP


def test_a_draft_line_of_a_block_with_a_broken_title_carries_the_titles_sentence() -> None:
    block = ContributionBlock(
        id="parts", title="Total {{total:parts}}", alias="base", method_id=GWP.id, by="process"
    )
    held = source("base")
    table = charted(
        block,
        contribution_table(block, held, by_process([2.0, 2.0]), GWP, "en"),
        {"base": held},
        "en",
    )
    document = report_of([block])
    titles = {block.id: title_of(block.title, {}, None, {}, {}, "en")}
    blocks: dict[str, HydratedBlock] = {block.id: table}
    sections = sections_of(document, blocks, {"base": held}, METHODS, "en", titles=titles)
    check = report_check(document, 2, [held], blocks, titles, [], items={})
    draft = draft_of(sections, blocks, check, "en")
    assert draft is not None
    [item] = sections[0].items
    assert draft.lines == [
        DraftLine(
            section_id="findings",
            block_id="parts",
            text=f"1 Findings — {item.caption}: {TITLE_GAP}",
        )
    ]


def test_a_report_that_passes_has_no_draft() -> None:
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    gate = GateBlock(id="gate", checks=["source_states"])
    blocks: dict[str, HydratedBlock] = {
        "parts": contribution_table(block, source("base"), by_process([4.0]), GWP, "en"),
        "gate": evaluate_gate(gate, [source("base")], [], [], "en", {}),
    }
    document = report_of([block, gate])
    held = {"base": source("base")}
    check = report_check(document, 2, [source("base")], blocks, {}, [], items={})
    assert check.passed
    assert (
        draft_of(
            sections_of(document, blocks, held, METHODS, "en", titles_of(document)),
            blocks,
            check,
            "en",
        )
        is None
    )


def test_a_draft_lists_each_item_with_a_gap_under_draft_incomplete() -> None:
    block = SensitivityBlock(id="spread", alias="base", mode="tornado")
    table = unavailable_table(
        block,
        "not_available",
        ["outside_the_engine"],
        "a tornado study is a calculation the calculation port does not offer",
    )
    blocks: dict[str, HydratedBlock] = {"spread": table}
    document = report_of([block])
    held = {"base": source("base")}
    sections = sections_of(document, blocks, held, METHODS, "en", titles_of(document))
    check = report_check(document, 2, [source("base")], blocks, {}, [], items={})
    assert not check.passed
    draft = draft_of(sections, blocks, check, "en")
    [section] = sections
    [item] = section.items
    assert draft is not None
    assert draft.heading == DRAFT_INCOMPLETE
    assert draft.lines == [
        DraftLine(
            section_id="findings",
            block_id="spread",
            text=f"1 Findings — {item.caption}: {item.gap}",
        )
    ]


def test_a_draft_of_a_failing_gate_alone_is_headed_a_check_fails() -> None:
    failing = [source("base", state="other_build")]
    for block, named in (
        (
            GateBlock(id="gate", title="Consistency check", checks=["source_states"]),
            "Consistency check",
        ),
        (GateBlock(id="gate", checks=["source_states"]), "gate"),
    ):
        blocks: dict[str, HydratedBlock] = {"gate": evaluate_gate(block, failing, [], [], "en", {})}
        document = report_of([block])
        sections = sections_of(
            document, blocks, {"base": source("base")}, METHODS, "en", titles_of(document)
        )
        check = report_check(document, 2, failing, blocks, {}, [], items={})
        assert not check.passed
        assert check.incomplete == []
        draft = draft_of(sections, blocks, check, "en")
        assert draft is not None
        assert draft.heading == DRAFT_CHECK_FAILS
        assert draft.lines == [
            DraftLine(
                section_id="findings",
                block_id="gate",
                text=f"1 Findings — {named}: {GATE_FAILS}",
            )
        ]


def test_a_draft_of_a_failing_gate_with_a_broken_title_states_both_the_title_and_the_gate() -> None:
    block = GateBlock(
        id="gate", title="Consistency check {{total:parts}}", checks=["source_states"]
    )
    failing = [source("base", state="other_build")]
    blocks: dict[str, HydratedBlock] = {"gate": evaluate_gate(block, failing, [], [], "en", {})}
    document = report_of([block])
    titles = {block.id: title_of(block.title, {}, None, {}, {}, "en")}
    sections = sections_of(document, blocks, {"base": source("base")}, METHODS, "en", titles=titles)
    check = report_check(document, 2, failing, blocks, titles, [], items={})
    draft = draft_of(sections, blocks, check, "en")
    assert draft is not None
    [item] = sections[0].items
    assert draft.lines == [
        DraftLine(
            section_id="findings",
            block_id="gate",
            text=f"1 Findings — {item.caption}: {TITLE_GAP}",
        ),
        DraftLine(
            section_id="findings",
            block_id="gate",
            text=f"1 Findings — {block.title}: {GATE_FAILS}",
        ),
    ]


def test_a_cited_figure_prints_in_the_report_s_language() -> None:
    block = ContributionBlock(id="c", alias="base", method_id=GWP.id, by="process")
    held = source("base")
    table = contribution_table(block, held, by_mining_and_power(), GWP, "es")
    narrative = NarrativeBlock(
        id="read",
        body="La diferencia es {{difference(share:c:mining,share:c:power)|2}}.",
    )
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, {"base": held}),
        {"c": block},
        {"c": table},
        {"base": held},
        METHODS,
        {"c": caption_of(block, {"base": held}, METHODS, "es")},
        "es",
    )
    assert runs is not None
    [figure] = [run for run in runs if isinstance(run, FigureRun)]
    assert "," in figure.text
    assert figure.derivation.startswith("diferencia de ")
    assert "aporte de " in figure.derivation


def _four_shares(language: Language) -> FigureRun:
    block = ContributionBlock(id="c", alias="base", method_id=GWP.id, by="process")
    held = source("base")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[
            hotspot(ForegroundRef(code=code), part, part / 4.0, name=name, location=None)
            for code, name, part in (
                ("alpha", "Alpha", 1.0),
                ("beta", "Beta", 0.8),
                ("gamma", "Gamma", 0.6),
                ("delta", "Delta", 0.4),
            )
        ],
        cut=no_cut(),
    )
    table = contribution_table(block, held, result, GWP, language)
    narrative = NarrativeBlock(
        id="read",
        body=("{{sum(share:c:alpha,share:c:beta,share:c:gamma,share:c:delta)}}"),
    )
    runs = prose_runs(
        narrative,
        table_values(block, table, METHODS, {"base": held}),
        {"c": block},
        {"c": table},
        {"base": held},
        METHODS,
        {"c": caption_of(block, {"base": held}, METHODS, language)},
        language,
    )
    assert runs is not None
    [figure] = [run for run in runs if isinstance(run, FigureRun)]
    return figure


def test_the_derivation_of_four_figures_reads_as_one_sentence_in_both_languages() -> None:
    english = _four_shares("en")
    spanish = _four_shares("es")
    assert english.derivation == (
        "sum of share of Alpha 25.0\u202f%, share of Beta 20.0\u202f%, share of Gamma "
        "15.0\u202f% and share of Delta 10.0\u202f%"
    )
    assert spanish.derivation == (
        "suma de aporte de Alpha 25,0\u202f%, aporte de Beta 20,0\u202f%, aporte de Gamma "
        "15,0\u202f% y aporte de Delta 10,0\u202f%"
    )


def _total_derivation() -> FigureRun:
    biogenic = Method.of(
        (
            FIXTURE_DATABASE.name,
            "IPCC 2021",
            "climate change: biogenic",
            "global warming potential (GWP100)",
        ),
        "kg CO2-Eq",
        direction=None,
        caveat=None,
    )
    methods = {GWP.id: GWP, biogenic.id: biogenic}
    held = source("base")
    fossil_block = ContributionBlock(
        id="fossil", title="Fossil", alias="base", method_id=GWP.id, by="process"
    )
    bio_block = ContributionBlock(
        id="bio", title="Biogenic", alias="base", method_id=biogenic.id, by="process"
    )

    def table_of(block: ContributionBlock, method: Method, total: float) -> HydratedTable:
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=method,
            total=score(total, method),
            credit_loops=[],
            processes=[hotspot(ForegroundRef(code="p"), total, 1.0, name="Process", location=None)],
            cut=no_cut(),
        )
        return contribution_table(block, held, result, method, "en")

    fossil = table_of(fossil_block, GWP, 2.0)
    bio = table_of(bio_block, biogenic, 3.0)
    values = {
        **table_values(fossil_block, fossil, methods, {"base": held}),
        **table_values(bio_block, bio, methods, {"base": held}),
    }
    narrative = NarrativeBlock(id="read", body="{{sum(total:fossil,total:bio)}}")
    runs = prose_runs(
        narrative,
        values,
        {"fossil": fossil_block, "bio": bio_block},
        {"fossil": fossil, "bio": bio},
        {"base": held},
        methods,
        {"fossil": "Fossil", "bio": "Biogenic"},
        "en",
    )
    assert runs is not None
    [figure] = [run for run in runs if isinstance(run, FigureRun)]
    return figure


def test_the_derivation_of_two_totals_of_two_categories_names_each_category_once() -> None:
    figure = _total_derivation()
    assert figure.derivation == (
        "sum of total of Fossil, Climate change: fossil, GWP100 2.00 kg CO2-Eq and total of "
        "Biogenic, Climate change: biogenic, GWP100 3.00 kg CO2-Eq"
    )
    assert figure.derivation.count("Climate change: fossil") == 1
    assert figure.derivation.count("Climate change: biogenic") == 1


def test_body_parts_print_a_cited_text_and_leave_a_missing_value_unprinted() -> None:
    block = NarrativeBlock(
        id="read",
        body="Norma {{meta:base:norma}} y {{meta:base:gone}}.",
    )
    values = {
        "meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2018"),
        "meta:base:gone": MissingValue(
            key="meta:base:gone", cause="metadata_missing", reason="base holds no gone"
        ),
    }
    parts = body_parts(block, values, "es")
    assert [part.printed for part in parts if isinstance(part, PlaceholderPart)] == [
        "ISO 14067:2018",
        None,
    ]


@pytest.mark.parametrize(
    ("language", "label"),
    [
        ("en", "iso norma, stated by the author for Baseline"),
        ("es", "iso norma, declarado por el autor para Baseline"),
    ],
)
def test_a_meta_cite_names_its_key_and_source_in_both_languages(language: str, label: str) -> None:
    held = source("base", label="Baseline")
    narrative = NarrativeBlock(id="read", body="Norma {{meta:base:iso_norma}}.")
    values = {"meta:base:iso_norma": CitedText(key="meta:base:iso_norma", text="ISO 14067:2018")}
    runs = prose_runs(narrative, values, {}, {}, {"base": held}, METHODS, {}, language)
    assert runs is not None
    [figure] = [run for run in runs if isinstance(run, FigureRun)]
    assert figure.text == "ISO 14067:2018"
    [cite] = figure.cites
    assert cite.label == label
    assert cite.block_id is None
    assert cite.alias == "base"


@pytest.mark.parametrize(
    ("language", "label"),
    [
        ("en", "parameter ore_grade of Baseline"),
        ("es", "parámetro ore_grade de Baseline"),
    ],
)
def test_a_param_cite_names_its_name_and_source_in_both_languages(
    language: str, label: str
) -> None:
    held = source("base", label="Baseline")
    narrative = NarrativeBlock(id="read", body="Ley {{param:base:ore_grade|2}}.")
    values = {
        "param:base:ore_grade": PlaceholderValue(
            key="param:base:ore_grade",
            value=0.0069,
            unit="kg/kg",
            method_id=None,
            family=None,
        )
    }
    runs = prose_runs(narrative, values, {}, {}, {"base": held}, METHODS, {}, language)
    assert runs is not None
    [figure] = [run for run in runs if isinstance(run, FigureRun)]
    [cite] = figure.cites
    assert cite.label == label
    assert cite.block_id is None
    assert cite.alias == "base"


def test_prose_runs_is_none_when_a_ref_is_a_missing_value() -> None:
    held = source("base")
    narrative = NarrativeBlock(id="read", body="Score {{score:base:gwp}}.")
    values = {
        "score:base:gwp": MissingValue(
            key="score:base:gwp", cause="source_unread", reason="base is system_missing"
        )
    }
    runs = prose_runs(narrative, values, {}, {}, {"base": held}, METHODS, {}, "en")
    assert runs is None


def waiting_prose(block_id: str = "read") -> HydratedNarrative:
    """A narrative waiting for its text to be written."""
    return HydratedNarrative(
        kind="narrative",
        id=block_id,
        title="Text",
        prompt="Write this.",
        check=NarrativeCheck(
            rendered=None,
            terms={},
            missing=["the text is still to be written: Write this."],
            causes=["prompt_unanswered"],
            bare_numbers=[],
            claim_errors=[],
            staleness="none",
            moved=[],
            moved_sources=[],
            open_points=[],
        ),
        parts=[],
        moved=[],
    )


def draft_for(
    document: ReportDocument,
    blocks: Mapping[str, HydratedBlock],
    language: Language = "en",
    sources: Sequence[HydratedSource] | None = None,
) -> Draft:
    held = [source("base")] if sources is None else list(sources)
    titles = titles_of(document)
    sections = sections_of(document, blocks, {"base": source("base")}, METHODS, language, titles)
    check = report_check(document, 2, held, blocks, titles, [], items={})
    draft = draft_of(sections, blocks, check, language)
    assert draft is not None
    return draft


THREE_CAUSE_BLOCKS = [
    ("outside_the_engine", "method_missing", "no_rows"),
    ("method_missing", "score_missing", "share_undefined"),
    ("prompt_unanswered", "figure_missing", "metadata_missing"),
] * 4 + [("outside_the_engine", "method_missing", "no_rows")]


@pytest.mark.parametrize(
    ("language", "texts", "counts"),
    [
        (
            "en",
            (
                "EcoSemantic does not compute this kind of figure.",
                "The impact method this figure names is not in the database it reads.",
                "This text is not written yet.",
            ),
            ("5 parts", "4 parts", "4 parts"),
        ),
        (
            "es",
            (
                "EcoSemantic no calcula este tipo de figura.",
                "El método de impacto que esta figura nombra no está en la base de datos que lee.",
                "Este texto aún no está escrito.",
            ),
            ("5 partes", "4 partes", "4 partes"),
        ),
    ],
)
def test_thirteen_blocks_of_three_causes_make_three_groups_in_both_languages(
    language: Language, texts: tuple[str, str, str], counts: tuple[str, str, str]
) -> None:
    blocks_document: list[ReportBlock] = []
    hydrated: dict[str, HydratedBlock] = {}
    for index, causes in enumerate(THREE_CAUSE_BLOCKS, start=1):
        block = SensitivityBlock(
            id=f"b{index}", title=f"Chart {index}", alias="base", mode="tornado"
        )
        blocks_document.append(block)
        hydrated[block.id] = unavailable_table(
            block, "unavailable", list(causes), f"reason {index}"
        )
    document = document_of(
        [
            NamedGroup(id="first", title="First", blocks=blocks_document[:6]),
            NamedGroup(id="second", title="Second", blocks=blocks_document[6:]),
        ]
    )
    draft = draft_for(document, hydrated, language)
    expected_parts = [
        [
            (
                "first" if index <= 6 else "second",
                f"b{index}",
                f"{1 if index <= 6 else 2} {'First' if index <= 6 else 'Second'} — Chart {index}",
                f"reason {index}",
            )
            for index in indices
        ]
        for indices in (
            (1, 4, 7, 10, 13),
            (2, 5, 8, 11),
            (3, 6, 9, 12),
        )
    ]
    assert [group.text for group in draft.groups] == list(texts)
    assert [group.count for group in draft.groups] == list(counts)
    assert [
        [(part.section_id, part.block_id, part.name, part.reason) for part in group.parts]
        for group in draft.groups
    ] == expected_parts
    assert [line.block_id for line in draft.lines] == [f"b{index}" for index in range(1, 14)]
    by_block = {line.block_id: line.text for line in draft.lines}
    for group in draft.groups:
        for part in group.parts:
            assert by_block[part.block_id].startswith(f"{part.name}: ")


def test_a_draft_waiting_for_a_text_and_a_source_answers_sources() -> None:
    text_block = NarrativeBlock(id="read", title="Text", body="It scores.")
    source_block = SensitivityBlock(id="spread", title="Spread", alias="base", mode="tornado")
    document = report_of([text_block, source_block])
    blocks: dict[str, HydratedBlock] = {
        "read": waiting_prose("read"),
        "spread": unavailable_table(
            source_block, "unavailable", ["source_unread"], "base is unread"
        ),
    }
    assert draft_for(document, blocks).next == "sources"


def test_a_draft_waiting_for_a_text_alone_answers_write() -> None:
    text_block = NarrativeBlock(id="read", title="Text", body="It scores.")
    document = report_of([text_block])
    assert draft_for(document, {"read": waiting_prose("read")}).next == "write"


@pytest.mark.parametrize(
    "cause",
    [
        "source_unread",
        "run_missing",
        "run_moved",
        "run_unfinished",
        "run_other_demand",
        "run_other_boundary",
        "variant_without_run",
    ],
)
def test_each_cause_held_by_sources_answers_sources(cause: BlockCause) -> None:
    block = SensitivityBlock(id="spread", title="Spread", alias="base", mode="tornado")
    document = report_of([block])
    hydrated = unavailable_table(block, "unavailable", [cause], "why")
    assert draft_for(document, {"spread": hydrated}).next == "sources"


def test_a_draft_waiting_for_a_text_while_a_gate_fails_answers_review() -> None:
    text_block = NarrativeBlock(id="read", title="Text", body="It scores.")
    gate_block = GateBlock(id="gate", checks=["source_states"])
    document = report_of([text_block, gate_block])
    blocks: dict[str, HydratedBlock] = {
        "read": waiting_prose("read"),
        "gate": evaluate_gate(gate_block, [source("base", state="other_build")], [], [], "en", {}),
    }
    draft = draft_for(
        document,
        blocks,
        sources=[source("base", state="other_build")],
    )
    assert draft.next == "review"


@pytest.mark.parametrize(
    ("language", "sentence", "count"),
    [
        ("en", "A check this report runs fails.", "1 part"),
        ("es", "Falla una comprobación de este informe.", "1 parte"),
    ],
)
def test_a_failing_gate_alone_forms_one_group_with_no_reason(
    language: Language, sentence: str, count: str
) -> None:
    block = GateBlock(id="gate", checks=["source_states"])
    failing = [source("base", state="other_build")]
    document = report_of([block])
    blocks: dict[str, HydratedBlock] = {"gate": evaluate_gate(block, failing, [], [], language, {})}
    draft = draft_for(document, blocks, language, failing)
    assert draft.next == "review"
    assert [group.model_dump() for group in draft.groups] == [
        {
            "text": sentence,
            "count": count,
            "parts": [
                {
                    "section_id": "findings",
                    "block_id": "gate",
                    "name": "1 Findings — gate",
                    "reason": None,
                }
            ],
        }
    ]


@pytest.mark.parametrize(
    ("language", "sentence", "count"),
    [
        (
            "en",
            "The title of this block is not shown: it cites a figure the report does not "
            "hold or cannot work out.",
            "1 part",
        ),
        (
            "es",
            "El título de este bloque no se muestra: cita una cifra que el informe no "
            "contiene o no puede calcular.",
            "1 parte",
        ),
    ],
)
def test_a_title_alone_that_does_not_resolve_forms_the_titles_group(
    language: Language, sentence: str, count: str
) -> None:
    block = ContributionBlock(
        id="parts", title="Total {{total:parts}}", alias="base", method_id=GWP.id, by="process"
    )
    held = source("base")
    table = charted(
        block,
        contribution_table(block, held, by_process([2.0, 2.0]), GWP, language),
        {"base": held},
        language,
    )
    document = report_of([block])
    draft = draft_for(document, {"parts": table}, language)
    assert draft.next == "review"
    assert [group.model_dump() for group in draft.groups] == [
        {
            "text": sentence,
            "count": count,
            "parts": [
                {
                    "section_id": "findings",
                    "block_id": "parts",
                    "name": "1 Findings — Total {{total:parts}}",
                    "reason": "total:parts: the report holds no value for total:parts",
                }
            ],
        }
    ]


def test_a_failing_gate_whose_title_does_not_resolve_stands_in_two_groups() -> None:
    block = GateBlock(
        id="gate", title="Consistency check {{total:parts}}", checks=["source_states"]
    )
    failing = [source("base", state="other_build")]
    document = report_of([block])
    blocks: dict[str, HydratedBlock] = {"gate": evaluate_gate(block, failing, [], [], "en", {})}
    draft = draft_for(document, blocks, "en", failing)
    assert draft.next == "review"
    assert [group.model_dump() for group in draft.groups] == [
        {
            "text": (
                "The title of this block is not shown: it cites a figure the report does not "
                "hold or cannot work out."
            ),
            "count": "1 part",
            "parts": [
                {
                    "section_id": "findings",
                    "block_id": "gate",
                    "name": "1 Findings — Consistency check {{total:parts}}",
                    "reason": "total:parts: the report holds no value for total:parts",
                }
            ],
        },
        {
            "text": "A check this report runs fails.",
            "count": "1 part",
            "parts": [
                {
                    "section_id": "findings",
                    "block_id": "gate",
                    "name": "1 Findings — Consistency check {{total:parts}}",
                    "reason": None,
                }
            ],
        },
    ]


def test_a_block_of_two_causes_stands_under_its_first() -> None:
    block = SensitivityBlock(id="two", title="Chart", alias="base", mode="tornado")
    document = report_of([block])
    hydrated = unavailable_table(block, "unavailable", ["method_missing", "no_rows"], "two causes")
    draft = draft_for(document, {"two": hydrated})
    assert [group.model_dump() for group in draft.groups] == [
        {
            "text": "The impact method this figure names is not in the database it reads.",
            "count": "1 part",
            "parts": [
                {
                    "section_id": "findings",
                    "block_id": "two",
                    "name": "1 Findings — Chart",
                    "reason": "two causes",
                }
            ],
        }
    ]


def test_a_draft_states_its_groups_and_next() -> None:
    with pytest.raises(ValidationError):
        Draft(heading="Draft · incomplete", lines=[])
    with pytest.raises(ValidationError):
        Draft(heading="Draft · incomplete", lines=[], next="review")
    with pytest.raises(ValidationError):
        Draft(heading="Draft · incomplete", lines=[], groups=[])


def test_a_part_whose_reason_is_empty_holds_none() -> None:
    block = SensitivityBlock(id="spread", title="Spread", alias="base", mode="tornado")
    document = report_of([block])
    hydrated = unavailable_table(block, "unavailable", ["no_rows"], "")
    draft = draft_for(document, {"spread": hydrated})
    [group] = draft.groups
    [part] = group.parts
    assert part.reason is None


@pytest.mark.parametrize("order", [("read", "spread"), ("spread", "read")])
def test_a_draft_waiting_for_a_text_beside_a_missing_method_answers_review(
    order: tuple[str, str],
) -> None:
    text_block = NarrativeBlock(id="read", title="Text", body="It scores.")
    missing_block = SensitivityBlock(id="spread", title="Spread", alias="base", mode="tornado")
    by_id: dict[str, tuple[ReportBlock, HydratedBlock]] = {
        "read": (text_block, waiting_prose("read")),
        "spread": (
            missing_block,
            unavailable_table(missing_block, "unavailable", ["method_missing"], "no method"),
        ),
    }
    document = report_of([by_id[block_id][0] for block_id in order])
    blocks = {block_id: by_id[block_id][1] for block_id in order}
    assert draft_for(document, blocks).next == "review"
