from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from ecosemantic.compute.narrative import placeholders, term_value
from ecosemantic.compute.presentation import about_of, report_methods, sections_of
from ecosemantic.compute.reports import (
    BareNumberFinding,
    HydratedNarrative,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    MovedFigure,
    MovedSource,
    NarrativeCheck,
    PlaceholderValue,
    ReportCheck,
    TableColumn,
    TableRow,
    comparison_table,
    contribution_table,
    evaluate_gate,
    keyed,
    look_state,
    moved_lines,
    printed_cell,
    report_check,
    rollup_table,
    row_key,
    sensitivity_table,
    source_table,
    table_values,
    unavailable_table,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stages import StageInput, StagePart, StageProcess
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Actor, Method
from ecosemantic.model.refs import (
    BackgroundRef,
    ElementaryFlowRef,
    ForegroundRef,
    LinkedProcessRef,
)
from ecosemantic.ports.reports import (
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    GateNotice,
    NarrativeBlock,
    ReportDocument,
    ReportLogEntry,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
)
from ecosemantic.ports.types import (
    Cut,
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
    held = {
        "alias": alias,
        "label": alias,
        "product_system_id": uuid.uuid5(uuid.NAMESPACE_DNS, alias),
        "content_hash": HASH,
        "short_hash": f"{HASH[:6]}…{HASH[-4:]}",
        "variant": None,
        "quantity": 1.0,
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
    }
    return HydratedSource(**(held | fields))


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
    assert printed_cell(37.142, share) == "37.1%"
    assert printed_cell(1.8476, score_column) == "1.85"
    assert printed_cell(3.0, level) == "3"
    assert printed_cell(6.0, draws) == "6"
    assert printed_cell(HASH, hashed) == f"{HASH[:6]}…{HASH[-4:]}"
    assert printed_cell("Alpha", score_column) == "Alpha"
    assert printed_cell(None, score_column) == ""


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
        block, "not_available", "a sankey is a calculation the calculation port does not offer"
    )
    assert (table.kind, table.id, table.state) == ("contribution", "sankey", "not_available")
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
    table = comparison_table(block, sources, scores, {GWP.id: GWP, WATER.id: WATER})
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
    table = comparison_table(block, sources, scores, {GWP.id: GWP})
    assert [row.label for row in table.rows] == ["base", "PPA solar 60%"]
    assert [(column.short_label, column.label) for column in table.columns] == [
        (GWP_LABEL, GWP_FULL)
    ]


def test_a_comparison_states_a_method_it_knows_no_name_for() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=["m_0123456789"])
    table = comparison_table(block, {"a": source("a")}, {"a": {}}, {})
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
    table = comparison_table(block, {"a": source("a")}, scores, {GWP.id: GWP, other.id: other})
    assert [column.short_label for column in table.columns] == [
        f"{GWP_LABEL} (IPCC 2021)",
        f"{GWP_LABEL} (EF v3.1)",
    ]


def test_a_comparison_names_each_source_state_and_each_score_it_lacks() -> None:
    block = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id, WATER.id])
    sources = {"a": source("a"), "b": source("b", state="variant_stale")}
    scores = {"a": {GWP.id: score(1.5)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP, WATER.id: WATER})
    assert table.rows[0].cells == [1.5, None]
    assert table.rows[1].cells == [None, None]
    assert table.missing == [f"a:{WATER.id}"]
    assert table.state == "partial"
    assert table.reason is not None
    assert f"a:{WATER.id}" in table.reason and "b is variant_stale" in table.reason


def test_a_comparison_no_source_could_be_read_for_is_unavailable() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id])
    table = comparison_table(block, {"a": source("a", state="system_missing")}, {}, {GWP.id: GWP})
    assert table.state == "unavailable"
    assert table.rows[0].cells == [None]
    assert table.missing == []
    assert table.reason == "a is system_missing"


def test_a_rollup_by_source_states_each_total_and_its_share() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {"a": source("a"), "b": source("b", quantity=2.0)}
    decomposed = {
        "a": staged(4.0, [stage_part("use", 4.0, 4.0)]),
        "b": staged(6.0, [stage_part("use", 6.0, 6.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP)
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
    table = rollup_table(block, sources, decomposed, GWP)
    assert [(row.key, row.label, row.cells) for row in table.rows] == [
        ("baseline", "baseline", [4.0, 50.0]),
        ("alternative", "alternative", [4.0, 50.0]),
    ]
    assert table.total == 8.0
    assert table.state == "ok"
    assert table.reason is None


def test_a_rollup_by_role_leaves_out_a_source_with_no_role_and_names_it() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="role")
    sources = {"a": source("a", role="baseline"), "b": source("b")}
    decomposed = {
        "a": staged(1.0, [stage_part("use", 1.0, 1.0)]),
        "b": staged(3.0, [stage_part("use", 3.0, 3.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP)
    assert [row.key for row in table.rows] == ["baseline"]
    # the total sums every source that could be scored, including the one of no role
    assert table.rows[0].cells == [1.0, 25.0] and table.total == 4.0
    assert table.reason == "b names no role"


def test_a_rollup_by_stage_sums_each_stage_in_the_order_the_sources_meet_them() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {"a": source("a"), "b": source("b", quantity=2.0)}
    decomposed = {
        "a": staged(4.0, [stage_part("Use phase", 3.0, 4.0), stage_part(None, 1.0, 4.0)]),
        "b": staged(6.0, [stage_part("end of life", 2.0, 6.0), stage_part("Use phase", 4.0, 6.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP)
    assert [(row.key, row.label) for row in table.rows] == [
        ("use_phase", "Use phase"),
        ("no_stage", "no stage"),
        ("end_of_life", "end of life"),
    ]
    assert [row.cells[0] for row in table.rows] == [3.0 + 8.0, 1.0, 4.0]
    assert table.total == 16.0
    assert table.rows[0].cells == [11.0, pytest.approx(68.75)]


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
    table = rollup_table(block, sources, decomposed, GWP)
    assert [(row.key, row.label) for row in table.rows] == [
        ("direct", "direct"),
        ("linked", "linked systems"),
        ("background", "background"),
    ]
    assert [row.cells[0] for row in table.rows] == [2.0, 2.0, 4.0]
    assert sum(row.cells[0] for row in table.rows) == table.total


def test_a_rollup_states_unavailable_without_a_method_or_a_source_it_could_score() -> None:
    without_method = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="source")
    sources = {"a": source("a")}
    table = rollup_table(without_method, sources, {"a": staged(4.0, [])}, None)
    assert (table.state, table.rows) == ("unavailable", [])
    assert table.reason is not None and GWP.id in table.reason
    unscored = rollup_table(without_method, {"a": source("a", state="database_missing")}, {}, GWP)
    assert (unscored.state, unscored.rows, unscored.total) == ("unavailable", [], None)
    assert unscored.reason == "a is database_missing"


def test_a_rollup_over_a_total_of_zero_states_no_share() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {"a": staged(0.0, []), "b": staged(0.0, [])}
    table = rollup_table(block, sources, decomposed, GWP)
    assert [row.cells for row in table.rows] == [[0.0, None], [0.0, None]]
    assert table.total == 0.0 and table.state == "partial"
    assert table_values(table) == {
        "total:roll": PlaceholderValue(
            key="total:roll", value=0.0, unit="kg CO2-Eq", method_id=GWP.id
        ),
        "part:roll:a": PlaceholderValue(
            key="part:roll:a", value=0.0, unit="kg CO2-Eq", method_id=GWP.id
        ),
        "part:roll:b": PlaceholderValue(
            key="part:roll:b", value=0.0, unit="kg CO2-Eq", method_id=GWP.id
        ),
    }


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
        share=None,
        below_score=0.0,
        unlisted=0,
        unlisted_share=None,
        unlisted_score=0.0,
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
            share=0.01,
            below_score=-0.2,
            unlisted=1,
            unlisted_share=0.05,
            unlisted_score=0.1,
        ),
    )
    table = contribution_table(block, source("mix", quantity=2.0), result, GWP)
    assert [column.key for column in table.columns] == ["score", "share"]
    assert [column.unit for column in table.columns] == ["kg CO2-Eq", "%"]
    assert [(row.key, row.label) for row in table.rows] == [
        ("steel_low_alloy", "steel production [RER]"),
        ("steel_low_alloy_2", "steel, second [RER]"),
        ("d2f8a1c0_0000_4000_8000_000000000000", "transport [RER]"),
        ("00000000_0000_0000_0000_000000000007_part", "part [RER]"),
        ("rest", "rest"),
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
    table = contribution_table(block, source(), result, GWP)
    assert [row.label for row in table.rows] == ["widget"]
    assert [row.key for row in table.rows] == ["widget"]
    assert [row.cells[1] for row in table.rows] == [40.0]
    bare = result.model_copy(
        update={
            "processes": [hotspot(ForegroundRef(code="widget"), 1.0, None, "widget")],
            "cut": None,
        }
    )
    assert contribution_table(block, source(), bare, GWP).state == "partial"
    assert [row.key for row in contribution_table(block, source(), bare, GWP).rows] == ["widget"]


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
    table = contribution_table(block, source(), result, GWP)
    assert [(row.key, row.label) for row in table.rows] == [
        ("0c0f2b1e_0000_4000_8000_000000000000", "Carbon dioxide, fossil (air)"),
        ("6a1b2c3d_0000_4000_8000_000000000000", "Methane, fossil (air)"),
    ]
    assert [row.cells for row in table.rows] == [[3.0, 75.0], [1.0, 25.0]]
    assert [column.key for column in table.columns] == ["score", "share"]


def test_a_contribution_over_stages_states_each_stage_as_the_rollup_does() -> None:
    block = ContributionBlock(id="stages", alias="mix", method_id=GWP.id, by="stage")
    result = staged(4.0, [stage_part("Use phase", 3.0, 4.0), stage_part(None, 1.0, 4.0)])
    table = contribution_table(block, source("mix", quantity=2.0), result, GWP)
    assert [(row.key, row.label, row.cells) for row in table.rows] == [
        ("use_phase", "Use phase", [6.0, 75.0]),
        ("no_stage", "no stage", [2.0, 25.0]),
    ]
    assert table.total == 8.0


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
    table = contribution_table(block, source(), result, GWP)
    assert [column.key for column in table.columns] == ["score", "share", "level"]
    assert [(row.key, row.label, row.cells) for row in table.rows] == [
        ("n1", "battery [CH]", [4.0, 100.0, 0.0]),
        ("n2", "assembly", [3.0, 75.0, 1.0]),
        ("n3", "transport [RER]", [1.0, 25.0, 2.0]),
    ]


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
        contribution_table(block, source(), result, GWP)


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


def category(method: Method, median: float) -> MonteCarloCategory:
    return MonteCarloCategory(
        method_id=method.id,
        summary=MonteCarloSummary(
            n=6,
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
    table = sensitivity_table(block, source("mix", quantity=2.0), run)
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
    table = sensitivity_table(block, source(), run)
    assert [column.unit for column in table.columns] == [None, None, None, None]
    assert [row.label for row in table.rows] == [GWP_LABEL, WATER_LABEL]
    assert [column.label for column in table.columns] == [
        "median",
        "2.5th percentile",
        "97.5th percentile",
        "draws",
    ]


def test_a_sensitivity_table_refuses_a_run_answering_no_result() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([], [GWP])
    unanswered = run.model_copy(update={"result": None})
    with pytest.raises(Invalid, match="answers no result"):
        sensitivity_table(block, source(), unanswered)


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
    table = source_table(block, sources)
    assert [column.key for column in table.columns] == [
        "system",
        "content_hash",
        "current",
        "quantity",
        "unit",
        "role",
        "variant",
        "state",
        "capacity",
        "region",
        "tags",
    ]
    assert table.rows[0].cells == [
        "Alpha",
        HASH,
        "yes",
        1.0,
        "kg",
        "baseline",
        "lean",
        "ok",
        "3.5",
        "CL",
        '["x", "y"]',
    ]
    assert table.rows[1].cells == [
        str(sources[1].product_system_id),
        HASH,
        "no",
        1.0,
        "kg",
        None,
        None,
        "variant_stale",
        None,
        "AR",
        None,
    ]
    assert table.state == "partial" and table.reason == "b is variant_stale"


def test_a_source_table_of_sources_no_one_could_read_is_unavailable() -> None:
    block = SourceTableBlock(id="sources")
    table = source_table(block, [source("a", state="link_invalid")])
    assert (table.state, table.reason) == ("unavailable", "a is link_invalid")
    assert source_table(block, []).state == "ok"


def test_table_values_cite_each_score_a_comparison_states() -> None:
    block = ComparisonBlock(id="mix", aliases=["a"], method_ids=[GWP.id, WATER.id])
    sources = {"a": source("a", quantity=2.0)}
    scores = {"a": {GWP.id: score(1.5), WATER.id: score(2.0, WATER)}}
    values = table_values(comparison_table(block, sources, scores, {GWP.id: GWP, WATER.id: WATER}))
    assert set(values) == {f"score:a:{GWP.id}", f"score:a:{WATER.id}"}
    held = values[f"score:a:{GWP.id}"]
    assert (held.key, held.value, held.unit, held.method_id) == (
        f"score:a:{GWP.id}",
        3.0,
        "kg CO2-Eq",
        GWP.id,
    )


def test_table_values_cite_a_rollups_total_each_part_and_share() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="stage")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {
        "a": staged(3.0, [stage_part("use", 3.0, 3.0)]),
        "b": staged(1.0, [stage_part("use", 1.0, 1.0)]),
    }
    values = table_values(rollup_table(block, sources, decomposed, GWP))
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
    values = table_values(contribution_table(block, source(), result, GWP))
    assert set(values) == {"total:paths"}
    assert values["total:paths"].value == 4.0


def test_table_values_cite_nothing_in_a_study_or_a_source_table() -> None:
    for kind in ("sensitivity", "source_table"):
        table = HydratedTable(kind=kind, id=kind, title="Table", state="ok")
        assert table_values(table) == {}


def test_each_cell_names_the_term_it_is_cited_by() -> None:
    comparison = ComparisonBlock(id="mix", aliases=["a", "b"], method_ids=[GWP.id, WATER.id])
    methods = {GWP.id: GWP, WATER.id: WATER}
    sources = {"a": source("a"), "b": source("b", state="system_missing")}
    scores = {"a": {GWP.id: score(1.5), WATER.id: score(2.0, WATER)}}
    assert [row.terms for row in comparison_table(comparison, sources, scores, methods).rows] == [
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
    process_table = contribution_table(block, source("mix"), result, GWP)
    assert [row.terms for row in process_table.rows] == [
        ["part:parts:steel_low_alloy", "share:parts:steel_low_alloy"]
    ]
    assert set(table_values(process_table)) == {
        "total:parts",
        "part:parts:steel_low_alloy",
        "share:parts:steel_low_alloy",
    }

    rollup = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="source")
    decomposed = {"a": staged(3.0, [stage_part("use", 3.0, 3.0)])}
    rolled = rollup_table(rollup, {"a": source("a")}, decomposed, GWP)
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
    path_table = contribution_table(paths, source("mix"), tree, GWP)
    assert [row.terms for row in path_table.rows] == [[None, None, None]]
    assert set(table_values(path_table)) == {"total:tree"}

    spread = SensitivityBlock(
        id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11)
    )
    study = sensitivity_table(spread, source("mix"), run_of([category(GWP, 4.2)], [GWP]))
    assert [row.terms for row in study.rows] == [[None] * len(study.columns)]

    pinned = source_table(SourceTableBlock(id="sources"), [source("a")])
    assert [row.terms for row in pinned.rows] == [[None] * len(pinned.columns)]


def gate(*checks: str, **fields: object) -> GateBlock:
    return GateBlock(id="gate", title="Gate", checks=list(checks), **fields)


def narrative(
    block_id: str = "prose",
    *,
    staleness: str = "none",
    bare: tuple[tuple[str, int, float], ...] = (),
    missing: tuple[str, ...] = (),
    claims: tuple[str, ...] = (),
    moved: tuple[MovedFigure, ...] = (),
    rebased: tuple[MovedSource, ...] = (),
    open_points: tuple[str, ...] = (),
) -> HydratedNarrative:
    check = NarrativeCheck(
        rendered=None,
        terms={},
        missing=list(missing),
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
        check=check,
        parts=[],
        moved=moved_lines(check),
    )


def test_a_gate_checks_the_currency_of_every_source() -> None:
    block = gate("hash_currency")
    passing = evaluate_gate(block, [source("a")], [], [])
    assert passing.passed and passing.findings[0].outcome == "pass"
    stale = evaluate_gate(block, [source("a"), source("b", current=False)], [], [])
    assert not stale.passed
    assert (stale.findings[0].check, stale.findings[0].outcome) == ("hash_currency", "fail")
    assert stale.findings[0].detail == "b pins a hash the system has moved past"


def test_a_gate_checks_that_each_table_holds_the_scores_it_names() -> None:
    block = gate("method_consistency")
    held = HydratedTable(kind="portfolio_rollup", id="roll", title="Roll-up", state="ok")
    assert evaluate_gate(block, [], [held], []).findings[0].outcome == "pass"
    lacking = HydratedTable(
        kind="comparison_matrix",
        id="mix",
        title="Mix",
        state="partial",
        missing=[f"a:{GWP.id}", f"b:{WATER.id}"],
    )
    failed = evaluate_gate(block, [], [lacking], [])
    assert not failed.passed
    assert failed.findings[0].detail == f"no score for a:{GWP.id}, b:{WATER.id}"


def test_a_gate_checks_that_every_source_was_read_on_one_database_build() -> None:
    block = gate("database_consistency")
    builds = [
        source("a"),
        source("b", database=OTHER_DATABASE),
    ]
    failed = evaluate_gate(block, builds, [], [])
    assert not failed.passed
    assert "build abababababab" in failed.findings[0].detail
    assert FIXTURE_DATABASE.name in failed.findings[0].detail
    assert evaluate_gate(block, [source("a")], [], []).findings[0].outcome == "pass"
    unstated = evaluate_gate(block, [source("a", database=None)], [], [])
    assert unstated.findings[0].outcome == "pass"


def test_a_gate_checks_every_source_state() -> None:
    block = gate("source_states")
    assert evaluate_gate(block, [source("a")], [], []).findings[0].outcome == "pass"
    failed = evaluate_gate(block, [source("a"), source("b", state="other_build")], [], [])
    assert failed.findings[0].detail == "b is other_build"


def test_a_gate_checks_every_narrative_binds_its_figures_and_claims() -> None:
    block = gate("prose_bindings")
    assert evaluate_gate(block, [], [], [narrative()]).findings[0].outcome == "pass"
    typed = evaluate_gate(block, [], [], [narrative(bare=(("4.2", 7, 4.2),))])
    assert not typed.passed
    assert typed.findings[0].detail.startswith("prose: 4.2 at 7 is typed, not cited")
    unresolved = evaluate_gate(
        block, [], [], [narrative(missing=("total:roll: the report holds no value for it",))]
    )
    assert not unresolved.passed
    assert "prose: total:roll" in unresolved.findings[0].detail
    contradicted = evaluate_gate(block, [], [], [narrative(claims=("b is declared positive",))])
    assert contradicted.findings[0].outcome == "fail"


def test_a_gate_warns_for_a_review_and_fails_for_a_rewrite_or_a_broken_narrative() -> None:
    block = gate("narrative_staleness")
    assert evaluate_gate(block, [], [], [narrative()]).findings[0].outcome == "pass"
    reviewed = evaluate_gate(block, [], [], [narrative(staleness="review")])
    assert reviewed.passed and reviewed.findings[0].outcome == "warn"
    for grade in ("rewrite", "broken"):
        failed = evaluate_gate(block, [], [], [narrative(staleness=grade)])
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
    )
    assert rebased.passed and rebased.findings[0].outcome == "warn"
    assert rebased.findings[0].detail == (
        "prose is none: a 111111111111 → 222222222222; b 333333333333 → does not resolve"
    )


def test_a_check_that_moved_nothing_names_no_line() -> None:
    check = narrative().check
    assert moved_lines(check) == []


def test_a_gate_checks_the_metadata_each_role_requires() -> None:
    block = gate("required_metadata", required_metadata={"baseline": ["region", "year"]})
    held = source("a", role="baseline", metadata={"region": "CL", "year": 2024})
    assert evaluate_gate(block, [held], [], []).findings[0].outcome == "pass"
    failing = [
        source("a", role="baseline", metadata={"region": "CL"}),
        source("b", role="baseline", metadata={"region": "AR", "year": None}),
    ]
    failed = evaluate_gate(block, failing, [], [])
    assert not failed.passed
    assert failed.findings[0].detail == "missing a:year, b:year"
    other = evaluate_gate(block, [source("c", role="alternative")], [], [])
    assert other.findings[0].outcome == "pass"


def test_a_gate_finds_one_thing_per_check_it_names_in_order() -> None:
    block = gate("source_states", "hash_currency")
    evaluated = evaluate_gate(block, [source("a")], [], [])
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
    assert evaluate_gate(block, [source("a")], [], []).notices == [
        "Checked against the pinned hashes."
    ]
    assert evaluate_gate(block, [source("a", state="variant_stale")], [], []).notices == [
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


def hydrated_report(blocks: dict[str, object]) -> HydratedReport:
    held = document()
    sources = [source("a")]
    return HydratedReport(
        document=held,
        look=look_state(held.look, ["declaration", "plain", "technical"]),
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
        sections=sections_of(held, blocks, {"a": source("a")}, {GWP.id: GWP}),
        about=about_of(held, sources, {GWP.id: GWP}),
        check=report_check(held, 2, sources, blocks),
    )


def checked(blocks: dict[str, object]) -> ReportCheck:
    """What checking a report holding these blocks found."""
    held = hydrated_report(blocks)
    return report_check(held.document, held.seq, held.sources, held.blocks)


def test_report_check_states_the_sources_each_narrative_and_each_gate() -> None:
    written = narrative(
        staleness="review",
        moved=(MovedFigure(key="score:a:gwp", pinned=4.2, current=4.3, unit="kg", grade="review"),),
        rebased=(MovedSource(alias="a", pinned_hash="1" * 64, current_hash="2" * 64),),
        open_points=("the number 4.2 at 7 is typed, not cited",),
    )
    held = evaluate_gate(gate("source_states"), [source("a")], [], [written])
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
    failed = evaluate_gate(gate("source_states"), [source("a", state="system_missing")], [], [])
    assert not checked({"gate": failed}).passed
    assert checked({}).passed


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
    table = contribution_table(block, source("mix"), result, GWP)
    assert [row.key for row in table.rows] == [
        "d2f8a1c0_0000_4000_8000_000000000000",
        "00000000_0000_0000_0000_000000000007_part",
    ]
    transport, part = table.rows
    values = table_values(table)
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
    assert term_value(placed.term, values).value == pytest.approx(62.5)
    assert values[f"part:parts:{transport.key}"].value == pytest.approx(1.5)
    assert values[f"part:parts:{part.key}"].value == pytest.approx(1.0)
