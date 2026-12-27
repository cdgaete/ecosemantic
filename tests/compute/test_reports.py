from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from ecosemantic.compute.attribution import attribution_table as _attribution_table
from ecosemantic.compute.narrative import placeholders, printed_value, term_value, verify_narrative
from ecosemantic.compute.presentation import (
    DRAFT_INCOMPLETE,
    about_of,
    charted,
    draft_of,
    report_methods,
    sections_of,
)
from ecosemantic.compute.reports import (
    BareNumberFinding,
    BlockCause,
    HydratedHeadline,
    HydratedNarrative,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    IncompleteBlock,
    ListedField,
    MovedFigure,
    MovedSource,
    NarrativeCheck,
    OpenPoint,
    PlaceholderValue,
    ReportCheck,
    SectionItem,
    Side,
    SourceBoundary,
    TableColumn,
    TableRow,
    TextRun,
    cited_side,
    comparison_table,
    evaluate_gate,
    keyed,
    located,
    look_state,
    moved_lines,
    printed_cell,
    report_check,
    row_key,
    sensitivity_table,
    separate_names,
    separate_notes,
    source_table,
    table_layout,
    table_values,
    unavailable_table,
)
from ecosemantic.compute.reports import (
    contribution_table as _contribution_table,
)
from ecosemantic.compute.reports import (
    rollup_table as _rollup_table,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stages import StageInput, StagePart, StageProcess, StageSplit, TakenAway
from ecosemantic.compute.titles import TitleRead, title_of
from ecosemantic.compute.words import WordKey, rendered, report_words, said
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Actor, Method
from ecosemantic.model.refs import (
    BackgroundRef,
    ElementaryFlowRef,
    ForegroundRef,
    LinkedProcessRef,
)
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    GateNotice,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NamedGroup,
    NarrativeBlock,
    ReportDocument,
    ReportedSeparately,
    ReportLogEntry,
    RollupBlock,
    RollupGrouping,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    TakenTemplate,
    TitlePins,
)
from ecosemantic.ports.types import (
    AvoidedPart,
    Cut,
    Decomposition,
    Drawn,
    DrawnCount,
    FlowHotspot,
    Hotspot,
    MonteCarloCategory,
    MonteCarloConfig,
    MonteCarloResult,
    MonteCarloSummary,
    Run,
    Score,
    TreeNode,
)

GWP = Method.of(
    (
        FIXTURE_DATABASE.name,
        "IPCC 2021",
        "climate change: fossil",
        "global warming potential (GWP100)",
    ),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)
WATER = Method.of(
    (
        FIXTURE_DATABASE.name,
        "EF v3.1",
        "water use",
        "user deprivation potential (deprivation-weighted water consumption)",
    ),
    "m3",
    direction=None,
    caveat=None,
)
GWP_LABEL = "Climate change: fossil, GWP100"
WATER_LABEL = "Water use"
GWP_FULL = "IPCC 2021 > climate change: fossil > global warming potential (GWP100)"
WATER_FULL = (
    "EF v3.1 > water use > user deprivation potential (deprivation-weighted water consumption)"
)
OTHER_DATABASE = FIXTURE_DATABASE.model_copy(update={"fingerprint": "ab" * 32})
HASH = "9c1d" + "0" * 60


def source(alias: str = "mix", **fields: object) -> HydratedSource:
    quantity = fields.get("quantity", 1.0)
    if "apart" in fields:
        apart = fields.pop("apart")
        assert apart is None or isinstance(apart, list | tuple)
        stages = [] if apart is None else list(apart)
        fields.setdefault("stages_out", stages)
        fields.setdefault(
            "reported_separately", ReportedSeparately(avoided_products=False, stages=stages)
        )
    held = {
        "alias": alias,
        "label": alias,
        "product_system_id": uuid.uuid5(uuid.NAMESPACE_DNS, alias),
        "content_hash": HASH,
        "short_hash": f"{HASH[:6]}…{HASH[-4:]}",
        "variant": None,
        "quantity": quantity,
        "role": None,
        "metadata": {},
        "name": f"{alias} system",
        "current_hash": HASH,
        "current": True,
        "unit": "kg",
        "reference_product": "widget",
        "database": FIXTURE_DATABASE,
        "state": "ok",
        "reason": None,
        "reported_separately": None,
        "avoided": [],
        "avoided_label": None,
        "stages_out": [],
        "counted": [],
        "counts_avoided": False,
        "separates_avoided": False,
        "decided": True,
    }
    return HydratedSource(**(held | fields))


def _legacy_split(result: ContributionResult, source: HydratedSource) -> StageSplit:
    stages = result.stages or []
    names = set(source.stages_out)
    counted = [part for part in stages if part.stage not in names]
    by_stage = {part.stage: part for part in stages}
    separate = [by_stage[stage] for stage in source.stages_out if stage in by_stage]
    total = sum(part.score for part in counted) if separate else result.total.value
    return StageSplit(
        counted=counted, separate=separate, total=total, avoided=[], counted_avoided=[]
    )


def contribution_table(
    block: ContributionBlock,
    source: HydratedSource,
    result: ContributionResult | StageSplit,
    method: Method,
    language: Language,
    *,
    stage_split: StageSplit | None = None,
) -> HydratedTable:
    if block.by == "stage":
        split = result if isinstance(result, StageSplit) else _legacy_split(result, source)
        return _contribution_table(block, source, split, method, language)
    assert isinstance(result, ContributionResult)
    return _contribution_table(block, source, result, method, language, stage_split=stage_split)


def rollup_table(
    block: RollupBlock,
    sources: dict[str, HydratedSource],
    decomposed: dict[str, ContributionResult | StageSplit],
    method: Method | None,
    language: Language,
) -> HydratedTable:
    splits = {
        alias: value if isinstance(value, StageSplit) else _legacy_split(value, sources[alias])
        for alias, value in decomposed.items()
        if alias in block.aliases and alias in sources
    }
    return _rollup_table(block, sources, splits, method, language)


def attribution_table(
    block: AttributionBlock,
    base: HydratedSource,
    other: HydratedSource,
    base_split: ContributionResult | StageSplit,
    other_split: ContributionResult | StageSplit,
    method: Method,
    language: Language,
) -> HydratedTable:
    if isinstance(base_split, ContributionResult):
        base_split = _legacy_split(base_split, base)
    if isinstance(other_split, ContributionResult):
        other_split = _legacy_split(other_split, other)
    return _attribution_table(block, base, other, base_split, other_split, method, language)


def score(value: float, method: Method = GWP) -> Score:
    return Score(value=value, unit=method.unit, method_id=method.id)


def stage_part(
    stage: str | None,
    part: float,
    total: float,
    direct: float = 0.0,
    inputs: tuple[StageInput, ...] = (),
) -> StagePart:
    return StagePart(
        stage=stage,
        score=part,
        fraction=part / total,
        processes=[
            StageProcess(
                ref=ForegroundRef(code=f"{stage or 'base'}-process"),
                name=f"{stage or 'base'} process",
                location="GLO",
                score=part,
                fraction=part / total,
                direct=direct,
                inputs=list(inputs),
            )
        ],
    )


def stage_input(name: str, part: float, total: float, ref: object = None) -> StageInput:
    return StageInput(
        kind="process",
        ref=ref if ref is not None else BackgroundRef(database="ei", id=name),
        name=name,
        location="RER",
        score=part,
        fraction=part / total,
    )


def staged(total: float, parts: list[StagePart], method: Method = GWP) -> ContributionResult:
    return ContributionResult(
        database=FIXTURE_DATABASE,
        by="stage",
        method=method,
        total=score(total, method),
        credit_loops=[],
        stages=parts,
    )


def test_a_row_key_slugs_the_identifier_and_falls_back_to_row() -> None:
    assert row_key("Steel, low-alloy") == "steel_low_alloy"
    assert row_key("electricity/medium voltage") == "electricity_medium_voltage"
    assert row_key("steel_low_alloy") == "steel_low_alloy"
    assert row_key("...") == "row"
    assert row_key("") == "row"


def test_a_cell_prints_as_its_column_states_it() -> None:
    share = TableColumn(key="share", label="share", short_label="share", unit="%")
    score_column = TableColumn(key="score", label="score", short_label="score", unit="kg")
    level = TableColumn(key="level", label="level", short_label="level")
    draws = TableColumn(key="n", label="draws", short_label="draws")
    hashed = TableColumn(key="content_hash", label="hash", short_label="hash")
    assert printed_cell(37.142, share, 3, "en") == "37.1\u202f%"
    assert printed_cell(1.8476, score_column, 3, "en") == "1.85"
    assert printed_cell(3.0, level, 3, "en") == "3"
    assert printed_cell(6.0, draws, 3, "en") == "6"
    assert printed_cell(HASH, hashed, 3, "en") == HASH
    assert printed_cell("Alpha", score_column, 3, "en") == "Alpha"
    assert printed_cell(None, score_column, 3, "en") == ""


def test_a_table_refuses_a_row_that_prints_no_cell_of_its_columns() -> None:
    columns = [TableColumn(key="score", label="score", short_label="score", unit="kg")]
    with pytest.raises(ValidationError, match=r"row 'a' holds 1 cells and 0 printed"):
        HydratedTable(
            kind="portfolio_rollup",
            id="roll",
            title="Roll-up",
            state="ok",
            columns=columns,
            rows=[TableRow(key="a", label="a", cells=[1.0], printed=[])],
        )


def test_a_table_refuses_a_row_whose_cells_do_not_fill_its_columns() -> None:
    columns = [
        TableColumn(key="score", label="score", short_label="score", unit="kg"),
        TableColumn(key="share", label="share", short_label="share", unit="%"),
    ]
    with pytest.raises(
        ValidationError, match=r"row 'a' holds 1 cells and 1 printed cells where its 2 columns"
    ):
        HydratedTable(
            kind="portfolio_rollup",
            id="roll",
            title="Roll-up",
            state="ok",
            columns=columns,
            rows=[TableRow(key="a", label="a", cells=[1.0], printed=["1.00"])],
        )


def test_a_table_that_is_ok_holds_no_cause_and_one_that_is_not_holds_one() -> None:
    with pytest.raises(ValidationError, match=r"table 't' is ok and names the causes"):
        HydratedTable(kind="contribution", id="t", title="", state="ok", causes=["no_rows"])
    with pytest.raises(ValidationError, match=r"table 't' is unavailable and names no cause"):
        HydratedTable(kind="contribution", id="t", title="", state="unavailable", reason="x")


def test_a_table_that_names_a_cause_must_state_its_reason() -> None:
    with pytest.raises(ValidationError, match=r"table 't' names the causes"):
        HydratedTable(
            kind="contribution", id="t", title="", state="unavailable", causes=["no_rows"]
        )


def test_each_row_of_a_shared_key_takes_its_suffix_after_the_first() -> None:
    rows = [
        TableRow(key="coal", label="first", cells=[1.0], printed=["1.00"]),
        TableRow(key="gas", label="alone", cells=[2.0], printed=["2.00"]),
        TableRow(key="coal", label="second", cells=[3.0], printed=["3.00"]),
        TableRow(key="coal", label="third", cells=[4.0], printed=["4.00"]),
    ]
    assert [(row.key, row.label) for row in keyed(rows)] == [
        ("coal", "first"),
        ("gas", "alone"),
        ("coal_2", "second"),
        ("coal_3", "third"),
    ]
    assert [row.printed for row in keyed(rows)] == [["1.00"], ["2.00"], ["3.00"], ["4.00"]]


def test_a_tree_walks_itself_and_every_node_beneath_it_depth_first() -> None:
    leaf = TreeNode(name="leaf", location=None, score=1.0, fraction=0.25, level=2)
    branch = TreeNode(
        name="branch", location=None, score=2.0, fraction=0.5, level=1, children=[leaf]
    )
    root = TreeNode(name="root", location="CH", score=4.0, fraction=1.0, level=0, children=[branch])
    assert [node.name for node in root.walk()] == ["root", "branch", "leaf"]
    assert [node.level for node in leaf.walk()] == [2]


def test_an_unavailable_table_states_why_and_carries_no_rows() -> None:
    block = ContributionBlock(id="sankey", alias="mix", method_id=GWP.id, by="sankey")
    table = unavailable_table(
        block,
        "not_available",
        ["outside_the_engine"],
        "a sankey is a calculation the calculation port does not offer",
    )
    assert (table.kind, table.id, table.state) == ("contribution", "sankey", "not_available")
    assert table.causes == ["outside_the_engine"]
    assert table.rows == [] and table.columns == [] and table.missing == []
    assert table.reason == "a sankey is a calculation the calculation port does not offer"


def test_a_comparison_scales_each_cell_by_its_source_quantity() -> None:
    block = ComparisonBlock(
        id="mix", title="Mix", aliases=["a", "b"], method_ids=[GWP.id, WATER.id]
    )
    sources = {"a": source("a", quantity=2.0, name="Alpha"), "b": source("b", name=None)}
    scores = {
        "a": {GWP.id: score(1.5), WATER.id: score(2.0, WATER)},
        "b": {GWP.id: score(2.5), WATER.id: score(5.0, WATER)},
    }
    table = comparison_table(block, sources, scores, {GWP.id: GWP, WATER.id: WATER}, "en")
    assert [(column.key, column.label, column.unit) for column in table.columns] == [
        (GWP.id, GWP_FULL, "kg CO2-Eq"),
        (WATER.id, WATER_FULL, "m3"),
    ]
    assert [column.short_label for column in table.columns] == [GWP_LABEL, WATER_LABEL]
    assert [(row.key, row.label) for row in table.rows] == [("a", "a"), ("b", "b")]
    assert table.rows[0].cells == [3.0, 4.0]
    assert table.rows[0].printed == ["3.00", "4.00"]
    assert table.rows[1].cells == [2.5, 5.0]
    assert (table.state, table.missing, table.reason) == ("ok", [], None)


def test_a_comparison_labels_its_rows_by_case_and_its_columns_by_indicator() -> None:
    block = ComparisonBlock(id="mix", aliases=["base", "ppa"], method_ids=[GWP.id])
    shared = uuid.uuid5(uuid.NAMESPACE_DNS, "copper cathode")
    sources = {
        "base": source("base", product_system_id=shared, label="base"),
        "ppa": source("ppa", product_system_id=shared, label="PPA solar 60%"),
    }
    scores = {"base": {GWP.id: score(1.0)}, "ppa": {GWP.id: score(2.0)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP}, "en")
    assert [row.label for row in table.rows] == ["base", "PPA solar 60%"]
    assert [(column.short_label, column.label) for column in table.columns] == [
        (GWP_LABEL, GWP_FULL)
    ]


def test_a_block_prints_its_cells_and_its_note_s_total_to_its_digits() -> None:
    comparison = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id], digits=2)
    table = comparison_table(
        comparison,
        {"a": source("a")},
        {"a": {GWP.id: score(4.567)}},
        {GWP.id: GWP},
        "en",
    )
    assert table.rows[0].printed == ["4.6"]
    parts = ContributionBlock(id="parts", alias="a", method_id=GWP.id, by="process", digits=2)
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.9657),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="widget"), 4.9657, 1.0)],
        cut=no_cut(),
    )
    contribution = contribution_table(parts, source("a"), result, GWP, "en")
    assert contribution.rows[0].printed[0] == "5.0"
    document = ReportDocument(
        id=uuid.UUID(int=3),
        title="Study",
        sources=[
            SourceRef(
                alias="a",
                product_system_id=uuid.uuid5(uuid.NAMESPACE_DNS, "a"),
                content_hash=HASH,
            )
        ],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[parts])],
    )
    [section] = sections_of(
        document,
        {parts.id: contribution},
        {"a": source("a")},
        {GWP.id: GWP},
        "en",
        titles_of(document),
    )
    [item] = section.items
    assert item.footnote == (
        "Total 5.0 kg CO2-Eq · IPCC 2021: Climate change: fossil, GWP100 · fixture"
    )


@pytest.mark.parametrize("digits", [0, 7])
def test_a_block_refuses_more_or_fewer_figures_than_one_to_six(digits: int) -> None:
    assert ComparisonBlock(id="c", aliases=["a"], method_ids=[GWP.id], digits=6).digits == 6
    assert RollupBlock(id="r", aliases=["a"], method_id=GWP.id, by="source").digits == 3
    with pytest.raises(ValidationError):
        ComparisonBlock(id="c", aliases=["a"], method_ids=[GWP.id], digits=digits)
    with pytest.raises(ValidationError):
        RollupBlock(id="r", aliases=["a"], method_id=GWP.id, by="source", digits=digits)
    with pytest.raises(ValidationError):
        ContributionBlock(id="p", alias="a", method_id=GWP.id, by="process", digits=digits)
    with pytest.raises(ValidationError):
        AttributionBlock(id="d", base_alias="a", other_alias="b", method_id=GWP.id, digits=digits)
    with pytest.raises(ValidationError):
        SensitivityBlock(id="s", alias="a", mode="tornado", digits=digits)


def test_a_comparison_states_a_method_it_knows_no_name_for() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=["m_0123456789"])
    table = comparison_table(block, {"a": source("a")}, {"a": {}}, {}, "en")
    assert [(column.short_label, column.label, column.unit) for column in table.columns] == [
        ("m_0123456789", "m_0123456789", None)
    ]
    assert table.rows[0].cells == [None]
    assert table.missing == ["a:m_0123456789"]
    assert table.state == "unavailable"


def test_two_methods_of_one_short_label_are_told_apart_in_a_comparison() -> None:
    other = Method.of(
        (
            FIXTURE_DATABASE.name,
            "EF v3.1",
            "climate change: fossil",
            "global warming potential (GWP100)",
        ),
        "kg CO2-Eq",
        direction=None,
        caveat=None,
    )
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id, other.id])
    scores = {"a": {GWP.id: score(1.5), other.id: score(2.5, other)}}
    table = comparison_table(
        block, {"a": source("a")}, scores, {GWP.id: GWP, other.id: other}, "en"
    )
    assert [column.short_label for column in table.columns] == [
        f"{GWP_LABEL} (IPCC 2021)",
        f"{GWP_LABEL} (EF v3.1)",
    ]


def test_a_comparison_names_each_source_state_and_each_score_it_lacks() -> None:
    block = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id, WATER.id])
    sources = {"a": source("a"), "b": source("b", state="variant_stale")}
    scores = {"a": {GWP.id: score(1.5)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP, WATER.id: WATER}, "en")
    assert table.rows[0].cells == [1.5, None]
    assert table.rows[1].cells == [None, None]
    assert table.missing == [f"a:{WATER.id}"]
    assert table.state == "partial"
    assert table.reason is not None
    assert f"a:{WATER.id}" in table.reason and "b is variant_stale" in table.reason


def test_a_comparison_no_source_could_be_read_for_is_unavailable() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id])
    table = comparison_table(
        block, {"a": source("a", state="system_missing")}, {}, {GWP.id: GWP}, "en"
    )
    assert table.state == "unavailable"
    assert table.rows[0].cells == [None]
    assert table.missing == []
    assert table.reason == "a is system_missing"


def test_a_comparison_names_an_unread_source_and_a_missing_score_in_the_order_found() -> None:
    block = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id, WATER.id])
    sources = {"a": source("a", state="system_missing"), "b": source("b")}
    scores = {"b": {GWP.id: score(2.5)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP, WATER.id: WATER}, "en")
    assert (table.state, table.causes) == ("partial", ["source_unread", "score_missing"])


def test_a_comparison_and_a_rollup_note_what_each_source_leaves_out() -> None:
    block = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id])
    sources = {
        "a": source("a", label="All stages", apart=[]),
        "b": source("b", label="Fewer stages", apart=["D"]),
    }
    scores = {"a": {GWP.id: score(4.0)}, "b": {GWP.id: score(2.0)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP}, "en")
    expected = [
        said("counts_every_stage", "en", source="All stages"),
        said("separate_note_source", "en", source="Fewer stages", stages="D"),
    ]
    assert table.notes == expected
    roll = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    decomposed = {
        "a": staged(4.0, [stage_part("use", 4.0, 4.0)]),
        "b": staged(2.0, [stage_part("use", 2.0, 2.0)]),
    }
    rolled = rollup_table(roll, sources, decomposed, GWP, "en")
    assert rolled.notes[-2:] == expected
    assert rolled.separate == ["D"]


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "All stages counts every stage and its avoided products."),
        ("es", "All stages cuenta todas las etapas y sus productos evitados."),
    ],
)
def test_a_comparison_says_when_a_source_counts_its_avoided_products(
    language: Language, expected: str
) -> None:
    block = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id])
    sources = {
        "a": source("a", label="All stages", apart=[], counts_avoided=True),
        "b": source("b", label="Fewer stages", apart=["D"]),
    }
    scores = {"a": {GWP.id: score(4.0)}, "b": {GWP.id: score(2.0)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP}, language)
    assert table.notes[0] == expected


def test_a_comparison_scales_each_cell_by_its_quantity() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id])
    sources = {"a": source("a", quantity=0.25)}
    table = comparison_table(block, sources, {"a": {GWP.id: score(4.0)}}, {GWP.id: GWP}, "en")
    assert table.rows[0].cells == [pytest.approx(1.0)]


def test_a_comparison_and_a_rollup_note_each_unit_its_sources_are_stated_per() -> None:
    block = ComparisonBlock(id="mix", aliases=["a", "b", "c"], method_ids=[GWP.id])
    sources = {
        "a": source("a", label="Kilos", unit="kilogram"),
        "b": source("b", label="Metres", unit="cubic meter"),
        "c": source("c", label="Also kilos", unit="kilogram"),
    }
    scores = {
        "a": {GWP.id: score(4.0)},
        "b": {GWP.id: score(2.0)},
        "c": {GWP.id: score(1.0)},
    }
    table = comparison_table(block, sources, scores, {GWP.id: GWP}, "en")
    assert table.notes == ["Stated per kg: Kilos, Also kilos.", "Stated per m3: Metres."]
    spanish = comparison_table(block, sources, scores, {GWP.id: GWP}, "es")
    assert spanish.notes == [
        "Expresado por kg: Kilos, Also kilos.",
        "Expresado por m3: Metres.",
    ]
    roll = RollupBlock(id="roll", aliases=["a", "b", "c"], method_id=GWP.id, by="source")
    decomposed = {alias: staged(4.0, [stage_part("use", 4.0, 4.0)]) for alias in sources}
    rolled = rollup_table(roll, sources, decomposed, GWP, "en")
    assert rolled.notes[-2:] == table.notes


def test_a_rollup_scales_each_source_by_its_quantity() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {
        "a": source("a", quantity=0.5),
        "b": source("b", quantity=1.5),
    }
    decomposed = {
        "a": staged(4.0, [stage_part("use", 4.0, 4.0)]),
        "b": staged(6.0, [stage_part("use", 6.0, 6.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert table.total == pytest.approx(11.0)
    assert [row.cells[0] for row in table.rows] == [pytest.approx(2.0), pytest.approx(9.0)]


def test_a_rollup_by_stage_direct_and_role_scales_each_source_by_its_quantity() -> None:
    sources = {
        "a": source("a", role="base", quantity=0.5),
        "b": source("b", role="alt", quantity=1.5),
    }
    decomposed = {
        "a": staged(
            4.0,
            [
                stage_part("use", 3.0, 4.0, direct=1.0, inputs=(stage_input("steel", 2.0, 4.0),)),
                stage_part("end", 1.0, 4.0, direct=0.5, inputs=(stage_input("steel", 0.5, 4.0),)),
            ],
        ),
        "b": staged(
            6.0,
            [
                stage_part("use", 4.0, 6.0, direct=2.0, inputs=(stage_input("steel", 2.0, 6.0),)),
                stage_part("end", 2.0, 6.0, direct=1.0, inputs=(stage_input("steel", 1.0, 6.0),)),
            ],
        ),
    }
    stages = rollup_table(
        RollupBlock(id="stages", aliases=["a", "b"], method_id=GWP.id, by="stage"),
        sources,
        decomposed,
        GWP,
        "en",
    )
    assert stages.total == pytest.approx(11.0)
    assert [(row.key, row.cells[0]) for row in stages.rows] == [
        ("use", pytest.approx(7.5)),
        ("end", pytest.approx(3.5)),
    ]
    roles = rollup_table(
        RollupBlock(id="roles", aliases=["a", "b"], method_id=GWP.id, by="role"),
        sources,
        decomposed,
        GWP,
        "en",
    )
    assert [(row.key, row.cells[0]) for row in roles.rows] == [
        ("base", pytest.approx(2.0)),
        ("alt", pytest.approx(9.0)),
    ]
    direct = rollup_table(
        RollupBlock(id="direct", aliases=["a", "b"], method_id=GWP.id, by="direct_vs_upstream"),
        sources,
        decomposed,
        GWP,
        "en",
    )
    assert direct.total == pytest.approx(11.0)
    assert [(row.key, row.cells[0]) for row in direct.rows] == [
        ("direct", pytest.approx(5.25)),
        ("linked", pytest.approx(0.0)),
        ("background", pytest.approx(5.75)),
    ]


def test_a_contribution_scales_every_amount_by_quantity_and_keeps_each_share() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = staged(
        4.0, [stage_part("A", 3.0, 4.0), stage_part("B", 1.0, 4.0), stage_part("D", -2.0, 4.0)]
    )
    plain = contribution_table(block, source("mix"), result, GWP, "en")
    held = source("mix", quantity=0.5, unit="kg")
    scaled = contribution_table(block, held, result, GWP, "en")
    assert scaled.total == pytest.approx(plain.total * 0.5)
    assert [row.cells[1] for row in scaled.rows] == [row.cells[1] for row in plain.rows]
    assert [row.cells[0] for row in scaled.rows] == [
        pytest.approx(row.cells[0] * 0.5) for row in plain.rows
    ]


def test_a_sensitivity_table_scales_its_figures_by_quantity_and_leaves_the_draw_count() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category(GWP, 4.2)], [GWP])
    table = sensitivity_table(block, source("mix", quantity=0.5), run, "en")
    assert table.rows[0].cells == [pytest.approx(2.1), pytest.approx(2.0), pytest.approx(2.2), 6.0]


def test_a_comparison_and_a_rollup_whose_sources_count_every_stage_note_nothing() -> None:
    block = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id])
    sources = {
        "a": source("a", label="All stages", apart=[]),
        "b": source("b", label="Other", apart=[]),
    }
    scores = {"a": {GWP.id: score(4.0)}, "b": {GWP.id: score(2.0)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP}, "en")
    assert table.notes == []
    roll = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    decomposed = {
        "a": staged(4.0, [stage_part("use", 4.0, 4.0)]),
        "b": staged(2.0, [stage_part("use", 2.0, 2.0)]),
    }
    rolled = rollup_table(roll, sources, decomposed, GWP, "en")
    assert rolled.notes == [said("line_plain", "en")]


def test_a_comparison_change_note_names_read_sources_alone() -> None:
    block = ComparisonBlock(
        id="mix",
        show_as="chart",
        aliases=["base", "fewer", "gone"],
        method_ids=[GWP.id],
        base="base",
    )
    sources = {
        "base": source("base", label="Base", counted=["A1-A3", "D"]),
        "fewer": source("fewer", label="Fewer", apart=["D"], counted=["A1-A3"]),
        "gone": source(
            "gone",
            label="Gone",
            state="system_missing",
            unit=None,
            counted=[],
        ),
    }
    table = charted(
        block,
        comparison_table(block, sources, {"base": {GWP.id: score(2.0)}}, {GWP.id: GWP}, "en"),
        sources,
        "en",
    )
    assert table.notes[-1] == said("comparison_no_change", "en", base="Base", sources="Fewer")


def test_a_comparison_of_sources_of_different_units_prints_no_change() -> None:
    block = ComparisonBlock(
        id="mix",
        show_as="chart",
        aliases=["base", "other"],
        method_ids=[GWP.id],
        base="base",
    )
    sources = {
        "base": source("base", label="Base", unit="kg"),
        "other": source("other", label="Other", unit="m3"),
    }
    table = charted(
        block,
        comparison_table(
            block,
            sources,
            {"base": {GWP.id: score(2.0)}, "other": {GWP.id: score(1.0)}},
            {GWP.id: GWP},
            "en",
        ),
        sources,
        "en",
    )
    assert said("comparison_no_change", "en", base="Base", sources="Other") in table.notes


def test_a_comparison_change_note_is_absent_when_its_base_was_not_read() -> None:
    block = ComparisonBlock(id="mix", aliases=["base", "fewer"], method_ids=[GWP.id], base="base")
    sources = {
        "base": source("base", label="Base", state="system_missing", unit=None, counted=[]),
        "fewer": source("fewer", label="Fewer", apart=["D"], counted=["A1-A3"]),
    }
    table = comparison_table(block, sources, {}, {GWP.id: GWP}, "en")
    assert all("No change against" not in note for note in table.notes)


def test_a_rollup_by_source_states_each_total_and_its_share() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {"a": source("a"), "b": source("b", quantity=2.0)}
    decomposed = {
        "a": staged(4.0, [stage_part("use", 4.0, 4.0)]),
        "b": staged(6.0, [stage_part("use", 6.0, 6.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert table.method_id == GWP.id and table.total == 16.0
    assert [(column.key, column.unit) for column in table.columns] == [
        ("score", "kg CO2-Eq"),
        ("share", "%"),
    ]
    assert [(row.key, row.label, row.cells) for row in table.rows] == [
        ("a", "a", [4.0, 25.0]),
        ("b", "b", [12.0, 75.0]),
    ]
    assert (table.state, table.reason) == ("ok", None)


def test_a_rollup_over_a_source_with_stages_reported_separately_sums_only_what_it_counts() -> None:
    sources = {
        "a": source("a", label="Viga", apart=["D"]),
    }
    decomposed = {
        "a": staged(
            2.0,
            [
                stage_part("A", 3.0, 2.0, direct=2.0, inputs=(stage_input("steel", 1.0, 2.0),)),
                stage_part("B", 1.0, 2.0, direct=0.5, inputs=(stage_input("steel", 0.5, 2.0),)),
                stage_part("D", -2.0, 2.0, direct=-1.0, inputs=(stage_input("steel", -1.0, 2.0),)),
            ],
        ),
    }
    for by in ("source", "role", "stage", "direct_vs_upstream"):
        block = RollupBlock(id=f"roll_{by}", aliases=["a"], method_id=GWP.id, by=by)
        table = rollup_table(block, sources, decomposed, GWP, "en")
        assert table.total == pytest.approx(4.0), by
        if by == "stage":
            assert [row.key for row in table.rows] == ["a", "b"]
            assert [row.cells for row in table.rows] == [[3.0, 75.0], [1.0, 25.0]]
        elif by == "direct_vs_upstream":
            assert sum(row.cells[0] for row in table.rows) == pytest.approx(4.0)
        else:
            assert [row.cells[0] for row in table.rows] == [4.0]
            assert [row.cells[1] for row in table.rows] == [100.0]
        assert table.separate == ["D"]
        assert table.notes[-1] == "Reported separately for Viga: D."


def test_a_rollup_by_role_sums_its_sources_and_names_one_with_no_role() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b", "c"], method_id=GWP.id, by="role")
    sources = {
        "a": source("a", role="baseline"),
        "b": source("b", role="alternative", quantity=2.0),
        "c": source("c", role="baseline"),
    }
    decomposed = {
        "a": staged(1.0, [stage_part("use", 1.0, 1.0)]),
        "b": staged(2.0, [stage_part("use", 2.0, 2.0)]),
        "c": staged(3.0, [stage_part("use", 3.0, 3.0)]),
        "d": staged(9.0, [stage_part("use", 9.0, 9.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [(row.key, row.label, row.cells) for row in table.rows] == [
        ("baseline", "baseline", [4.0, 50.0]),
        ("alternative", "alternative", [4.0, 50.0]),
    ]
    assert table.total == 8.0
    assert table.state == "ok"
    assert table.reason is None


def test_a_rollup_by_role_gives_the_sources_of_no_role_a_row_of_their_own() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b", "c"], method_id=GWP.id, by="role")
    sources = {"a": source("a", role="baseline"), "b": source("b"), "c": source("c")}
    decomposed = {
        "a": staged(1.0, [stage_part("use", 1.0, 1.0)]),
        "b": staged(3.0, [stage_part("use", 3.0, 3.0)]),
        "c": staged(4.0, [stage_part("use", 4.0, 4.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [(row.key, row.label) for row in table.rows] == [
        ("baseline", "baseline"),
        ("no_role", "no role"),
    ]
    # the rows add up to the total, so the shares sum to 100
    assert [row.cells for row in table.rows] == [[1.0, 12.5], [7.0, 87.5]]
    assert table.total == 8.0
    assert (table.state, table.causes, table.reason) == ("ok", [], None)


def test_a_rollup_by_stage_sums_each_stage_in_the_order_the_sources_meet_them() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {"a": source("a"), "b": source("b", quantity=2.0)}
    decomposed = {
        "a": staged(4.0, [stage_part("Use phase", 3.0, 4.0), stage_part(None, 1.0, 4.0)]),
        "b": staged(6.0, [stage_part("end of life", 2.0, 6.0), stage_part("Use phase", 4.0, 6.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [(row.key, row.label) for row in table.rows] == [
        ("use_phase", "Use phase"),
        ("end_of_life", "end of life"),
        ("no_stage", "no stage"),
    ]
    assert [row.cells[0] for row in table.rows] == [3.0 + 8.0, 4.0, 1.0]
    assert table.total == 16.0
    assert table.rows[0].cells == [11.0, pytest.approx(68.75)]


def test_a_ranked_rollup_by_stage_puts_the_largest_first_and_no_stage_last() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage", order="ranked")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {
        "a": staged(10.0, [stage_part("small", 2.0, 10.0), stage_part(None, 1.0, 10.0)]),
        "b": staged(10.0, [stage_part("large", 7.0, 10.0), stage_part("small", 3.0, 10.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [row.key for row in table.rows] == ["large", "small", "no_stage"]
    assert [row.cells[0] for row in table.rows] == [7.0, 5.0, 1.0]


def test_a_ranked_order_is_refused_on_a_block_not_by_stage() -> None:
    with pytest.raises(ValidationError, match="takes no ranked order"):
        ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process", order="ranked")
    with pytest.raises(ValidationError, match="takes no ranked order"):
        RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="source", order="ranked")


def test_a_rollup_splits_the_total_into_direct_linked_and_background_parts() -> None:
    linked = LinkedProcessRef(product_system_id=uuid.UUID(int=7), at_hash="e" * 64, code="part")
    block = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="direct_vs_upstream")
    sources = {"a": source("a", quantity=2.0)}
    decomposed = {
        "a": staged(
            4.0,
            [
                stage_part(
                    "use",
                    4.0,
                    4.0,
                    direct=1.0,
                    inputs=(stage_input("steel", 2.0, 4.0), stage_input("part", 1.0, 4.0, linked)),
                )
            ],
        )
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [(row.key, row.label) for row in table.rows] == [
        ("direct", "direct"),
        ("linked", "linked systems"),
        ("background", "background"),
    ]
    assert [row.cells[0] for row in table.rows] == [2.0, 2.0, 4.0]
    assert sum(row.cells[0] for row in table.rows) == table.total


def test_a_rollup_counts_a_same_system_input_with_the_sources_own_processes() -> None:
    block = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="direct_vs_upstream")
    sources = {"a": source("a")}
    decomposed = {
        "a": staged(
            4.5,
            [
                stage_part(
                    "use",
                    4.5,
                    4.5,
                    direct=1.0,
                    inputs=(
                        stage_input("steel", 2.0, 4.5),
                        stage_input(
                            "part",
                            1.0,
                            4.5,
                            LinkedProcessRef(
                                product_system_id=uuid.UUID(int=7), at_hash="e" * 64, code="part"
                            ),
                        ),
                        stage_input("credit", 0.5, 4.5, ForegroundRef(code="credit")),
                    ),
                )
            ],
        )
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [(row.key, row.cells[0]) for row in table.rows] == [
        ("direct", 1.5),
        ("linked", 1.0),
        ("background", 2.0),
    ]
    assert sum(row.cells[0] for row in table.rows) == table.total


def test_a_rollup_states_unavailable_without_a_method_or_a_source_it_could_score() -> None:
    without_method = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="source")
    sources = {"a": source("a")}
    table = rollup_table(without_method, sources, {"a": staged(4.0, [])}, None, "en")
    assert (table.state, table.rows) == ("unavailable", [])
    assert table.reason is not None and GWP.id in table.reason
    unscored = rollup_table(
        without_method, {"a": source("a", state="database_missing")}, {}, GWP, "en"
    )
    assert (unscored.state, unscored.rows, unscored.total) == ("unavailable", [], None)
    assert unscored.reason == "a is database_missing"


def test_a_rollup_over_a_total_of_zero_states_no_share() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {"a": staged(0.0, []), "b": staged(0.0, [])}
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [row.cells for row in table.rows] == [[0.0, None], [0.0, None]]
    assert table.total == 0.0 and table.state == "partial"
    assert table_values(block, table, {GWP.id: GWP}, sources) == {
        "total:roll": PlaceholderValue(
            key="total:roll",
            value=0.0,
            unit="kg CO2-Eq",
            method_id=GWP.id,
            family="fixture, IPCC 2021",
            sides=[
                Side(
                    source="a",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                ),
                Side(
                    source="b",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                ),
            ],
        ),
        "part:roll:a": PlaceholderValue(
            key="part:roll:a",
            value=0.0,
            unit="kg CO2-Eq",
            method_id=GWP.id,
            family="fixture, IPCC 2021",
            sides=[
                Side(
                    source="a",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "part:roll:b": PlaceholderValue(
            key="part:roll:b",
            value=0.0,
            unit="kg CO2-Eq",
            method_id=GWP.id,
            family="fixture, IPCC 2021",
            sides=[
                Side(
                    source="b",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }


def test_a_rollup_of_two_sources_one_unread_is_partial_and_sums_the_other() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {"a": source("a", state="system_missing"), "b": source("b")}
    read = staged(4.0, [stage_part("use", 4.0, 4.0)])
    table = rollup_table(block, sources, {"b": read}, GWP, "en")
    assert (table.state, table.causes) == ("partial", ["source_unread"])
    assert table.total == read.total.value
    assert [(row.key, row.cells) for row in table.rows] == [("b", [4.0, 100.0])]
    values = table_values(block, table, {GWP.id: GWP}, sources)
    assert values["total:roll"].sides == [
        Side(source="b", stages_out=[], counted=[], counts_avoided=False, separates_avoided=False)
    ]


def test_a_rollup_with_no_source_read_or_no_method_is_unavailable_with_its_cause() -> None:
    block = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="source")
    none_read = rollup_table(block, {"a": source("a", state="database_missing")}, {}, GWP, "en")
    assert (none_read.state, none_read.causes) == ("unavailable", ["source_unread"])
    read = {"a": staged(4.0, [stage_part("use", 4.0, 4.0)])}
    no_method = rollup_table(block, {"a": source("a")}, read, None, "en")
    assert (no_method.state, no_method.causes) == ("unavailable", ["method_missing"])


def test_a_share_of_a_total_of_zero_makes_the_table_partial_with_share_undefined() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    decomposed = {"a": staged(0.0, []), "b": staged(0.0, [])}
    table = rollup_table(block, {"a": source("a"), "b": source("b")}, decomposed, GWP, "en")
    assert (table.state, table.causes) == ("partial", ["share_undefined"])


def test_a_table_with_no_row_is_unavailable_with_no_rows() -> None:
    block = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="stage")
    table = rollup_table(block, {"a": source("a")}, {"a": staged(4.0, [])}, GWP, "en")
    assert (table.state, table.causes) == ("unavailable", ["no_rows"])


def hotspot(
    ref: object,
    part: float,
    fraction: float | None,
    name: str = "steel production",
    location: str | None = "RER",
) -> Hotspot:
    return Hotspot(
        rank=1,
        ref=ref,
        name=name,
        location=location,
        reference_product="steel",
        score=part,
        fraction=fraction,
    )


def no_cut() -> Cut:
    return Cut(
        cutoff=0.0,
        below=0,
        below_burdens=0.0,
        below_credits=0.0,
        unlisted=0,
        unlisted_burdens=0.0,
        unlisted_credits=0.0,
    )


def test_a_contribution_over_processes_keys_each_hotspot_and_reads_its_share() -> None:
    linked = LinkedProcessRef(product_system_id=uuid.UUID(int=7), at_hash="e" * 64, code="part")
    background = BackgroundRef(database="ei", id="d2f8a1c0-0000-4000-8000-000000000000")
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[
            hotspot(ForegroundRef(code="Steel, low-alloy"), 1.0, 0.25),
            hotspot(ForegroundRef(code="steel low alloy"), 0.5, 0.125, name="steel, second"),
            hotspot(background, 1.5, 0.375, name="transport"),
            hotspot(linked, 1.0, 0.25, name="part"),
        ],
        cut=Cut(
            cutoff=0.01,
            below=1,
            below_burdens=0.0,
            below_credits=-0.2,
            unlisted=1,
            unlisted_burdens=0.1,
            unlisted_credits=0.0,
        ),
    )
    table = contribution_table(block, source("mix", quantity=2.0), result, GWP, "en")
    assert [column.key for column in table.columns] == ["score", "share"]
    assert [column.unit for column in table.columns] == ["kg CO2-Eq", "%"]
    assert [(row.key, row.label) for row in table.rows] == [
        ("steel_low_alloy", "steel production [RER]"),
        ("steel_low_alloy_2", "steel, second [RER]"),
        ("d2f8a1c0_0000_4000_8000_000000000000", "transport [RER]"),
        ("00000000_0000_0000_0000_000000000007_part", "part [RER]"),
        ("rest", "Rest"),
    ]
    assert table.rows[0].cells == [2.0, 25.0]
    assert table.rows[4].cells == [pytest.approx(-0.2), pytest.approx(-2.5)]
    assert table.total == 8.0 and table.method_id == GWP.id
    assert table.state == "ok"


def test_a_contribution_leaves_the_location_out_where_a_hotspot_states_none() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(1.0),
        credit_loops=[],
        processes=[
            hotspot(ForegroundRef(code="widget"), 1.0, 0.4, name="widget", location=None),
        ],
        cut=no_cut(),
    )
    table = contribution_table(block, source(), result, GWP, "en")
    assert [row.label for row in table.rows] == ["widget"]
    assert [row.key for row in table.rows] == ["widget"]
    assert [row.cells[1] for row in table.rows] == [40.0]
    bare = result.model_copy(
        update={
            "processes": [hotspot(ForegroundRef(code="widget"), 1.0, None, "widget")],
            "cut": None,
        }
    )
    assert contribution_table(block, source(), bare, GWP, "en").state == "partial"
    assert [row.key for row in contribution_table(block, source(), bare, GWP, "en").rows] == [
        "widget"
    ]


def test_a_contribution_with_a_credit_states_share_unprinted_and_stays_ok() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = staged(
        2.0,
        [
            stage_part("mining", 3.0, 2.0),
            stage_part("use", 1.0, 2.0),
            stage_part("end", -2.0, 2.0),
        ],
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], ["share"])
    assert table.notes[:2] == [said("line_own", "en"), said("share_unprinted", "en")]
    assert [column.key for column in table.columns] == ["score", "share"]
    assert [row.cells[1] for row in table.rows] == [150.0, 50.0, -100.0]
    values = table_values(block, table, {GWP.id: GWP}, {"mix": source("mix")})
    assert f"share:parts:{table.rows[2].key}" in values
    spanish = contribution_table(block, source("mix"), result, GWP, "es")
    assert spanish.notes[:2] == [said("line_own", "es"), said("share_unprinted", "es")]


def test_share_unprinted_states_the_percentage_it_withholds_in_each_language() -> None:
    assert said("share_unprinted", "en") == (
        "No percentages: the percentage of a net total that hides a credit misleads."
    )
    assert said("share_unprinted", "es") == (
        "Sin aportes porcentuales: el porcentaje de un total neto que esconde un cr\u00e9dito "
        "induce a error."
    )


def test_a_zero_total_withholds_its_shares_saying_the_total_is_zero() -> None:
    assert said("share_zero", "en") == "No percentages: the total is zero."
    assert said("share_zero", "es") == "Sin aportes porcentuales: el total es cero."


def test_a_contribution_over_a_total_of_zero_is_ok_with_no_share() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(0.0),
        credit_loops=[],
        processes=[
            hotspot(ForegroundRef(code="a"), 2.0, None, name="a"),
            hotspot(ForegroundRef(code="b"), -2.0, None, name="b"),
        ],
        cut=no_cut(),
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], ["share"])
    assert table.notes[:2] == [said("line_direct", "en"), said("share_zero", "en")]


def test_a_stage_contribution_whose_stages_are_all_zero_is_ok_with_no_share() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = staged(
        0.0,
        [StagePart(stage="use", score=0.0, fraction=None, processes=[])],
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], ["share"])
    assert table.notes == [said("line_own", "en"), said("share_zero", "en")]


@pytest.mark.parametrize(
    ("amount", "unprinted", "lines"),
    [
        (-1e-12, [], ["line_own"]),
        (-1e-6, ["share"], ["line_own", "share_unprinted"]),
    ],
)
def test_a_contribution_withholds_shares_only_past_the_rounding_margin(
    amount: float, unprinted: list[str], lines: list[WordKey]
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = staged(
        4.0,
        [stage_part("use", 4.0, 4.0), stage_part("credit", amount, 4.0)],
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert table.unprinted == unprinted
    assert table.notes == [said(line, "en") for line in lines]


def test_a_contribution_over_flows_keys_each_flow_and_states_its_compartment() -> None:
    block = ContributionBlock(id="flows", alias="mix", method_id=GWP.id, by="flow")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="flow",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        flows=[
            FlowHotspot(
                rank=1,
                flow=ElementaryFlowRef(database="bio", id="0c0f2b1e-0000-4000-8000-000000000000"),
                name="Carbon dioxide, fossil",
                compartment="air",
                sub_compartment="urban air close to ground",
                amount=3.0,
                unit="kg",
                score=3.0,
                fraction=0.75,
            ),
            FlowHotspot(
                rank=2,
                flow=ElementaryFlowRef(database="bio", id="6a1b2c3d-0000-4000-8000-000000000000"),
                name="Methane, fossil",
                compartment="air",
                sub_compartment=None,
                amount=1.0,
                unit="kg",
                score=1.0,
                fraction=0.25,
            ),
        ],
        cut=no_cut(),
    )
    table = contribution_table(block, source(), result, GWP, "en")
    assert [(row.key, row.label) for row in table.rows] == [
        ("0c0f2b1e_0000_4000_8000_000000000000", "Carbon dioxide, fossil (air)"),
        ("6a1b2c3d_0000_4000_8000_000000000000", "Methane, fossil (air)"),
    ]
    assert [row.cells for row in table.rows] == [[3.0, 75.0], [1.0, 25.0]]
    assert [column.key for column in table.columns] == ["score", "share"]


def test_a_contribution_over_stages_states_each_stage_as_the_rollup_does() -> None:
    block = ContributionBlock(id="stages", alias="mix", method_id=GWP.id, by="stage")
    result = staged(4.0, [stage_part("Use phase", 3.0, 4.0), stage_part(None, 1.0, 4.0)])
    table = contribution_table(block, source("mix", quantity=2.0), result, GWP, "en")
    assert [(row.key, row.label, row.cells) for row in table.rows] == [
        ("use_phase", "Use phase", [6.0, 75.0]),
        ("no_stage", "no stage", [2.0, 25.0]),
    ]
    assert table.total == 8.0


def test_a_ranked_contribution_over_stages_puts_the_largest_first_and_no_stage_last() -> None:
    block = ContributionBlock(
        id="stages", alias="mix", method_id=GWP.id, by="stage", order="ranked"
    )
    split = StageSplit(
        counted=[
            stage_part("small", 1.0, 3.0),
            stage_part("large", 3.0, 3.0),
            stage_part("credit", -2.0, 3.0),
            stage_part(None, 0.5, 3.0),
        ],
        separate=[],
        total=3.0,
        avoided=[],
        counted_avoided=[],
    )
    table = contribution_table(block, source("mix"), split, GWP, "en")
    assert [row.key for row in table.rows] == ["large", "small", "credit", "no_stage"]
    assert [row.cells[0] for row in table.rows] == [3.0, 1.0, -2.0, 0.5]


def test_a_contribution_over_stages_keeps_no_stage_last_in_chain_order() -> None:
    block = ContributionBlock(id="stages", alias="mix", method_id=GWP.id, by="stage")
    split = StageSplit(
        counted=[
            stage_part(None, 0.5, 3.0),
            stage_part("first", 1.0, 3.0),
            stage_part("second", 1.0, 3.0),
        ],
        separate=[],
        total=3.0,
        avoided=[],
        counted_avoided=[],
    )
    table = contribution_table(block, source("mix"), split, GWP, "en")
    assert [row.key for row in table.rows] == ["first", "second", "no_stage"]


def test_a_contribution_over_paths_numbers_every_node_in_walk_order() -> None:
    leaf = TreeNode(name="transport", location="RER", score=1.0, fraction=0.25, level=2)
    branch = TreeNode(
        name="assembly", location=None, score=3.0, fraction=0.75, level=1, children=[leaf]
    )
    root = TreeNode(
        name="battery", location="CH", score=4.0, fraction=1.0, level=0, children=[branch]
    )
    block = ContributionBlock(id="paths", alias="mix", method_id=GWP.id, by="path")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        root=root,
        truncated=False,
    )
    table = contribution_table(block, source(), result, GWP, "en")
    assert [column.key for column in table.columns] == ["score", "share", "level"]
    assert [(row.key, row.label, row.cells) for row in table.rows] == [
        ("n1", "battery [CH]", [4.0, 100.0, 0.0]),
        ("n2", "assembly", [3.0, 75.0, 1.0]),
        ("n3", "transport [RER]", [1.0, 25.0, 2.0]),
    ]


def contribution_of_kind(by: Decomposition, language: Language = "en") -> HydratedTable:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by=by)
    if by == "process":
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            processes=[hotspot(ForegroundRef(code="widget"), 4.0, 1.0, name="widget")],
            cut=no_cut(),
        )
    elif by == "flow":
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="flow",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            flows=[
                FlowHotspot(
                    rank=1,
                    flow=ElementaryFlowRef(
                        database="bio", id="0c0f2b1e-0000-4000-8000-000000000000"
                    ),
                    name="Carbon dioxide, fossil",
                    compartment="air",
                    sub_compartment=None,
                    amount=4.0,
                    unit="kg",
                    score=4.0,
                    fraction=1.0,
                )
            ],
            cut=no_cut(),
        )
    elif by == "stage":
        result = staged(4.0, [stage_part("Use phase", 4.0, 4.0)])
    else:
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="path",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            root=TreeNode(name="widget", location=None, score=4.0, fraction=1.0, level=0),
            truncated=False,
        )
    return contribution_table(block, source("mix"), result, GWP, language)


@pytest.mark.parametrize(
    ("by", "share_word", "line_word"),
    [
        ("process", "share_direct", "line_direct"),
        ("stage", "share_own", "line_own"),
        ("path", "share_upstream", "line_upstream"),
        ("flow", "share_plain", "line_plain"),
    ],
)
def test_each_contribution_kind_heads_its_share_and_carries_its_line(
    by: Decomposition, share_word: WordKey, line_word: WordKey
) -> None:
    for language in ("en", "es"):
        table = contribution_of_kind(by, language)
        assert [column.label for column in table.columns if column.key == "share"] == [
            said(share_word, language)
        ]
        assert table.notes[0] == said(line_word, language)


def rollup_of_grouping(by: RollupGrouping, language: Language = "en") -> HydratedTable:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by=by)
    sources = {
        "a": source("a", role="baseline"),
        "b": source("b", quantity=2.0, role="alternative"),
    }
    decomposed = {
        "a": staged(
            4.0,
            [
                stage_part(
                    "use",
                    4.0,
                    4.0,
                    direct=1.0,
                    inputs=(stage_input("steel", 3.0, 4.0),),
                )
            ],
        ),
        "b": staged(
            6.0,
            [
                stage_part(
                    "use",
                    6.0,
                    6.0,
                    direct=2.0,
                    inputs=(stage_input("steel", 4.0, 6.0),),
                )
            ],
        ),
    }
    return rollup_table(block, sources, decomposed, GWP, language)


@pytest.mark.parametrize(
    ("by", "share_word", "line_word"),
    [
        ("source", "share_plain", "line_plain"),
        ("role", "share_plain", "line_plain"),
        ("stage", "share_own", "line_own"),
        ("direct_vs_upstream", "share_plain", "line_plain"),
    ],
)
def test_each_rollup_grouping_heads_its_share_and_carries_its_line(
    by: RollupGrouping, share_word: WordKey, line_word: WordKey
) -> None:
    for language in ("en", "es"):
        table = rollup_of_grouping(by, language)
        assert [column.label for column in table.columns if column.key == "share"] == [
            said(share_word, language)
        ]
        assert table.notes[0] == said(line_word, language)


def test_share_kind_reads_each_decomposition_and_rollup_grouping() -> None:
    from ecosemantic.compute.reports import share_kind

    for by, kind in (
        ("process", "direct"),
        ("stage", "own"),
        ("path", "upstream"),
        ("flow", "plain"),
    ):
        block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by=by)
        assert share_kind(block) == kind
    for by, kind in (
        ("source", "plain"),
        ("role", "plain"),
        ("stage", "own"),
        ("direct_vs_upstream", "plain"),
    ):
        block = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by=by)
        assert share_kind(block) == kind


def test_a_cut_list_leaving_out_burdens_and_credits_splits_them_in_notes() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process", top_n=10)
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(100.0),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="widget"), 70.0, 0.7, name="widget")],
        cut=Cut(
            cutoff=0.01,
            below=3,
            below_burdens=30.2,
            below_credits=-2.1,
            unlisted=2,
            unlisted_burdens=10.0,
            unlisted_credits=-0.5,
        ),
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert table.notes == [
        said("line_direct", "en"),
        (
            "3 processes under the 1\u202f% cut-off are not shown, "
            f"net {rendered(28.1, '%', 3, 'en')} of the total: "
            f"{rendered(30.2, '%', 3, 'en')} burdens and {rendered(-2.1, '%', 3, 'en')} credits."
        ),
        (
            "2 more processes reach the 1\u202f% cut-off past the "
            f"first 10, net {rendered(9.5, '%', 3, 'en')} of the total: "
            f"{rendered(10.0, '%', 3, 'en')} burdens and {rendered(-0.5, '%', 3, 'en')} credits."
        ),
    ]
    rest_rows = [row for row in table.rows if row.key == "rest"]
    assert len(rest_rows) == 1
    assert rest_rows[0].label == said("rest", "en")
    assert rest_rows[0].cells == [pytest.approx(37.6), pytest.approx(37.6)]


def test_a_cut_list_splits_burdens_and_credits_in_spanish() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(100.0),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="widget"), 70.0, 0.7, name="widget")],
        cut=Cut(
            cutoff=0.01,
            below=3,
            below_burdens=30.2,
            below_credits=-2.1,
            unlisted=0,
            unlisted_burdens=0.0,
            unlisted_credits=0.0,
        ),
    )
    table = contribution_table(block, source("mix"), result, GWP, "es")
    assert table.notes == [
        said("line_direct", "es"),
        (
            "3 procesos bajo el corte de 1\u202f% no se muestran, "
            f"neto {rendered(28.1, '%', 3, 'es')} del total: "
            f"{rendered(30.2, '%', 3, 'es')} cargas y {rendered(-2.1, '%', 3, 'es')} créditos."
        ),
    ]


@pytest.mark.parametrize(("language", "printed"), [("en", "0.1\u202f%"), ("es", "0,1\u202f%")])
def test_a_rest_note_prints_its_cutoff_as_a_printed_amount(
    language: Language, printed: str
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(100.0),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="widget"), 70.0, 0.7, name="widget")],
        cut=Cut(
            cutoff=0.001,
            below=1,
            below_burdens=30.2,
            below_credits=-2.1,
            unlisted=0,
            unlisted_burdens=0.0,
            unlisted_credits=0.0,
        ),
    )
    table = contribution_table(block, source("mix"), result, GWP, language)
    if language == "en":
        note = (
            f"1 process under the {printed} cut-off is not shown, "
            f"net {rendered(28.1, '%', 3, language)} of the total: "
            f"{rendered(30.2, '%', 3, language)} burdens and "
            f"{rendered(-2.1, '%', 3, language)} credits."
        )
    else:
        note = (
            f"1 proceso bajo el corte de {printed} no se muestra, "
            f"neto {rendered(28.1, '%', 3, language)} del total: "
            f"{rendered(30.2, '%', 3, language)} cargas y "
            f"{rendered(-2.1, '%', 3, language)} créditos."
        )
    assert table.notes == [said("line_direct", language), note]


def test_an_unlisted_flow_is_named_in_the_singular_in_its_note() -> None:
    block = ContributionBlock(id="flows", alias="mix", method_id=GWP.id, by="flow", top_n=10)
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="flow",
        method=GWP,
        total=score(100.0),
        credit_loops=[],
        flows=[
            FlowHotspot(
                rank=1,
                flow=ElementaryFlowRef(database="bio", id="0c0f2b1e-0000-4000-8000-000000000000"),
                name="Carbon dioxide, fossil",
                compartment="air",
                sub_compartment=None,
                amount=95.0,
                unit="kg",
                score=95.0,
                fraction=0.95,
            )
        ],
        cut=Cut(
            cutoff=0.01,
            below=0,
            below_burdens=0.0,
            below_credits=0.0,
            unlisted=1,
            unlisted_burdens=5.0,
            unlisted_credits=-1.0,
        ),
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert table.notes == [
        said("line_plain", "en"),
        (
            "1 more flow reaches the 1\u202f% cut-off past the "
            f"first 10, net {rendered(4.0, '%', 3, 'en')} of the total: "
            f"{rendered(5.0, '%', 3, 'en')} burdens and {rendered(-1.0, '%', 3, 'en')} credits."
        ),
    ]


def test_a_cut_list_of_burdens_alone_or_credits_alone_carries_no_split_note() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    for cut in (
        Cut(
            cutoff=0.01,
            below=2,
            below_burdens=10.0,
            below_credits=0.0,
            unlisted=1,
            unlisted_burdens=5.0,
            unlisted_credits=0.0,
        ),
        Cut(
            cutoff=0.01,
            below=2,
            below_burdens=0.0,
            below_credits=-10.0,
            unlisted=1,
            unlisted_burdens=0.0,
            unlisted_credits=-5.0,
        ),
    ):
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=score(100.0),
            credit_loops=[],
            processes=[hotspot(ForegroundRef(code="widget"), 70.0, 0.7, name="widget")],
            cut=cut,
        )
        table = contribution_table(block, source("mix"), result, GWP, "en")
        if cut.below_burdens > 0:
            assert table.notes == [said("line_direct", "en")]
        else:
            assert table.notes == [said("line_direct", "en"), said("share_unprinted", "en")]
        assert [row.key for row in table.rows if row.key == "rest"] == ["rest"]


def test_a_contribution_refuses_a_result_carrying_no_row_of_its_axis() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult.model_construct(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=None,
        cut=None,
    )
    with pytest.raises(Invalid, match="carries none of its rows"):
        contribution_table(block, source(), result, GWP, "en")


def run_of(categories: list[MonteCarloCategory], methods: list[Method]) -> Run:
    return Run(
        id=uuid.UUID(int=11),
        product_system_id=uuid.uuid5(uuid.NAMESPACE_DNS, "mix"),
        at_hash=HASH,
        methods=methods,
        config=MonteCarloConfig(n=6),
        posted_at=datetime(2026, 9, 17, 14, 32, 5, tzinfo=UTC),
        status="done",
        result=MonteCarloResult(
            database=FIXTURE_DATABASE,
            n=6,
            stopped="fixed",
            gating_method=None,
            constant=[],
            indistinguishable_from_zero=[],
            scope="full",
            drawn=Drawn(
                parameters=DrawnCount(there=0, carried=0, drawn=0),
                foreground=DrawnCount(there=1, carried=1, drawn=1),
                background=DrawnCount(there=0, carried=0, drawn=0),
            ),
            credit_loops=[],
            dropped_draws=[],
            dropped_loops=[],
            dropped_background=[],
            categories=categories,
        ),
    )


def category(method: Method, median: float, n: int = 6) -> MonteCarloCategory:
    return MonteCarloCategory(
        method_id=method.id,
        summary=MonteCarloSummary(
            n=n,
            mean=median,
            median=median,
            median_ci95=(median - 0.1, median + 0.1),
            percentiles=(median - 0.2, median + 0.2),
            rel_se=0.01,
        ),
    )


def test_a_sensitivity_table_states_each_category_of_a_run() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category(GWP, 4.2)], [GWP])
    table = sensitivity_table(block, source("mix", quantity=2.0), run, "en")
    assert [column.key for column in table.columns] == ["median", "p2_5", "p97_5", "n"]
    assert [column.unit for column in table.columns] == [
        "kg CO2-Eq",
        "kg CO2-Eq",
        "kg CO2-Eq",
        None,
    ]
    assert [(row.key, row.label) for row in table.rows] == [(row_key(GWP.id), GWP_LABEL)]
    assert table.rows[0].cells == [pytest.approx(8.4), pytest.approx(8.0), pytest.approx(8.8), 6.0]
    assert table.rows[0].printed == [
        "8.40",
        "8.00",
        "8.80",
        "6",
    ]
    assert table.state == "ok"


def test_a_sensitivity_table_states_no_unit_where_its_categories_differ() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category(GWP, 4.2), category(WATER, 1.0)], [GWP, WATER])
    table = sensitivity_table(block, source(), run, "en")
    assert [column.unit for column in table.columns] == [None, None, None, None]
    assert [row.label for row in table.rows] == [GWP_LABEL, WATER_LABEL]
    assert [column.label for column in table.columns] == [
        "median",
        "2.5th percentile",
        "97.5th percentile",
        "draws",
    ]


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "Reported separately: D, C4."),
        ("es", "Informado por separado: D, C4."),
    ],
)
def test_a_sensitivity_table_notes_the_stages_its_run_leaves_out(
    language: Language, expected: str
) -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category(GWP, 4.2)], [GWP])
    held = source("mix", apart=["D", "C4"], counted=["A1-A3"])
    table = sensitivity_table(block, held, run, language)
    assert table.notes == [expected]


def test_a_sensitivity_table_refuses_a_run_answering_no_result() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([], [GWP])
    unanswered = run.model_copy(update={"result": None})
    with pytest.raises(Invalid, match="answers no result"):
        sensitivity_table(block, source(), unanswered, "en")


@pytest.mark.parametrize("quantity", [1.0, 2.0])
def test_a_sensitivity_table_cites_each_cell_as_its_runs_term_at_any_quantity(
    quantity: float,
) -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category(GWP, 4.2, n=1000)], [GWP])
    table = sensitivity_table(block, source("mix", quantity=quantity), run, "en")
    row = row_key(GWP.id)
    assert table.rows[0].terms == [
        f"run:spread:{row}:median",
        f"run:spread:{row}:p2_5",
        f"run:spread:{row}:p97_5",
        f"run:spread:{row}:n",
    ]
    assert table.rows[0].unit == GWP.unit
    values = table_values(block, table, {}, {"mix": source("mix")})
    median = values[f"run:spread:{row}:median"]
    assert median.value == pytest.approx(4.2 * quantity)
    assert median.unit == GWP.unit
    assert (median.method_id, median.family) == (GWP.id, "fixture, IPCC 2021")
    assert values[f"run:spread:{row}:p2_5"].value == pytest.approx(4.0 * quantity)
    assert values[f"run:spread:{row}:p97_5"].value == pytest.approx(4.4 * quantity)
    draws = values[f"run:spread:{row}:n"]
    assert (draws.value, draws.unit, draws.count) == (1000.0, "", True)
    assert (draws.method_id, draws.family) == (GWP.id, "fixture, IPCC 2021")


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("digits", [1, 4, 6])
def test_a_runs_draw_count_prints_whole_with_no_grouping_in_both_languages(
    language: Language, digits: int
) -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category(GWP, 4.2, n=1000)], [GWP])
    table = sensitivity_table(block, source("mix"), run, language)
    draws = table_values(block, table, {}, {"mix": source("mix")})[
        f"run:spread:{row_key(GWP.id)}:n"
    ]
    assert printed_value(draws, digits, language) == "1000"


def test_a_sensitivity_table_of_two_units_states_each_rows_unit_on_its_cited_values() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category(GWP, 4.2), category(WATER, 1.0)], [GWP, WATER])
    table = sensitivity_table(block, source(), run, "en")
    assert [row.unit for row in table.rows] == [GWP.unit, WATER.unit]
    values = table_values(block, table, {}, {"mix": source("mix")})
    gwp_median = values[f"run:spread:{row_key(GWP.id)}:median"]
    water_median = values[f"run:spread:{row_key(WATER.id)}:median"]
    assert (gwp_median.unit, gwp_median.method_id, gwp_median.family) == (
        GWP.unit,
        GWP.id,
        "fixture, IPCC 2021",
    )
    assert (water_median.unit, water_median.method_id, water_median.family) == (
        WATER.unit,
        WATER.id,
        "fixture, EF v3.1",
    )
    assert values[f"run:spread:{row_key(GWP.id)}:n"].unit == ""


def test_a_contribution_table_holds_no_run_term() -> None:
    block = ContributionBlock(id="parts", alias="a", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="widget"), 4.0, 1.0)],
        cut=no_cut(),
    )
    table = contribution_table(block, source("a"), result, GWP, "en")
    assert all(
        term is None or not term.startswith("run:") for row in table.rows for term in row.terms
    )


def test_a_source_table_states_each_source_and_every_metadata_key() -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    sources = [
        source(
            "a",
            name="Alpha",
            role="baseline",
            variant="lean",
            current=True,
            metadata={"region": "CL", "capacity": 3.5, "tags": ["x", "y"]},
        ),
        source("b", name=None, current=False, state="variant_stale", metadata={"region": "AR"}),
    ]
    table = source_table(block, sources, "en")
    assert [column.key for column in table.columns] == [
        "number",
        "label",
        "variant",
        "role",
        "system",
        "state",
        "current",
        "capacity",
        "region",
        "tags",
    ]
    assert table.rows[0].cells == [
        1.0,
        "a",
        "lean",
        "baseline",
        "Alpha",
        "ok",
        "yes",
        3.5,
        "CL",
        '["x", "y"]',
    ]
    assert table.rows[1].cells == [
        2.0,
        "b",
        None,
        None,
        str(sources[1].product_system_id),
        "variant_stale",
        "no",
        None,
        "AR",
        None,
    ]
    assert table.state == "partial" and table.reason == "b is variant_stale"


@pytest.mark.parametrize(
    ("value", "english", "spanish"),
    [
        (1.5, "1.5", "1,5"),
        (2018, "2018", "2018"),
        (-0.25, "\u22120.25", "\u22120,25"),
        (1e-9, "1e\u221209", "1e\u221209"),
        ("ISO 14067:2018", "ISO 14067:2018", "ISO 14067:2018"),
    ],
)
def test_a_source_table_prints_a_metadata_value_in_the_report_language(
    value: int | float | str, english: str, spanish: str
) -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    for language, printed in (("en", english), ("es", spanish)):
        table = source_table(block, [source("a", metadata={"value": value})], language)
        at = [column.key for column in table.columns].index("value")
        assert table.rows[0].cells[at] == value
        assert table.rows[0].printed[at] == printed


def test_a_source_table_prints_a_boolean_a_list_and_an_object_as_they_do() -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    metadata = {"flag": True, "tags": ["x", "y"], "spec": {"a": 1}}
    for language in ("en", "es"):
        table = source_table(block, [source("a", metadata=metadata)], language)
        keys = [column.key for column in table.columns]
        for key, printed in (("flag", "true"), ("tags", '["x", "y"]'), ("spec", '{"a": 1}')):
            at = keys.index(key)
            assert table.rows[0].cells[at] == printed
            assert table.rows[0].printed[at] == printed


def test_a_source_table_lists_a_long_metadata_number_in_the_report_language() -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    value = 123456789012345678901234567890123456789012345
    for language in ("en", "es"):
        table = source_table(block, [source("a", metadata={"big": value})], language)
        assert table.listed[0].fields == [
            ListedField(key="big", value=str(value)),
        ]


def test_a_source_table_states_once_what_its_sources_share() -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    shared = uuid.uuid5(uuid.NAMESPACE_DNS, "shared")
    system = "Cátodo de cobre — Chile"
    sources = [
        source(
            "a",
            label="Caso base",
            product_system_id=shared,
            name=system,
            role="baseline",
            unit="kilogram",
            metadata={"data_period": "abcdefghijkl", "declared_note": "x" * 41},
        ),
        source(
            "b",
            label="PPA solar 60%",
            product_system_id=shared,
            name=system,
            role="scenario",
            unit="kilogram",
            metadata={"data_period": "abcdefghijkl"},
        ),
        source(
            "c",
            label="Electromovilidad parcial",
            product_system_id=shared,
            name=system,
            role="scenario",
            unit="kilogram",
            metadata={"data_period": "abcdefghijkl"},
        ),
    ]
    table = source_table(block, sources, "en")
    lead = "".join(run.text for run in table.lead)
    assert [run.text for run in table.lead if run.style == "strong"] == [system]
    assert [run.text for run in table.lead if run.style == "code"] == [HASH]
    assert FIXTURE_DATABASE.name in lead
    assert "1 kilogram" in lead
    assert "All are read and current." in lead
    keys = [column.key for column in table.columns]
    for absent in ("system", "content_hash", "quantity", "unit", "state", "current"):
        assert absent not in keys
    assert "role" in keys
    assert "data_period" in keys and "declared_note" not in keys
    assert table.columns[keys.index("data_period")].label == "data period"
    assert [(field.key, field.value) for field in table.listed[0].fields] == [
        ("declared note", "x" * 41)
    ]
    assert [one.number for one in table.listed] == [1]
    assert table.listed[0].label == "Caso base"
    assert (table.rows[0].key, table.rows[0].label) == ("a", "Caso base")


def test_a_source_table_reads_a_source_as_its_quantity_of_its_unit() -> None:
    block = SourceTableBlock(id="sources")
    held = source("a", quantity=1.0, unit="kg")
    table = source_table(block, [held], "en")
    lead = "".join(run.text for run in table.lead)
    assert "for 1 kg" in lead


def test_a_varying_hash_prints_in_full() -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    shared = uuid.uuid5(uuid.NAMESPACE_DNS, "shared")
    other = "a" * 64
    system = "Cátodo de cobre — Chile"
    sources = [
        source("a", product_system_id=shared, name=system, unit="kilogram"),
        source(
            "b",
            product_system_id=shared,
            name=system,
            unit="kilogram",
            content_hash=other,
        ),
    ]
    table = source_table(block, sources, "en")
    keys = [column.key for column in table.columns]
    assert "content_hash" in keys
    at = keys.index("content_hash")
    assert [row.printed[at] for row in table.rows] == [HASH, other]
    lead = "".join(run.text for run in table.lead)
    assert HASH not in lead and other not in lead
    assert not any(run.style == "code" for run in table.lead)


def test_the_author_s_words_print_as_written() -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    shared = uuid.uuid5(uuid.NAMESPACE_DNS, "shared")
    sources = [
        source(
            "a",
            label="Caso base",
            product_system_id=shared,
            name="Cátodo de cobre",
            role="scenario",
            unit="kilogram",
            metadata={"declared_unit": "un kilogramo de cátodo", "long_note": "x" * 41},
        )
    ]
    table = source_table(block, sources, "es")
    keys = [column.key for column in table.columns]
    role_at = keys.index("role")
    assert table.columns[role_at].label == "Rol"
    assert table.rows[0].cells[role_at] == "scenario"
    assert table.rows[0].printed[role_at] == "scenario"
    declared_at = keys.index("declared_unit")
    assert table.columns[declared_at].label == "declared unit"
    assert table.rows[0].cells[declared_at] == "un kilogramo de cátodo"
    assert table.rows[0].printed[declared_at] == "un kilogramo de cátodo"
    assert [(field.key, field.value) for field in table.listed[0].fields] == [
        ("long note", "x" * 41)
    ]


def test_a_source_table_lead_is_written_in_spanish() -> None:
    block = SourceTableBlock(id="sources", title="Sources")
    shared = uuid.uuid5(uuid.NAMESPACE_DNS, "shared")
    system = "Cátodo de cobre — Chile"
    sources = [
        source(
            "a",
            label="Caso base",
            product_system_id=shared,
            name=system,
            role="scenario",
            unit="kilogramo",
        ),
        source(
            "b",
            label="PPA solar 60%",
            product_system_id=shared,
            name=system,
            role="scenario",
            unit="kilogramo",
        ),
    ]
    table = source_table(block, sources, "es")
    lead = "".join(run.text for run in table.lead)
    assert lead.startswith("Las 2 fuentes leen ")
    assert " sobre fixture" in lead
    assert ", por 1 kilogramo, en el hash " in lead
    assert [run.text for run in table.lead if run.style == "code"] == [HASH]
    assert "Todas están calculadas y vigentes." in lead
    solo = source_table(block, [sources[0]], "es")
    assert "".join(run.text for run in solo.lead).startswith("La fuente lee ")


@pytest.mark.parametrize(
    ("language", "headings"),
    [
        (
            "en",
            {
                "label": "Source",
                "variant": "Case",
                "role": "Role",
                "system": "Product system",
                "content_hash": "Hash",
                "quantity": "Quantity",
                "unit": "Unit",
                "state": "State",
                "current": "Current",
            },
        ),
        (
            "es",
            {
                "label": "Fuente",
                "variant": "Caso",
                "role": "Rol",
                "system": "Sistema de producto",
                "content_hash": "Hash",
                "quantity": "Cantidad",
                "unit": "Unidad",
                "state": "Estado",
                "current": "Vigente",
            },
        ),
    ],
)
def test_a_source_table_heads_its_columns_in_the_language(
    language: Language, headings: dict[str, str]
) -> None:
    block = SourceTableBlock(id="sources")
    sources = [
        source("a", name="Alpha", unit="kilogram", variant="lean", role="baseline"),
        source(
            "b",
            name="Beta",
            unit="tonne",
            variant="base",
            role="scenario",
            quantity=2.0,
            content_hash="a" * 64,
            state="variant_stale",
            current=False,
        ),
    ]
    table = source_table(block, sources, language)
    labels = {column.key: column.label for column in table.columns}
    for key, heading in headings.items():
        assert labels[key] == heading


def test_a_source_table_of_sources_no_one_could_read_is_unavailable() -> None:
    block = SourceTableBlock(id="sources")
    table = source_table(block, [source("a", state="link_invalid")], "en")
    assert (table.state, table.reason) == ("unavailable", "a is link_invalid")
    assert source_table(block, [], "en").state == "ok"


def test_table_values_cite_each_score_a_comparison_states() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id, WATER.id])
    sources = {"a": source("a", quantity=2.0)}
    scores = {"a": {GWP.id: score(1.5), WATER.id: score(2.0, WATER)}}
    methods = {GWP.id: GWP, WATER.id: WATER}
    values = table_values(
        block, comparison_table(block, sources, scores, methods, "en"), methods, sources
    )
    assert set(values) == {f"score:a:{GWP.id}", f"score:a:{WATER.id}"}
    held = values[f"score:a:{GWP.id}"]
    assert (held.key, held.value, held.unit, held.method_id) == (
        f"score:a:{GWP.id}",
        3.0,
        "kg CO2-Eq",
        GWP.id,
    )


def test_table_values_reads_each_figures_boundary_from_its_source() -> None:
    block = ComparisonBlock(id="mix", aliases=["v", "todo"], method_ids=[GWP.id])
    sources = {
        "v": source("v", apart=["D"], counted=["A1-A3"]),
        "todo": source("todo", apart=[], counted=["A1-A3", "D"]),
    }
    scores = {"v": {GWP.id: score(2.0)}, "todo": {GWP.id: score(3.0)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP}, "en")
    values = table_values(block, table, {GWP.id: GWP}, sources)
    assert values[f"score:v:{GWP.id}"].sides == [
        Side(
            source="v",
            stages_out=["D"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        )
    ]
    assert values[f"score:todo:{GWP.id}"].sides == [
        Side(
            source="todo",
            stages_out=[],
            counted=["A1-A3", "D"],
            counts_avoided=False,
            separates_avoided=False,
        )
    ]


def test_a_rollups_separate_holds_the_stages_left_out_by_one_and_counted_by_none() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b", "c"], method_id=GWP.id, by="source")
    sources = {
        "a": source("a", apart=["D"], counted=["A1-A3"]),
        "b": source("b", apart=["E"], counted=["A1-A3", "D"]),
        "c": source("c", apart=["E"], counted=["A1-A3"]),
    }
    decomposed = {
        alias: staged(2.0, [stage_part("A1-A3", 2.0, 2.0), stage_part("D", 1.0, 2.0)])
        for alias in sources
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert table.separate == ["E"]
    values = table_values(block, table, {GWP.id: GWP}, sources)
    assert values["total:roll"].sides == [
        Side(
            source="a",
            stages_out=["D"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="b",
            stages_out=["E"],
            counted=["A1-A3", "D"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="c",
            stages_out=["E"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        ),
    ]


def test_a_rollup_whose_sources_all_leave_one_stage_out_holds_it_once() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {
        "a": source("a", apart=["D"], counted=["A1-A3"]),
        "b": source("b", apart=["D"], counted=["A1-A3"]),
    }
    decomposed = {
        alias: staged(2.0, [stage_part("A1-A3", 2.0, 2.0), stage_part("D", -1.0, 2.0)])
        for alias in sources
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert table.separate == ["D"]


def test_table_values_of_a_rollup_by_stage_reads_both_sources_not_a_stage_keyed_alias() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {
        "a": source("a", apart=["D"]),
        "b": source("b", apart=["E"]),
    }
    decomposed = {
        "a": staged(2.0, [stage_part("A", 2.0, 2.0)]),
        "b": staged(3.0, [stage_part("A", 3.0, 3.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert [row.key for row in table.rows] == ["a"]
    values = table_values(block, table, {GWP.id: GWP}, sources)
    assert values["total:roll"].sides == [
        Side(
            source="a", stages_out=["D"], counted=[], counts_avoided=False, separates_avoided=False
        ),
        Side(
            source="b", stages_out=["E"], counted=[], counts_avoided=False, separates_avoided=False
        ),
    ]
    assert values["part:roll:a"].sides == [
        Side(
            source="a", stages_out=["D"], counted=[], counts_avoided=False, separates_avoided=False
        ),
        Side(
            source="b", stages_out=["E"], counted=[], counts_avoided=False, separates_avoided=False
        ),
    ]


def test_table_values_gives_a_rollup_by_role_row_the_sides_of_its_role() -> None:
    block = RollupBlock(id="roll", aliases=["g", "a", "c"], method_id=GWP.id, by="role")
    sources = {
        "g": source("g", apart=["D"], counted=["A1-A3"], role="alfa"),
        "a": source("a", apart=[], counted=["A1-A3", "D"], role="beta"),
        "c": source("c", apart=[], counted=["A1-A3", "D"], role="beta"),
    }
    decomposed = {alias: staged(2.0, [stage_part("A1-A3", 2.0, 2.0)]) for alias in sources}
    table = rollup_table(block, sources, decomposed, GWP, "en")
    values = table_values(block, table, {GWP.id: GWP}, sources)
    assert values["part:roll:alfa"].sides == [
        Side(
            source="g",
            stages_out=["D"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        )
    ]
    assert values["part:roll:beta"].sides == [
        Side(
            source="a",
            stages_out=[],
            counted=["A1-A3", "D"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="c",
            stages_out=[],
            counted=["A1-A3", "D"],
            counts_avoided=False,
            separates_avoided=False,
        ),
    ]
    assert values["total:roll"].sides == [
        Side(
            source="g",
            stages_out=["D"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="a",
            stages_out=[],
            counted=["A1-A3", "D"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="c",
            stages_out=[],
            counted=["A1-A3", "D"],
            counts_avoided=False,
            separates_avoided=False,
        ),
    ]


def test_table_values_raises_when_sources_omits_one_a_block_names() -> None:
    comparison = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id])
    table = comparison_table(
        comparison,
        {"a": source("a")},
        {"a": {GWP.id: score(2.0)}},
        {GWP.id: GWP},
        "en",
    )
    with pytest.raises(KeyError, match="a"):
        table_values(comparison, table, {GWP.id: GWP}, {})
    roll = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {
        "a": staged(2.0, [stage_part("A", 2.0, 2.0)]),
        "b": staged(3.0, [stage_part("A", 3.0, 3.0)]),
    }
    rolled = rollup_table(roll, sources, decomposed, GWP, "en")
    with pytest.raises(KeyError, match="b"):
        table_values(roll, rolled, {GWP.id: GWP}, {"a": sources["a"]})


def test_table_values_cite_a_rollups_total_each_part_and_share() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {
        "a": staged(3.0, [stage_part("use", 3.0, 3.0)]),
        "b": staged(1.0, [stage_part("use", 1.0, 1.0)]),
    }
    values = table_values(
        block, rollup_table(block, sources, decomposed, GWP, "en"), {GWP.id: GWP}, sources
    )
    assert set(values) == {
        "total:roll",
        "part:roll:use",
        "share:roll:use",
    }
    assert values["total:roll"].value == 4.0 and values["total:roll"].unit == "kg CO2-Eq"
    assert values["part:roll:use"].value == 4.0
    assert values["share:roll:use"].unit == "%" and values["share:roll:use"].value == 100.0


def test_table_values_cite_the_total_of_a_decomposition_over_paths_alone() -> None:
    root = TreeNode(name="battery", location="CH", score=4.0, fraction=1.0, level=0)
    block = ContributionBlock(id="paths", alias="mix", method_id=GWP.id, by="path")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        root=root,
        truncated=False,
    )
    values = table_values(
        block,
        contribution_table(block, source(), result, GWP, "en"),
        {GWP.id: GWP},
        {"mix": source()},
    )
    assert set(values) == {"total:paths"}
    assert values["total:paths"].value == 4.0


def test_table_values_cite_nothing_in_a_study_or_a_source_table() -> None:
    for kind, block in (
        (
            "sensitivity",
            SensitivityBlock(
                id="sensitivity", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11)
            ),
        ),
        ("source_table", SourceTableBlock(id="source_table")),
    ):
        table = HydratedTable(kind=kind, id=kind, title="Table", state="ok")
        assert table_values(block, table, {}, {"mix": source("mix")}) == {}


def test_each_cell_names_the_term_it_is_cited_by() -> None:
    comparison = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id, WATER.id])
    methods = {GWP.id: GWP, WATER.id: WATER}
    sources = {"a": source("a"), "b": source("b", state="system_missing")}
    scores = {"a": {GWP.id: score(1.5), WATER.id: score(2.0, WATER)}}
    assert [
        row.terms for row in comparison_table(comparison, sources, scores, methods, "en").rows
    ] == [
        [f"score:a:{GWP.id}", f"score:a:{WATER.id}"],
        [None, None],
    ]

    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="Steel, low-alloy"), 1.0, 0.25)],
        cut=no_cut(),
    )
    process_table = contribution_table(block, source("mix"), result, GWP, "en")
    assert [row.terms for row in process_table.rows] == [
        ["part:parts:steel_low_alloy", "share:parts:steel_low_alloy"]
    ]
    assert set(table_values(block, process_table, {GWP.id: GWP}, {"mix": source("mix")})) == {
        "total:parts",
        "part:parts:steel_low_alloy",
        "share:parts:steel_low_alloy",
    }

    rollup = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="source")
    decomposed = {"a": staged(3.0, [stage_part("use", 3.0, 3.0)])}
    rolled = rollup_table(rollup, {"a": source("a")}, decomposed, GWP, "en")
    assert [row.terms for row in rolled.rows] == [["part:roll:a", "share:roll:a"]]

    paths = ContributionBlock(id="tree", alias="mix", method_id=GWP.id, by="path")
    root = TreeNode(name="battery", location="CH", score=4.0, fraction=1.0, level=0)
    tree = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        root=root,
        truncated=False,
    )
    path_table = contribution_table(paths, source("mix"), tree, GWP, "en")
    assert [row.terms for row in path_table.rows] == [[None, None, None]]
    assert set(table_values(paths, path_table, {GWP.id: GWP}, {"mix": source("mix")})) == {
        "total:tree"
    }

    spread = SensitivityBlock(
        id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11)
    )
    study = sensitivity_table(spread, source("mix"), run_of([category(GWP, 4.2)], [GWP]), "en")
    spread_row = row_key(GWP.id)
    assert [row.terms for row in study.rows] == [
        [
            f"run:spread:{spread_row}:median",
            f"run:spread:{spread_row}:p2_5",
            f"run:spread:{spread_row}:p97_5",
            f"run:spread:{spread_row}:n",
        ]
    ]

    pinned = source_table(SourceTableBlock(id="sources"), [source("a")], "en")
    assert [row.terms for row in pinned.rows] == [[None] * len(pinned.columns)]


def gate(*checks: str, **fields: object) -> GateBlock:
    return GateBlock(id="gate", title="Gate", checks=list(checks), **fields)


def narrative(
    block_id: str = "prose",
    *,
    prompt: str = "",
    staleness: str = "none",
    bare: tuple[tuple[str, int, float], ...] = (),
    missing: tuple[str, ...] = (),
    causes: tuple[BlockCause, ...] = (),
    claims: tuple[str, ...] = (),
    moved: tuple[MovedFigure, ...] = (),
    rebased: tuple[MovedSource, ...] = (),
    open_points: tuple[str, ...] = (),
) -> HydratedNarrative:
    check = NarrativeCheck(
        rendered=None,
        terms={},
        missing=list(missing),
        causes=list(causes),
        bare_numbers=[
            BareNumberFinding(text=text, start=start, value=value, matches=[])
            for text, start, value in bare
        ],
        claim_errors=list(claims),
        staleness=staleness,
        moved=list(moved),
        moved_sources=list(rebased),
        open_points=list(open_points),
    )
    return HydratedNarrative(
        kind="narrative",
        id=block_id,
        title="Prose",
        prompt=prompt,
        check=check,
        runs=None if missing else [TextRun(text="Prose.")],
        parts=[],
        moved=moved_lines(check.moved, check.moved_sources, "en"),
    )


def test_a_gate_checks_the_currency_of_every_source() -> None:
    block = gate("hash_currency")
    passing = evaluate_gate(block, [source("a")], [], [], "en", {})
    assert passing.passed and passing.findings[0].outcome == "pass"
    stale = evaluate_gate(block, [source("a"), source("b", current=False)], [], [], "en", {})
    assert not stale.passed
    assert (stale.findings[0].check, stale.findings[0].outcome) == ("hash_currency", "fail")
    assert stale.findings[0].detail == "b pins a hash the system has moved past"


def test_a_gate_checks_that_each_table_holds_the_scores_it_names() -> None:
    block = gate("method_consistency")
    held = HydratedTable(kind="portfolio_rollup", id="roll", title="Roll-up", state="ok")
    assert evaluate_gate(block, [], [held], [], "en", {}).findings[0].outcome == "pass"
    lacking = HydratedTable(
        kind="comparison_matrix",
        id="mix",
        title="Mix",
        state="partial",
        causes=["score_missing"],
        reason="no score for a:b",
        missing=[f"a:{GWP.id}", f"b:{WATER.id}"],
    )
    failed = evaluate_gate(block, [], [lacking], [], "en", {})
    assert not failed.passed
    assert failed.findings[0].detail == f"no score for a:{GWP.id}, b:{WATER.id}"


def test_a_gate_checks_that_every_source_was_read_on_one_database_build() -> None:
    block = gate("database_consistency")
    builds = [
        source("a"),
        source("b", database=OTHER_DATABASE),
    ]
    failed = evaluate_gate(block, builds, [], [], "en", {})
    assert not failed.passed
    assert "build abababababab" in failed.findings[0].detail
    assert FIXTURE_DATABASE.name in failed.findings[0].detail
    assert evaluate_gate(block, [source("a")], [], [], "en", {}).findings[0].outcome == "pass"
    unstated = evaluate_gate(block, [source("a", database=None)], [], [], "en", {})
    assert unstated.findings[0].outcome == "pass"


def test_a_gate_checks_every_source_state() -> None:
    block = gate("source_states")
    assert evaluate_gate(block, [source("a")], [], [], "en", {}).findings[0].outcome == "pass"
    failed = evaluate_gate(block, [source("a"), source("b", state="other_build")], [], [], "en", {})
    assert failed.findings[0].detail == "b is other_build"


def test_a_gate_checks_every_narrative_binds_its_figures_and_claims() -> None:
    block = gate("prose_bindings")
    assert evaluate_gate(block, [], [], [narrative()], "en", {}).findings[0].outcome == "pass"
    typed = evaluate_gate(block, [], [], [narrative(bare=(("4.2", 7, 4.2),))], "en", {})
    assert not typed.passed
    assert typed.findings[0].detail.startswith("prose: 4.2 at 7 is typed, not cited")
    unresolved = evaluate_gate(
        block,
        [],
        [],
        [narrative(missing=("total:roll: the report holds no value for it",))],
        "en",
        {},
    )
    assert not unresolved.passed
    assert "prose: total:roll" in unresolved.findings[0].detail
    contradicted = evaluate_gate(
        block, [], [], [narrative(claims=("b is declared positive",))], "en", {}
    )
    assert contradicted.findings[0].outcome == "fail"


def test_prose_bindings_over_prompts_answers_as_over_no_narratives() -> None:
    prompt = "Write about the mix."
    block = gate("prose_bindings")
    line = f"the text is still to be written: {prompt}"
    written = narrative(
        prompt=prompt,
        missing=(line,),
        causes=("prompt_unanswered",),
        open_points=(line,),
    )
    over_prompt = evaluate_gate(block, [], [], [written], "en", {})
    over_none = evaluate_gate(block, [], [], [], "en", {})
    assert over_prompt.findings[0].outcome == "pass"
    assert over_prompt.findings[0].detail == over_none.findings[0].detail
    assert prompt not in over_prompt.model_dump_json()


def test_no_string_a_gate_answers_holds_the_prompt() -> None:
    prompt = "Write about the mix."
    line = f"the text is still to be written: {prompt}"
    block = gate("prose_bindings", "narrative_staleness")
    written = narrative(
        prompt=prompt,
        missing=(line,),
        causes=("prompt_unanswered",),
        open_points=(line,),
    )
    answered = evaluate_gate(block, [], [], [written], "en", {})
    assert answered.passed is True
    assert prompt not in answered.model_dump_json()


def test_a_gate_warns_for_a_review_and_fails_for_a_rewrite_or_a_broken_narrative() -> None:
    block = gate("narrative_staleness")
    assert evaluate_gate(block, [], [], [narrative()], "en", {}).findings[0].outcome == "pass"
    reviewed = evaluate_gate(block, [], [], [narrative(staleness="review")], "en", {})
    assert reviewed.passed and reviewed.findings[0].outcome == "warn"
    for grade in ("rewrite", "broken"):
        failed = evaluate_gate(block, [], [], [narrative(staleness=grade)], "en", {})
        assert not failed.passed
        assert failed.findings[0].detail == f"prose is {grade}"


def test_the_staleness_detail_names_each_moved_figure_and_source_beside_its_grade() -> None:
    block = gate("narrative_staleness")
    reviewed = evaluate_gate(
        block,
        [],
        [],
        [
            narrative(
                staleness="review",
                moved=(
                    MovedFigure(
                        key="score:a:gwp", pinned=10.0, current=10.5, unit="kg", grade="review"
                    ),
                ),
            )
        ],
        "en",
        {},
    )
    assert reviewed.findings[0].outcome == "warn"
    assert reviewed.findings[0].detail == "prose is review: score:a:gwp 10.0 kg → 10.5 kg"
    failed = evaluate_gate(
        block,
        [],
        [],
        [
            narrative(
                staleness="broken",
                moved=(
                    MovedFigure(
                        key="total:roll", pinned=12.0, current=None, unit=None, grade="broken"
                    ),
                ),
                rebased=(MovedSource(alias="a", pinned_hash="1" * 64, current_hash="2" * 64),),
            )
        ],
        "en",
        {},
    )
    assert not failed.passed
    assert failed.findings[0].detail == (
        "prose is broken: total:roll 12.0 → does not resolve; a 111111111111 → 222222222222"
    )


def test_a_source_rebased_under_a_narrative_graded_none_warns_naming_both_hashes() -> None:
    block = gate("narrative_staleness")
    rebased = evaluate_gate(
        block,
        [],
        [],
        [
            narrative(
                rebased=(
                    MovedSource(alias="a", pinned_hash="1" * 64, current_hash="2" * 64),
                    MovedSource(alias="b", pinned_hash="3" * 64, current_hash=None),
                )
            )
        ],
        "en",
        {},
    )
    assert rebased.passed and rebased.findings[0].outcome == "warn"
    assert rebased.findings[0].detail == (
        "prose is none: a 111111111111 → 222222222222; b 333333333333 → does not resolve"
    )


def test_a_spanish_gate_detail_names_moved_source_settings_in_spanish() -> None:
    block = gate("narrative_staleness")
    reviewed = evaluate_gate(
        block,
        [],
        [],
        [
            narrative(
                staleness="review",
                rebased=(
                    MovedSource(
                        alias="n1",
                        pinned_hash="1" * 64,
                        current_hash="1" * 64,
                        counts_other_stages=True,
                    ),
                ),
            )
        ],
        "es",
        {},
    )
    assert reviewed.findings[0].detail == ("prose está review: n1 cuenta otras etapas")


def test_a_check_that_moved_nothing_names_no_line() -> None:
    check = narrative().check
    assert moved_lines(check.moved, check.moved_sources, "en") == []


def test_a_gate_checks_the_metadata_each_role_requires() -> None:
    block = gate("required_metadata", required_metadata={"baseline": ["region", "year"]})
    held = source("a", role="baseline", metadata={"region": "CL", "year": 2024})
    assert evaluate_gate(block, [held], [], [], "en", {}).findings[0].outcome == "pass"
    failing = [
        source("a", role="baseline", metadata={"region": "CL"}),
        source("b", role="baseline", metadata={"region": "AR", "year": None}),
    ]
    failed = evaluate_gate(block, failing, [], [], "en", {})
    assert not failed.passed
    assert failed.findings[0].detail == "missing a:year, b:year"
    other = evaluate_gate(block, [source("c", role="alternative")], [], [], "en", {})
    assert other.findings[0].outcome == "pass"


def test_a_gate_finds_one_thing_per_check_it_names_in_order() -> None:
    block = gate("source_states", "hash_currency")
    evaluated = evaluate_gate(block, [source("a")], [], [], "en", {})
    assert [finding.check for finding in evaluated.findings] == ["source_states", "hash_currency"]
    assert evaluated.passed and evaluated.notices == []


def test_a_gate_shows_its_always_notice_and_its_failing_one_only_while_it_fails() -> None:
    block = gate(
        "source_states",
        notices=[
            GateNotice(text="Checked against the pinned hashes."),
            GateNotice(text="Rebase the sources and check again.", when="failing"),
        ],
    )
    assert evaluate_gate(block, [source("a")], [], [], "en", {}).notices == [
        "Checked against the pinned hashes."
    ]
    assert evaluate_gate(block, [source("a", state="variant_stale")], [], [], "en", {}).notices == [
        "Checked against the pinned hashes.",
        "Rebase the sources and check again.",
    ]


def document() -> ReportDocument:
    return ReportDocument(
        id=uuid.UUID(int=3),
        title="Study",
        sources=[
            SourceRef(
                alias="a",
                product_system_id=uuid.uuid5(uuid.NAMESPACE_DNS, "a"),
                content_hash=HASH,
            )
        ],
    )


def test_look_state_reads_the_drawn_look_and_the_settled_settings() -> None:
    held = document().model_copy(
        update={
            "template": TakenTemplate(
                id=uuid.UUID(int=4),
                revision=1,
                name="Firm report",
                look="editorial",
                settings=LookSettings(primary="#5b3fa0", paper="letter"),
            ),
            "settings": LookSettings(paper="a4", accent="#112233"),
        }
    )
    state = look_state(held, ["declaration", "editorial", "plain", "sheet", "technical"])
    assert state.name == "editorial"
    assert state.held is True
    assert state.under == "editorial"
    assert state.settings == LookSettings(primary="#5b3fa0", accent="#112233", paper="a4")


def test_look_state_says_when_the_server_holds_not_the_look_drawn() -> None:
    state = look_state(document(), ["editorial"])
    assert state.name == "plain"
    assert state.held is False
    assert state.under == "plain"


def titles_of(document: ReportDocument) -> dict[str, TitleRead]:
    """The titles a document that cites nothing answers, read by title_of."""
    return {
        block.id: title_of(block.title, {}, None, {}, {}, document.language)
        for block in document.blocks()
    }


def hydrated_report(blocks: dict[str, object]) -> HydratedReport:
    held = document()
    sources = [source("a")]
    sections = sections_of(held, blocks, {"a": source("a")}, {GWP.id: GWP}, "en", titles_of(held))
    check = report_check(held, 2, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held,
        words=report_words(held.language),
        look=look_state(held, ["declaration", "plain", "technical"]),
        seq=2,
        log=[
            ReportLogEntry(
                seq=1,
                timestamp=datetime(2026, 1, 1, tzinfo=UTC),
                actor=Actor(kind="person", name="carlos"),
                message="created the report",
            )
        ],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held, {GWP.id: GWP}),
        sections=sections,
        opening=None,
        about=about_of(held, sources, {GWP.id: GWP}, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def checked(blocks: dict[str, object]) -> ReportCheck:
    """What checking a report holding these blocks found."""
    held = hydrated_report(blocks)
    return report_check(held.document, held.seq, held.sources, held.blocks, {}, [], items={})


def test_report_check_states_the_sources_each_narrative_and_each_gate() -> None:
    written = narrative(
        staleness="review",
        moved=(MovedFigure(key="score:a:gwp", pinned=4.2, current=4.3, unit="kg", grade="review"),),
        rebased=(MovedSource(alias="a", pinned_hash="1" * 64, current_hash="2" * 64),),
        open_points=("the number 4.2 at 7 is typed, not cited",),
    )
    held = evaluate_gate(gate("source_states"), [source("a")], [], [written], "en", {})
    table = HydratedTable(kind="source_table", id="sources", title="Sources", state="ok")
    check = checked({"prose": written, "gate": held, "sources": table})
    assert (check.id, check.seq) == (document().id, 2)
    assert check.sources == [source("a")]
    assert check.sources_current == 1
    [status] = check.narratives
    assert (status.block_id, status.staleness) == ("prose", "review")
    assert status.moved == written.check.moved
    assert status.moved_sources == written.check.moved_sources
    assert status.open_points == ["the number 4.2 at 7 is typed, not cited"]
    assert [one.id for one in check.gates] == ["gate"]
    assert check.passed


def test_report_check_fails_when_a_gate_fails_and_passes_with_no_gate() -> None:
    failed = evaluate_gate(
        gate("source_states"), [source("a", state="system_missing")], [], [], "en", {}
    )
    assert not checked({"gate": failed}).passed
    assert checked({}).passed


def test_a_table_that_is_not_ok_fails_a_report_whose_gates_pass() -> None:
    passing = evaluate_gate(gate("source_states"), [source("a")], [], [], "en", {})
    held = checked(
        {
            "t": unavailable_table(
                SourceTableBlock(id="t", title="Sources"), "unavailable", ["run_missing"], "no run"
            ),
            "g": passing,
        }
    )
    assert held.passed is False
    assert [
        (one.block_id, one.kind, one.state, one.causes, one.reason) for one in held.incomplete
    ] == [("t", "source_table", "unavailable", ["run_missing"], "no run")]


def test_a_report_with_no_gate_fails_on_a_block_that_draws_nothing_and_passes_when_all_draw() -> (
    None
):
    drawn = HydratedTable(kind="source_table", id="t", title="Sources", state="ok")
    blank = unavailable_table(
        SourceTableBlock(id="t", title="Sources"), "unavailable", ["no_rows"], "no row"
    )
    assert checked({"t": blank}).passed is False
    assert checked({"t": drawn}).passed is True


def test_a_narrative_that_draws_no_prose_is_incomplete_with_its_causes_and_missing_terms() -> None:
    written = narrative(
        missing=("score:gone:gwp: the report holds no value for score:gone:gwp",),
        causes=("figure_missing",),
    )
    [entry] = checked({"n": written}).incomplete
    assert (entry.state, entry.causes) == ("unavailable", ["figure_missing"])
    assert entry.reason == "; ".join(written.check.missing)


def test_a_report_whose_one_fault_is_a_prompt_fails_and_its_draft_reads_the_cause() -> None:
    prompt = "Write the findings about the mix."
    block = NarrativeBlock(id="prose", title="Finding", prompt=prompt)
    check = verify_narrative(block, {}, {}, {})
    written = HydratedNarrative(
        kind="narrative",
        id="prose",
        title="Finding",
        prompt=prompt,
        check=check,
        runs=None,
        parts=[],
        moved=[],
    )
    held = document().model_copy(
        update={"groups": [NamedGroup(id="findings", title="Findings", blocks=[block])]}
    )
    blocks = {"prose": written}
    sections = sections_of(held, blocks, {"a": source("a")}, {}, "en", titles_of(held))
    items = {item.id: item for section in sections for item in section.items}
    report = report_check(held, 2, [source("a")], blocks, {}, [], items=items)
    assert report.passed is False
    assert [
        (entry.block_id, entry.state, entry.causes, entry.reason) for entry in report.incomplete
    ] == [
        (
            "prose",
            "unavailable",
            ["prompt_unanswered"],
            "the text is still to be written: Write the findings about the mix.",
        )
    ]
    draft = draft_of(sections, blocks, report, "en")
    assert draft is not None
    assert [line.block_id for line in draft.lines] == ["prose"]
    assert draft.lines[0].text.endswith("This text is not written yet.")
    assert prompt not in draft.lines[0].text


def test_a_narrative_that_types_a_number_but_resolves_is_not_incomplete() -> None:
    written = narrative(
        open_points=("the number 2024 at 3 is typed, not cited",),
    )
    held = checked({"n": written})
    assert (held.incomplete, held.passed) == ([], True)


def test_a_block_whose_title_does_not_resolve_is_incomplete_with_figure_missing() -> None:
    missing = ["total:nope: the report holds no value for total:nope"]
    read = TitleRead(
        printed=None, missing=missing, causes=["figure_missing"], staleness="broken", moved=[]
    )
    table = HydratedTable(kind="source_table", id="t", title="", state="ok")
    check = report_check(
        document(),
        2,
        [source("a")],
        {"t": table},
        titles={"t": read},
        boundaries=[],
        items={},
    )
    assert check.passed is False
    assert check.incomplete == [
        IncompleteBlock(
            block_id="t",
            kind="source_table",
            state="ok",
            causes=["figure_missing"],
            reason=missing[0],
        )
    ]


def test_a_block_incomplete_by_itself_with_an_unresolved_title_is_named_once() -> None:
    missing = ["total:nope: the report holds no value for total:nope"]
    read = TitleRead(
        printed=None, missing=missing, causes=["figure_missing"], staleness="broken", moved=[]
    )
    table = unavailable_table(
        SourceTableBlock(id="t", title="Total {{total:nope}}"),
        "unavailable",
        ["run_missing"],
        "no run",
    )
    [entry] = report_check(
        document(),
        2,
        [source("a")],
        {"t": table},
        titles={"t": read},
        boundaries=[],
        items={},
    ).incomplete
    assert (entry.state, entry.causes) == ("unavailable", ["run_missing", "figure_missing"])
    assert entry.reason == f"no run; {missing[0]}"


def test_a_block_incomplete_with_figure_missing_of_its_own_names_the_cause_once() -> None:
    missing = ["total:nope: the report holds no value for total:nope"]
    read = TitleRead(
        printed=None, missing=missing, causes=["figure_missing"], staleness="broken", moved=[]
    )
    table = unavailable_table(
        SourceTableBlock(id="t", title="Total {{total:nope}}"),
        "unavailable",
        ["figure_missing"],
        "no figure",
    )
    [entry] = report_check(
        document(),
        2,
        [source("a")],
        {"t": table},
        titles={"t": read},
        boundaries=[],
        items={},
    ).incomplete
    assert entry.causes == ["figure_missing"]


def test_a_title_that_divides_by_zero_answers_figure_unstated() -> None:
    values = {
        "total:zero": PlaceholderValue(
            key="total:zero",
            value=0.0,
            unit=GWP.unit,
            method_id=GWP.id,
            family="fixture, IPCC 2021",
        ),
        "total:parts": PlaceholderValue(
            key="total:parts",
            value=4.0,
            unit=GWP.unit,
            method_id=GWP.id,
            family="fixture, IPCC 2021",
        ),
    }
    read = title_of("Ratio {{change(total:zero,total:parts)}}", values, None, {}, {}, "en")
    assert read.printed is None and read.causes == ["figure_unstated"]
    table = HydratedTable(kind="source_table", id="t", title="", state="ok")
    [entry] = report_check(
        document(),
        2,
        [source("a")],
        {"t": table},
        titles={"t": read},
        boundaries=[],
        items={},
    ).incomplete
    assert entry.causes == ["figure_unstated"]
    assert entry.reason == (
        "change(total:zero,total:parts): change(total:zero,total:parts) divides by zero"
    )


def test_a_title_citing_a_missing_ref_adds_figure_missing_once_beside_the_blocks_own() -> None:
    read = title_of("Total {{total:nope}} and {{total:gone}}", {}, None, {}, {}, "en")
    assert read.causes == ["figure_missing"]
    table = unavailable_table(
        SourceTableBlock(id="t", title="Total {{total:nope}}"),
        "unavailable",
        ["figure_missing"],
        "no figure",
    )
    [entry] = report_check(
        document(),
        2,
        [source("a")],
        {"t": table},
        titles={"t": read},
        boundaries=[],
        items={},
    ).incomplete
    assert entry.causes == ["figure_missing"]


def test_a_moved_title_stands_in_check_narratives_as_a_narrative_does() -> None:
    moved = [
        MovedFigure(
            key="total:parts", pinned=4.158, current=4.3659, unit="kg CO2-Eq", grade="review"
        )
    ]
    read = TitleRead(
        printed="Total 4.37 kg CO2-Eq",
        missing=[],
        causes=[],
        staleness="review",
        moved=moved,
    )
    plain = TitleRead(printed="Resultados 2024", missing=[], causes=[], staleness="none", moved=[])
    parts = HydratedTable(
        kind="portfolio_rollup", id="parts", title="Total 4.37 kg CO2-Eq", state="ok"
    )
    other = HydratedTable(kind="portfolio_rollup", id="plain", title="Resultados 2024", state="ok")
    check = report_check(
        document(),
        2,
        [source("a")],
        {"parts": parts, "plain": other},
        titles={"parts": read, "plain": plain},
        boundaries=[],
        items={},
    )
    assert [
        (status.block_id, status.staleness, status.moved, status.moved_sources, status.open_points)
        for status in check.narratives
    ] == [("parts", "review", moved, [], [])]


def test_the_narrative_staleness_gate_grades_titles_by_their_block_id() -> None:
    moved = [
        MovedFigure(
            key="total:parts", pinned=4.158, current=4.3659, unit="kg CO2-Eq", grade="review"
        )
    ]
    reviewed = TitleRead(
        printed="Total 4.37 kg CO2-Eq",
        missing=[],
        causes=[],
        staleness="review",
        moved=moved,
    )
    warned = evaluate_gate(
        gate("narrative_staleness"), [source("a")], [], [], "en", titles={"parts": reviewed}
    )
    assert warned.findings[0].outcome == "warn"
    assert warned.findings[0].detail.startswith("parts is review: total:parts ")
    rewritten = TitleRead(
        printed=None,
        missing=["total:nope: the report holds no value for total:nope"],
        causes=["figure_missing"],
        staleness="broken",
        moved=[],
    )
    failed = evaluate_gate(
        gate("narrative_staleness"), [source("a")], [], [], "en", titles={"parts": rewritten}
    )
    assert failed.findings[0].outcome == "fail"
    assert failed.findings[0].detail == "parts is broken"


def test_an_incomplete_block_names_at_least_one_cause() -> None:
    with pytest.raises(ValidationError):
        IncompleteBlock(block_id="n", kind="narrative", state="unavailable", causes=[], reason="")


def test_a_hydrated_report_holds_a_draft_exactly_when_it_does_not_pass() -> None:
    drawn = hydrated_report(
        {"sources": HydratedTable(kind="source_table", id="sources", title="Sources", state="ok")}
    )
    assert drawn.check.passed
    assert drawn.draft is None
    passing = drawn.model_dump(mode="json")
    passing["draft"] = {
        "heading": DRAFT_INCOMPLETE,
        "lines": [],
        "groups": [],
        "next": "review",
    }
    with pytest.raises(ValidationError, match="holds a draft while it passes"):
        HydratedReport.model_validate(passing)
    spread = SensitivityBlock(id="spread", alias="a", mode="tornado")
    gapped = hydrated_report(
        {
            "spread": unavailable_table(
                spread, "not_available", ["outside_the_engine"], "the port offers none"
            )
        }
    )
    assert not gapped.check.passed
    assert gapped.draft is not None
    failing = gapped.model_dump(mode="json")
    failing["draft"] = None
    with pytest.raises(ValidationError, match="holds no draft while it does not pass"):
        HydratedReport.model_validate(failing)


def test_a_background_and_a_linked_hotspot_key_their_rows_for_a_narrative_to_cite() -> None:
    linked = LinkedProcessRef(product_system_id=uuid.UUID(int=7), at_hash="e" * 64, code="part")
    background = BackgroundRef(database="ei", id="d2f8a1c0-0000-4000-8000-000000000000")
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[
            hotspot(background, 1.5, 0.375, name="transport"),
            hotspot(linked, 1.0, 0.25, name="part"),
        ],
        cut=no_cut(),
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert [row.key for row in table.rows] == [
        "d2f8a1c0_0000_4000_8000_000000000000",
        "00000000_0000_0000_0000_000000000007_part",
    ]
    transport, part = table.rows
    values = table_values(block, table, {GWP.id: GWP}, {"mix": source("mix")})
    narrative = NarrativeBlock(
        id="read",
        body=(
            "Transport and the part make "
            f"{{{{sum(share:parts:{transport.key},share:parts:{part.key})}}}} of the score."
        ),
    )
    [placed] = placeholders(narrative.body)
    assert [ref.text for ref in placed.term.refs] == [
        f"share:parts:{transport.key}",
        f"share:parts:{part.key}",
    ]
    assert term_value(placed.term, values, "en").value == pytest.approx(62.5)
    assert values[f"part:parts:{transport.key}"].value == pytest.approx(1.5)
    assert values[f"part:parts:{part.key}"].value == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("by", "line_word"),
    [("stage", "line_own"), ("path", "line_upstream")],
)
@pytest.mark.parametrize("language", ["en", "es"])
def test_a_withheld_contribution_keeps_its_own_line_before_share_unprinted(
    by: Decomposition, line_word: WordKey, language: Language
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by=by)
    if by == "stage":
        result = staged(2.0, [stage_part("mining", 3.0, 2.0), stage_part("end", -1.0, 2.0)])
    else:
        root = TreeNode(
            name="widget",
            location=None,
            score=2.0,
            fraction=1.0,
            level=0,
            children=[TreeNode(name="credit", location=None, score=-1.0, fraction=-0.5, level=1)],
        )
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="path",
            method=GWP,
            total=score(2.0),
            credit_loops=[],
            root=root,
            truncated=False,
        )
    table = contribution_table(block, source("mix"), result, GWP, language)
    assert table.unprinted == ["share"]
    assert table.notes == [said(line_word, language), said("share_unprinted", language)]


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_cut_list_with_a_credit_states_its_split_in_amounts(language: Language) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process", top_n=10)
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(100.0),
        credit_loops=[],
        processes=[
            hotspot(ForegroundRef(code="widget"), 70.0, 0.7, name="widget"),
            hotspot(ForegroundRef(code="credit"), -1.0, -0.01, name="credit"),
        ],
        cut=Cut(
            cutoff=0.01,
            below=3,
            below_burdens=30.2,
            below_credits=-2.1,
            unlisted=2,
            unlisted_burdens=10.0,
            unlisted_credits=-0.5,
        ),
    )
    table = contribution_table(block, source("mix"), result, GWP, language)
    assert table.unprinted == ["share"]
    assert table.notes[:2] == [said("line_direct", language), said("share_unprinted", language)]
    net = rendered(28.1, GWP.unit, 3, language)
    burdens = rendered(30.2, GWP.unit, 3, language)
    credits = rendered(-2.1, GWP.unit, 3, language)
    unlisted_net = rendered(9.5, GWP.unit, 3, language)
    unlisted_burdens = rendered(10.0, GWP.unit, 3, language)
    unlisted_credits = rendered(-0.5, GWP.unit, 3, language)
    if language == "en":
        below = (
            "3 processes under the 1\u202f% cut-off are not shown, "
            f"net {net}: {burdens} of burdens and {credits} of credits."
        )
        unlisted = (
            "2 more processes reach the 1\u202f% cut-off past the first 10, "
            f"net {unlisted_net}: {unlisted_burdens} of burdens and "
            f"{unlisted_credits} of credits."
        )
    else:
        below = (
            "3 procesos bajo el corte de 1\u202f% no se muestran, "
            f"neto {net}: {burdens} de cargas y {credits} de créditos."
        )
        unlisted = (
            "2 procesos más alcanzan el corte de 1\u202f% tras los primeros 10, "
            f"neto {unlisted_net}: {unlisted_burdens} de cargas y "
            f"{unlisted_credits} de créditos."
        )
    assert table.notes[2:] == [below, unlisted]
    assert all("%" not in note.replace("1\u202f%", "") for note in table.notes[2:])


def test_table_values_name_the_family_a_rollup_answers() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {
        "a": staged(3.0, [stage_part("use", 3.0, 3.0)]),
        "b": staged(1.0, [stage_part("use", 1.0, 1.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    values = table_values(block, table, {GWP.id: GWP}, sources)
    assert {value.family for value in values.values()} == {"fixture, IPCC 2021"}


def test_table_values_name_the_family_a_contribution_answers() -> None:
    block = ContributionBlock(id="parts", alias="a", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="widget"), 4.0, 1.0)],
        cut=no_cut(),
    )
    table = contribution_table(block, source("a"), result, GWP, "en")
    values = table_values(block, table, {GWP.id: GWP}, {"a": source("a")})
    assert {value.family for value in values.values()} == {"fixture, IPCC 2021"}


def test_table_values_name_the_family_a_comparison_answers() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id, WATER.id])
    sources = {"a": source("a")}
    scores = {"a": {GWP.id: score(1.5), WATER.id: score(2.0, WATER)}}
    methods = {GWP.id: GWP, WATER.id: WATER}
    table = comparison_table(block, sources, scores, methods, "en")
    values = table_values(block, table, methods, sources)
    assert values[f"score:a:{GWP.id}"].family == "fixture, IPCC 2021"
    assert values[f"score:a:{WATER.id}"].family == "fixture, EF v3.1"


def test_two_databases_with_one_impact_method_answer_two_families() -> None:
    other = Method.of(
        ("other", GWP.impact_method, GWP.impact_category, GWP.indicator),
        GWP.unit,
        direction=None,
        caveat=None,
    )
    block = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id, other.id])
    sources = {"a": source("a"), "b": source("b")}
    scores = {"a": {GWP.id: score(1.5)}, "b": {other.id: score(2.5, other)}}
    methods = {GWP.id: GWP, other.id: other}
    table = comparison_table(block, sources, scores, methods, "en")
    values = table_values(block, table, methods, sources)
    assert values[f"score:a:{GWP.id}"].family == "fixture, IPCC 2021"
    assert values[f"score:b:{other.id}"].family == "other, IPCC 2021"


def test_table_values_refuse_a_method_they_do_not_hold() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id])
    table = comparison_table(
        block,
        {"a": source("a")},
        {"a": {GWP.id: score(1.5)}},
        {GWP.id: GWP},
        "en",
    )
    with pytest.raises(Invalid, match=GWP.id):
        table_values(block, table, {}, {"a": source("a")})


def test_a_pin_holds_a_text_and_a_number_through_json() -> None:
    figures = {"score:a:gwp": 4.2, "meta:a:norma": "ISO 14067:2018"}
    pins = TitlePins.model_validate_json(TitlePins(figures=figures).model_dump_json())
    assert pins.figures == figures
    assert isinstance(pins.figures["score:a:gwp"], float)
    assert isinstance(pins.figures["meta:a:norma"], str)
    block = NarrativeBlock(id="read", body="Text", pinned=figures)
    back = NarrativeBlock.model_validate_json(block.model_dump_json())
    assert back.pinned == figures
    assert isinstance(back.pinned["score:a:gwp"], float)
    assert isinstance(back.pinned["meta:a:norma"], str)


def test_a_moved_figure_states_a_text_as_it_stands() -> None:
    text = MovedFigure(
        key="meta:a:norma",
        pinned="ISO 14067:2018",
        current="ISO 14067:2025",
        unit=None,
        grade="review",
    )
    number = MovedFigure(key="score:a:gwp", pinned=4.2, current=4.3, unit="kg", grade="review")
    assert moved_lines([text, number], [], "en") == [
        "meta:a:norma ISO 14067:2018 → ISO 14067:2025",
        "score:a:gwp 4.20 kg → 4.30 kg",
    ]


def separate_part(stage: str | None, score: float) -> StagePart:
    """One stage's part holding no process."""
    return StagePart(stage=stage, score=score, fraction=None, processes=[])


def test_separate_notes_state_each_stage_reported_separately_with_its_amount() -> None:
    parts = [separate_part("A", 3.0), separate_part("B", 1.0), separate_part("D", -2.0)]
    split = StageSplit(
        counted=[part for part in parts if part.stage != "D"],
        separate=[part for part in parts if part.stage == "D"],
        total=4.0,
        avoided=[],
        counted_avoided=[],
    )
    assert separate_notes(split, 1.0, GWP.unit, 3, "en") == [
        f"Reported separately: D (\u22122.00 {GWP.unit})."
    ]
    assert separate_notes(split, 1.0, GWP.unit, 3, "es") == [
        f"Informado por separado: D (\u22122,00 {GWP.unit})."
    ]
    scaled = split
    assert separate_notes(scaled, 2.0, GWP.unit, 3, "en") == [
        f"Reported separately: D (\u22124.00 {GWP.unit})."
    ]


def test_separate_notes_state_nothing_without_a_stage_reported_separately() -> None:
    parts = [separate_part("A", 3.0), separate_part("D", -2.0)]
    split = StageSplit(counted=parts, separate=[], total=4.0, avoided=[], counted_avoided=[])
    assert separate_notes(split, 1.0, GWP.unit, 3, "en") == []


def test_the_blocks_stating_stages_hold_no_stage_reported_separately() -> None:
    blocks = [
        (ContributionBlock, {"id": "parts", "alias": "a", "method_id": GWP.id, "by": "stage"}),
        (
            AttributionBlock,
            {"id": "diff", "base_alias": "a", "other_alias": "b", "method_id": GWP.id},
        ),
        (KeyResultBlock, {"id": "head", "alias": "a", "method_id": GWP.id}),
        (ModelGraphBlock, {"id": "graph", "alias": "a", "method_id": GWP.id}),
    ]
    for block_type, fields in blocks:
        with pytest.raises(ValidationError):
            block_type.model_validate({**fields, "apart": ["D"]})


def separate_stages(*parts: tuple[str, float], total: float = 2.0) -> ContributionResult:
    """A by-stage result over these named stages, each fraction read against the engine total."""
    return staged(total, [stage_part(stage, score, total) for stage, score in parts])


def test_a_stage_reported_separately_stands_last_with_its_amount_and_no_share() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = separate_stages(("A", 3.0), ("B", 1.0), ("D", -2.0))
    table = contribution_table(block, source("mix", apart=["D"]), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], [])
    assert table.total == 4.0
    assert [(row.key, row.label, row.separate) for row in table.rows] == [
        ("a", "A", False),
        ("b", "B", False),
        ("d", "D (reported separately)", True),
    ]
    assert [row.cells for row in table.rows] == [[3.0, 75.0], [1.0, 25.0], [-2.0, None]]
    assert [row.printed for row in table.rows] == [
        ["3.00", "75.0\u202f%"],
        ["1.00", "25.0\u202f%"],
        ["\u22122.00", ""],
    ]
    values = table_values(block, table, {GWP.id: GWP}, {"mix": source("mix", apart=["D"])})
    assert values["part:parts:d"].value == -2.0
    assert "the total does not hold it" in values["share:parts:d"].reason
    assert values["share:parts:a"].value == 75.0
    assert table.notes == [said("line_own_separate", "en")]
    spanish = contribution_table(block, source("mix", apart=["D"]), result, GWP, "es")
    assert spanish.notes[0] == said("line_own_separate", "es")


def test_contribution_stage_keys_stay_with_the_whole_model() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    total = 6.0
    result = staged(
        total,
        [
            stage_part("Use A", 1.0, total),
            stage_part("Use-A", 2.0, total),
            stage_part("C4", 3.0, total),
        ],
    )
    table = contribution_table(block, source("mix", apart=["Use A"]), result, GWP, "en")
    assert [row.key for row in table.rows] == ["use_a", "c4", "use_a_2"]


def test_a_stage_reported_separately_scales_its_amount_and_the_total_by_the_quantity() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = separate_stages(("A", 3.0), ("B", 1.0), ("D", -2.0))
    table = contribution_table(block, source("mix", quantity=2.0, apart=["D"]), result, GWP, "en")
    assert table.total == 8.0
    assert [row.cells for row in table.rows] == [[6.0, 75.0], [2.0, 25.0], [-4.0, None]]
    assert table.notes == [said("line_own_separate", "en")]


def test_a_ranked_contribution_stands_its_stages_reported_separately_last_in_declared_order() -> (
    None
):
    block = ContributionBlock(
        id="parts",
        alias="mix",
        method_id=GWP.id,
        by="stage",
        order="ranked",
    )
    result = separate_stages(("B", 1.0), ("A", 3.0), ("D", -2.0), ("E", -0.5), total=1.5)
    table = contribution_table(block, source("mix", apart=["E", "D"]), result, GWP, "en")
    assert [row.key for row in table.rows] == ["a", "b", "e", "d"]
    assert [row.separate for row in table.rows] == [False, False, True, True]
    assert table.total == 4.0
    assert [row.cells for row in table.rows] == [
        [3.0, 75.0],
        [1.0, 25.0],
        [-0.5, None],
        [-2.0, None],
    ]
    assert table.notes == [said("line_own_separate", "en")]


@pytest.mark.parametrize(
    ("a", "d", "total", "note"),
    [(2.0, -3.0, 0.0, "share_zero"), (1.0, -2.0, -1.0, "share_unprinted")],
)
def test_a_contribution_whose_counted_total_is_zero_or_below_prints_no_share(
    a: float, d: float, total: float, note: WordKey
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = separate_stages(("A", a), ("B", total - a), ("D", d), total=total + d)
    table = contribution_table(block, source("mix", apart=["D"]), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], ["share"])
    assert table.total == total * 1.0
    assert [row.separate for row in table.rows] == [False, False, True]
    assert table.notes[:2] == [said("line_own_separate", "en"), said(note, "en")]
    assert table.rows[-1].cells[1] is None


@pytest.mark.parametrize("by", ["process", "flow", "path"])
def test_a_contribution_by_process_flow_or_path_keeps_the_separate_note(
    by: Decomposition,
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by=by)
    if by == "process":
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            processes=[hotspot(ForegroundRef(code="widget"), 4.0, 1.0, name="widget")],
            cut=no_cut(),
        )
    elif by == "flow":
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="flow",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            flows=[
                FlowHotspot(
                    rank=1,
                    flow=ElementaryFlowRef(
                        database="bio", id="0c0f2b1e-0000-4000-8000-000000000000"
                    ),
                    name="Carbon dioxide, fossil",
                    compartment="air",
                    sub_compartment=None,
                    amount=4.0,
                    unit="kg",
                    score=4.0,
                    fraction=1.0,
                )
            ],
            cut=no_cut(),
        )
    else:
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="path",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            root=TreeNode(name="widget", location=None, score=4.0, fraction=1.0, level=0),
            truncated=False,
        )
    split = StageSplit(
        counted=[separate_part("A", 3.0), separate_part("B", 1.0)],
        separate=[separate_part("D", -2.0)],
        total=4.0,
        avoided=[],
        counted_avoided=[],
    )
    table = contribution_table(
        block,
        source("mix", apart=["D"]),
        result,
        GWP,
        "en",
        stage_split=split,
    )
    assert table.separate == ["D"]
    assert [row.separate for row in table.rows] == [False, True]
    assert table.rows[-1].label == "D (reported separately)"
    assert not any("Reported separately" in note for note in table.notes)


def test_a_stage_contribution_with_empty_separate_answers_as_before_field_by_field() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = separate_stages(("A", 3.0), ("B", 1.0), ("D", -2.0))
    table = contribution_table(block, source("mix", apart=[]), result, GWP, "en")
    assert table.total == 2.0
    assert [row.cells for row in table.rows] == [[3.0, 150.0], [1.0, 50.0], [-2.0, -100.0]]
    assert all(not row.separate for row in table.rows)
    assert table.state == "ok" and table.causes == []
    assert table.notes == [said("line_own", "en"), said("share_unprinted", "en")]


def test_a_stage_reported_separately_credit_hides_no_share_of_the_counted_stages() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    result = separate_stages(("A", 3.0), ("B", 1.0), ("D", -10.0), total=-6.0)
    table = contribution_table(block, source("mix", apart=["D"]), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], [])
    assert table.total == 4.0
    assert [row.cells for row in table.rows] == [[3.0, 75.0], [1.0, 25.0], [-10.0, None]]


@pytest.mark.parametrize("values", [6, 7, 8, 12, 13, 20])
def test_a_stage_matrix_layout_counts_only_its_stage_and_total_columns(values: int) -> None:
    columns = [
        TableColumn(key="unit", label="Unit", short_label="Unit"),
        *(
            TableColumn(key=f"stage_{index}", label=f"Stage {index}", short_label=f"Stage {index}")
            for index in range(values - 1)
        ),
        TableColumn(key="total", label="Total", short_label="Total"),
    ]
    table = HydratedTable(
        kind="stage_matrix",
        id="matrix",
        title="Matrix",
        state="ok",
        columns=columns,
        rows=[
            TableRow(key="a", label="A", cells=["kg"] + [1.0] * values, printed=[""] * (values + 1))
        ],
    )
    layout = table_layout(table)
    assert layout.transposed is False
    assert layout.wide is (values >= 7)
    if values <= 12:
        assert layout.parts == [[0, *range(1, values + 1)]]
    else:
        first = [0, *range(1, 13)]
        second = [0, *range(13, values + 1)]
        assert layout.parts == [first, second]


def boundary_document(
    blocks: list[object],
    *,
    apart: list[str] | None = None,
    language: Language = "en",
) -> ReportDocument:
    """A report of source a, holding these blocks and source settings."""
    return ReportDocument(
        id=uuid.UUID(int=4),
        title="Study",
        language=language,
        sources=[
            SourceRef(
                alias="a",
                product_system_id=uuid.uuid5(uuid.NAMESPACE_DNS, "a"),
                content_hash=HASH,
                reported_separately=ReportedSeparately(
                    avoided_products=False, stages=[] if apart is None else list(apart)
                ),
            )
        ],
        groups=[NamedGroup(id="findings", title="Findings", blocks=blocks)],
    )


def headline_item(block_id: str = "h", caption: str = "Headline") -> SectionItem:
    """The section item of a headline block."""
    return SectionItem(
        id=block_id,
        number=None,
        label=None,
        caption=caption,
        footnote=None,
        chart=None,
        table=False,
        width="full",
    )


def test_report_check_keeps_each_source_s_boundary_and_names_an_undecided_one() -> None:
    held = source("a", apart=[], counted=["materials", "assembly"], decided=False)
    boundary = SourceBoundary(
        alias="a",
        counted=["materials", "assembly"],
        stages_out=[],
        decided=False,
        taken={GWP.id: [TakenAway(label="assembly", score=-163.7, credit=False)]},
        counts_avoided=False,
        separates_avoided=False,
        unmarked=[],
        counted_avoided=[],
    )
    check = report_check(document(), 2, [held], {}, {}, boundaries=[boundary], items={})
    assert check.boundaries == [boundary]
    assert check.open == [
        OpenPoint(
            alias="a",
            block_id=None,
            text=(
                "a counts every stage and nobody decided it: materials, assembly. "
                "Say which are reported separately, or that every one counts."
            ),
        )
    ]
    assert check.passed


def test_report_check_asks_why_a_headline_counts_a_credit_when_nothing_is_separate() -> None:
    held = source("a", apart=[], counted=["D"], decided=True)
    boundary = SourceBoundary(
        alias="a",
        counted=["D"],
        stages_out=[],
        decided=True,
        taken={GWP.id: [TakenAway(label="D", score=-163.7, credit=False)]},
        counts_avoided=False,
        separates_avoided=False,
        unmarked=[],
        counted_avoided=[],
    )
    raw = KeyResultBlock(id="h", title="Headline", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Headline",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken="This total counts amounts below zero: D (\u2212163.7 kg CO2-Eq).",
    )
    check = report_check(
        boundary_document([raw], apart=[]),
        2,
        [held],
        {"h": hydrated},
        {},
        boundaries=[boundary],
        items={
            "h": SectionItem(
                id="h",
                number=None,
                label=None,
                caption="Headline",
                footnote=None,
                chart=None,
                table=False,
                width="full",
            )
        },
    )
    assert check.open == [
        OpenPoint(
            alias="a",
            block_id="h",
            text=(
                "Headline counts amounts below zero: D (\u2212163.7 kg CO2-Eq). "
                "Report them separately on a, or say in the text why they count."
            ),
        )
    ]
    assert check.passed


def test_report_check_opens_nothing_for_a_reported_stage_that_counts_a_credit() -> None:
    held = source("a", apart=["D"], counted=["A1-A3"], decided=True)
    boundary = SourceBoundary(
        alias="a",
        counted=["A1-A3"],
        stages_out=["D"],
        decided=True,
        taken={GWP.id: [TakenAway(label="A1-A3", score=-1376.0, credit=False)]},
        counts_avoided=False,
        separates_avoided=False,
        unmarked=[],
        counted_avoided=[],
    )
    raw = KeyResultBlock(id="h", title="Headline", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Headline",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken="This total counts amounts below zero: A1-A3 (−1376 kg CO2-Eq).",
    )
    check = report_check(
        boundary_document([raw], apart=["D"]),
        2,
        [held],
        {"h": hydrated},
        {},
        boundaries=[boundary],
        items={},
    )
    assert check.open == []
    assert check.passed


def test_report_check_names_a_counted_avoided_product_a_substitution_credit() -> None:
    held = source(
        "a",
        apart=[],
        counted=["C4"],
        avoided=["heat from natural gas", "power standing beside"],
        counts_avoided=True,
    )
    boundary = SourceBoundary(
        alias="a",
        counted=["C4"],
        stages_out=[],
        decided=True,
        taken={GWP.id: [TakenAway(label="C4", score=-163.7, credit=True)]},
        counted_avoided=["heat from natural gas"],
        counts_avoided=True,
        separates_avoided=False,
        unmarked=[],
    )
    raw = KeyResultBlock(id="h", title="Headline", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Headline",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken="This total counts substitution credits: C4 (\u2212163.7 kg CO2-Eq).",
    )
    check = report_check(
        boundary_document([raw], apart=[]),
        2,
        [held],
        {"h": hydrated},
        {},
        boundaries=[boundary],
        items={
            "h": SectionItem(
                id="h",
                number=None,
                label=None,
                caption="Headline",
                footnote=None,
                chart=None,
                table=False,
                width="full",
            )
        },
    )
    assert check.open == [
        OpenPoint(
            alias="a",
            block_id="h",
            text=(
                "Headline counts substitution credits for the avoided products heat from natural "
                "gas, lowering the total: C4 (\u2212163.7 kg CO2-Eq). "
                "Report them separately on a, or say in the text why they count."
            ),
        )
    ]


def test_report_check_names_a_counted_credit_beside_a_reported_stage_and_no_other_amount() -> None:
    held = source(
        "a",
        apart=["D"],
        counted=["A1-A3", "C4"],
        avoided=["heat from natural gas"],
        counts_avoided=True,
        separates_avoided=True,
    )
    boundary = SourceBoundary(
        alias="a",
        counted=["A1-A3", "C4"],
        stages_out=["D"],
        decided=True,
        taken={
            GWP.id: [
                TakenAway(label="C4", score=-163.7, credit=True),
                TakenAway(label="A1-A3", score=-1376.0, credit=False),
            ]
        },
        counted_avoided=["heat from natural gas"],
        counts_avoided=True,
        separates_avoided=True,
        unmarked=[],
    )
    raw = KeyResultBlock(id="h", title="Headline", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Headline",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken=(
            "This total counts substitution credits: C4 (\u2212163.7 kg CO2-Eq). "
            "This total counts amounts below zero: A1-A3 (\u22121376 kg CO2-Eq)."
        ),
    )
    check = report_check(
        boundary_document([raw], apart=["D"]),
        2,
        [held],
        {"h": hydrated},
        {},
        boundaries=[boundary],
        items={"h": headline_item()},
    )
    assert check.open == [
        OpenPoint(
            alias="a",
            block_id="h",
            text=(
                "Headline counts substitution credits for the avoided products heat from "
                "natural gas, lowering the total: C4 (\u2212163.7 kg CO2-Eq). "
                "Report them separately on a, or say in the text why they count."
            ),
        )
    ]


def test_report_check_names_credits_and_other_amounts_each_alone() -> None:
    held = source(
        "a",
        apart=[],
        counted=["A1-A3", "C4"],
        avoided=["heat from natural gas"],
        counts_avoided=True,
    )
    boundary = SourceBoundary(
        alias="a",
        counted=["A1-A3", "C4"],
        stages_out=[],
        decided=True,
        taken={
            GWP.id: [
                TakenAway(label="C4", score=-163.7, credit=True),
                TakenAway(label="A1-A3", score=-1376.0, credit=False),
            ]
        },
        counted_avoided=["heat from natural gas"],
        counts_avoided=True,
        separates_avoided=False,
        unmarked=[],
    )
    raw = KeyResultBlock(id="h", title="Headline", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Headline",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken=(
            "This total counts substitution credits: C4 (\u2212163.7 kg CO2-Eq). "
            "This total counts amounts below zero: A1-A3 (\u22121376 kg CO2-Eq)."
        ),
    )
    check = report_check(
        boundary_document([raw], apart=[]),
        2,
        [held],
        {"h": hydrated},
        {},
        boundaries=[boundary],
        items={"h": headline_item()},
    )
    assert [point.text for point in check.open] == [
        (
            "Headline counts substitution credits for the avoided products heat from natural "
            "gas, lowering the total: C4 (\u2212163.7 kg CO2-Eq). "
            "Report them separately on a, or say in the text why they count."
        ),
        (
            "Headline counts amounts below zero: A1-A3 (\u22121376 kg CO2-Eq). "
            "Report them separately on a, or say in the text why they count."
        ),
    ]


def test_report_check_names_a_counted_credit_in_spanish_as_products() -> None:
    held = source(
        "a",
        apart=[],
        counted=["C4"],
        avoided=["heat from natural gas"],
        counts_avoided=True,
    )
    boundary = SourceBoundary(
        alias="a",
        counted=["C4"],
        stages_out=[],
        decided=True,
        taken={GWP.id: [TakenAway(label="C4", score=-163.7, credit=True)]},
        counted_avoided=["heat from natural gas"],
        counts_avoided=True,
        separates_avoided=False,
        unmarked=[],
    )
    raw = KeyResultBlock(id="h", title="Resultado", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Resultado",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken="Este total cuenta créditos por sustitución: C4 (\u2212163,7 kg CO2-Eq).",
    )
    check = report_check(
        boundary_document([raw], apart=[], language="es"),
        2,
        [held],
        {"h": hydrated},
        {},
        boundaries=[boundary],
        items={"h": headline_item(caption="Resultado")},
    )
    assert [point.text for point in check.open] == [
        (
            "Resultado cuenta créditos por sustitución de los productos evitados heat from "
            "natural gas, que bajan el total: C4 (\u2212163,7 kg CO2-Eq). "
            "Infórmalos por separado en a, o di en el texto por qué cuentan."
        )
    ]


def test_report_check_opens_an_unmarked_negative_amount_from_its_boundary() -> None:
    held = source("a", apart=[])
    boundary = SourceBoundary(
        alias="a",
        counted=[],
        stages_out=[],
        decided=True,
        counts_avoided=False,
        separates_avoided=False,
        unmarked=["widget · steel at -1"],
        counted_avoided=[],
    )
    check = report_check(
        boundary_document([], apart=[]),
        2,
        [held],
        {},
        {},
        boundaries=[boundary],
        items={},
    )
    assert check.open == [
        OpenPoint(
            alias="a",
            block_id=None,
            text=said(
                "boundary_open_negative",
                "en",
                source="a",
                exchange="widget · steel at -1",
            ),
        )
    ]


@pytest.mark.parametrize("language", ["en", "es"])
def test_report_check_names_an_undecided_source_with_its_avoided_products(
    language: Language,
) -> None:
    held = source(
        "a",
        label="Viga",
        apart=[],
        counted=[],
        avoided=["heat from natural gas"],
        decided=False,
    )
    check = report_check(
        boundary_document([], apart=[], language=language),
        2,
        [held],
        {},
        {},
        boundaries=[],
        items={},
    )
    assert check.open == [
        OpenPoint(
            alias="a",
            block_id=None,
            text=said(
                "boundary_open_undecided_avoided",
                language,
                source="Viga",
                avoided="heat from natural gas",
            ),
        )
    ]


def test_a_source_carrying_per_parameter_is_refused() -> None:
    with pytest.raises(ValidationError, match="per_parameter"):
        SourceRef.model_validate(
            {
                "alias": "a",
                "product_system_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, "a")),
                "content_hash": HASH,
                "per_parameter": "density",
            }
        )


def test_report_check_keeps_one_open_point_of_one_text_with_its_first_block() -> None:
    held = source("a", apart=[], counted=["D"], decided=True)
    boundary = SourceBoundary(
        alias="a",
        counted=["D"],
        stages_out=[],
        decided=True,
        taken={GWP.id: [TakenAway(label="D", score=-163.7, credit=False)]},
        counts_avoided=False,
        separates_avoided=False,
        unmarked=[],
        counted_avoided=[],
    )
    blocks = [
        KeyResultBlock(id=f"h{index}", title="Headline", alias="a", method_id=GWP.id)
        for index in range(3)
    ]
    items = {
        block.id: SectionItem(
            id=block.id,
            number=None,
            label=None,
            caption="Headline",
            footnote=None,
            chart=None,
            table=False,
            width="full",
        )
        for block in blocks
    }
    hydrated = {
        block.id: HydratedHeadline(
            kind="key_result",
            id=block.id,
            title="Headline",
            state="ok",
            method_id=GWP.id,
            unit=GWP.unit,
            taken="This total counts amounts below zero: D (\u2212163.7 kg CO2-Eq).",
        )
        for block in blocks
    }
    check = report_check(
        boundary_document(blocks, apart=[]),
        2,
        [held],
        hydrated,
        {},
        boundaries=[boundary],
        items=items,
    )
    assert check.open == [
        OpenPoint(
            alias="a",
            block_id="h0",
            text=(
                "Headline counts amounts below zero: D (\u2212163.7 kg CO2-Eq). "
                "Report them separately on a, or say in the text why they count."
            ),
        )
    ]


def test_report_check_requires_boundaries_as_a_caller_s_argument() -> None:
    with pytest.raises(TypeError):
        report_check(document(), 2, [source("a")], {}, {}, items={})


def test_report_check_raises_when_a_headline_s_method_is_missing_from_its_boundary() -> None:
    held = source("a", apart=[], counted=["D"], decided=True)
    boundary = SourceBoundary(
        alias="a",
        counted=["D"],
        stages_out=[],
        decided=True,
        taken={},
        counts_avoided=False,
        separates_avoided=False,
        unmarked=[],
        counted_avoided=[],
    )
    raw = KeyResultBlock(id="h", title="Headline", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Headline",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken="This total counts amounts below zero: D (\u2212163.7 kg CO2-Eq).",
    )
    with pytest.raises(KeyError):
        report_check(
            boundary_document([raw], apart=[]),
            2,
            [held],
            {"h": hydrated},
            {},
            boundaries=[boundary],
            items={},
        )


def test_report_check_raises_when_a_headline_source_has_no_boundary() -> None:
    held = source("a", apart=[], counted=["D"], decided=True)
    raw = KeyResultBlock(id="h", title="Headline", alias="a", method_id=GWP.id)
    hydrated = HydratedHeadline(
        kind="key_result",
        id="h",
        title="Headline",
        state="ok",
        method_id=GWP.id,
        unit=GWP.unit,
        taken="This total counts amounts below zero: D (\u2212163.7 kg CO2-Eq).",
    )
    with pytest.raises(KeyError):
        report_check(
            boundary_document([raw], apart=[]),
            2,
            [held],
            {"h": hydrated},
            {},
            boundaries=[],
            items={},
        )


def test_report_check_opens_nothing_for_an_undecided_source_of_no_stage() -> None:
    held = source("a", apart=[], counted=[], decided=False)
    check = report_check(document(), 2, [held], {}, {}, boundaries=[], items={})
    assert check.open == []
    assert check.passed


def test_open_points_leave_passed_as_it_was() -> None:
    held = source("a", apart=[], counted=["A"], decided=False)
    passing = report_check(document(), 2, [held], {}, {}, boundaries=[], items={})
    assert passing.open
    assert passing.passed
    blank = unavailable_table(
        SourceTableBlock(id="t", title="Sources"), "unavailable", ["no_rows"], "no row"
    )
    failing = report_check(document(), 2, [held], {"t": blank}, {}, boundaries=[], items={})
    assert failing.open
    assert not failing.passed


@pytest.mark.parametrize("model", [HydratedSource, Side, SourceBoundary])
def test_no_maker_states_no_avoided_fields_by_default(model: type[object]) -> None:
    fields = model.model_fields
    assert fields["counts_avoided"].is_required()
    assert fields["separates_avoided"].is_required()


def test_a_side_must_state_what_it_does_with_avoided_products() -> None:
    with pytest.raises(ValidationError):
        Side.model_validate({"source": "a", "stages_out": [], "counted": []})
    with pytest.raises(ValidationError):
        SourceBoundary.model_validate(
            {"alias": "a", "stages_out": [], "counted": [], "decided": True}
        )


def test_separate_names_names_the_stages_then_the_avoided_label_once() -> None:
    held = source("a", apart=["D"], avoided_label="Avoided products", separates_avoided=True)
    assert separate_names(held) == ["D", "Avoided products"]
    same = source("a", apart=["D"], avoided_label="D", separates_avoided=True)
    assert separate_names(same) == ["D"]


def test_cited_side_is_the_one_maker_of_a_cited_side() -> None:
    held = source("a", apart=["D"], counted=["A"], counts_avoided=True)
    assert cited_side(held) == Side(
        source="a",
        stages_out=["D"],
        counted=["A"],
        counts_avoided=True,
        separates_avoided=False,
    )


def avoided_part(stage: str, score: float, name: str = "heat from natural gas") -> AvoidedPart:
    return AvoidedPart(
        taken_by=ForegroundRef(code="widget"),
        taken_by_name="widget assembly",
        stage=stage,
        exchange_id=uuid.uuid4(),
        type="product",
        ref=BackgroundRef(database=FIXTURE_DATABASE.name, id="steel"),
        name=name,
        location="GLO",
        score=score,
        counted=False,
    )


def test_a_contribution_by_process_lists_each_avoided_product_beside_the_total_as_a_row() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[hotspot(ForegroundRef(code="widget"), 4.0, 1.0, name="widget assembly")],
        cut=no_cut(),
    )
    entries = [
        avoided_part("Avoided products", -1.5),
        avoided_part("Avoided products", -0.5, name="electricity at medium voltage"),
    ]
    split = StageSplit(
        counted=[separate_part("A", 4.0)],
        separate=[
            separate_part("D", 1.0),
            separate_part("Avoided products", -2.0),
        ],
        total=4.0,
        avoided=entries,
        counted_avoided=[],
    )
    held = source("mix", stages_out=["D"], avoided_label="Avoided products", separates_avoided=True)
    table = contribution_table(block, held, result, GWP, "en", stage_split=split)
    assert [row.separate for row in table.rows] == [False, True, True, True]
    assert table.rows[1].key == "d"
    assert table.rows[1].label == "D (reported separately)"
    assert table.rows[1].cells == [1.0, None]
    avoided_rows = table.rows[2:]
    assert [row.cells for row in avoided_rows] == [[-1.5, None], [-0.5, None]]
    assert all("taken by widget assembly" in row.label for row in avoided_rows)
    assert all("heat from natural gas" in row.label for row in avoided_rows[:1])
    assert all("credit" not in row.label for row in avoided_rows)
    assert table.notes[-1] == (
        f"Reported separately: Avoided products ({rendered(-2.0, GWP.unit, block.digits, 'en')})."
    )


@pytest.mark.parametrize("by", ["flow", "path"])
def test_a_contribution_by_flow_or_path_labels_its_avoided_row_as_reported_separately(
    by: Decomposition,
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by=by)
    if by == "flow":
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="flow",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            flows=[
                FlowHotspot(
                    rank=1,
                    flow=ElementaryFlowRef(
                        database="bio", id="0c0f2b1e-0000-4000-8000-000000000000"
                    ),
                    name="Carbon dioxide, fossil",
                    compartment="air",
                    sub_compartment=None,
                    amount=4.0,
                    unit="kg",
                    score=4.0,
                    fraction=1.0,
                )
            ],
            cut=no_cut(),
        )
    else:
        result = ContributionResult(
            database=FIXTURE_DATABASE,
            by="path",
            method=GWP,
            total=score(4.0),
            credit_loops=[],
            root=TreeNode(name="widget", location=None, score=4.0, fraction=1.0, level=0),
            truncated=False,
        )
    split = StageSplit(
        counted=[separate_part("A", 4.0)],
        separate=[separate_part("Avoided products", -2.0)],
        total=4.0,
        avoided=[avoided_part("Avoided products", -2.0)],
        counted_avoided=[],
    )
    held = source("mix", avoided_label="Avoided products", separates_avoided=True)
    table = contribution_table(block, held, result, GWP, "en", stage_split=split)
    row = table.rows[-1]
    assert row.separate is True
    assert row.label == "Avoided products (reported separately)"
    assert row.cells[0] == pytest.approx(-2.0)
    assert row.cells[1] is None
    assert not any("Reported separately" in note for note in table.notes)


def test_a_contribution_by_flow_lists_the_parts_beside_the_total_as_rows() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="flow")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="flow",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        flows=[
            FlowHotspot(
                rank=1,
                flow=ElementaryFlowRef(database="bio", id="0c0f2b1e-0000-4000-8000-000000000000"),
                name="Carbon dioxide, fossil",
                compartment="air",
                sub_compartment=None,
                amount=4.0,
                unit="kg",
                score=4.0,
                fraction=1.0,
            )
        ],
        cut=no_cut(),
    )
    split = StageSplit(
        counted=[separate_part("A", 4.0)],
        separate=[separate_part("D", -1.0)],
        total=4.0,
        avoided=[],
        counted_avoided=[],
    )
    held = source("mix", stages_out=["D"])
    table = contribution_table(block, held, result, GWP, "en", stage_split=split)
    assert [row.separate for row in table.rows] == [False, True]
    assert table.rows[-1].label == "D (reported separately)"
    assert table.rows[-1].cells == [-1.0, None]
    assert not any("Reported separately" in note for note in table.notes)


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_turned_avoided_part_above_zero_prints_its_amount_and_no_share(
    language: Language,
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    split = StageSplit(
        counted=[separate_part("A", 4.0)],
        separate=[separate_part("Avoided products", 20.0)],
        total=4.0,
        avoided=[avoided_part("Avoided products", 20.0, name="heat from natural gas")],
        counted_avoided=[],
    )
    held = source("mix", avoided_label="Avoided products", separates_avoided=True)
    table = contribution_table(block, held, split, GWP, language)
    row = table.rows[-1]
    assert row.cells == [20.0, None]
    assert "20" in row.printed[0] and "\u2212" not in row.printed[0]
    assert row.printed[1] == ""
    assert row.separate is True
    values = table_values(block, table, {GWP.id: GWP}, {"mix": held})
    assert values["part:parts:avoided_products"].value == 20.0
    assert "the total does not hold it" in values["share:parts:avoided_products"].reason
    assert "credit" not in row.label.lower() and "crédito" not in row.label.lower()


def test_a_rollup_by_stage_names_the_avoided_products_once_when_labels_agree_and_once_a_label() -> (
    None
):
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {
        "a": source("a", avoided_label="Avoided products", separates_avoided=True),
        "b": source("b", avoided_label="Avoided products", separates_avoided=True),
    }
    decomposed = {
        alias: StageSplit(
            counted=[separate_part("A", 4.0)],
            separate=[separate_part("Avoided products", -1.0)],
            total=4.0,
            avoided=[avoided_part("Avoided products", -1.0)],
            counted_avoided=[],
        )
        for alias in sources
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert table.separate == ["Avoided products"]
    differing = {
        "a": source("a", avoided_label="Avoided products", separates_avoided=True),
        "b": source("b", avoided_label="D", separates_avoided=True),
    }
    mixed = {
        alias: StageSplit(
            counted=[separate_part("A", 4.0)],
            separate=[separate_part(label, -1.0)],
            total=4.0,
            avoided=[avoided_part(label, -1.0)],
            counted_avoided=[],
        )
        for alias, label in (("a", "Avoided products"), ("b", "D"))
    }
    other = rollup_table(block, differing, mixed, GWP, "en")
    assert other.separate == ["Avoided products", "D"]


def test_located_leaves_a_name_alone_with_no_location_or_an_empty_one() -> None:
    assert located("remainder", "") == "remainder"
    assert located("remainder", None) == "remainder"
    assert located("Steel", "GLO") == "Steel [GLO]"
