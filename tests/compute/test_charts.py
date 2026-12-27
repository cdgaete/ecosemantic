from __future__ import annotations

import inspect
import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ecosemantic.compute.charts import (
    BarRow,
    BarsChart,
    Bins,
    DistributionChart,
    DrawnFigures,
    IntervalChart,
    PointsChart,
    Ring,
    StepsChart,
    WaterfallChart,
    _count_ticks,
    _figures_fit,
    bar_panel,
    bars_chart,
    bins_of,
    distribution_panel,
    interval_chart,
    ring_of,
    scale_of,
    steps_chart,
    waterfall_chart,
)
from ecosemantic.compute.presentation import charted, sections_of
from ecosemantic.compute.reports import (
    HydratedSource,
    HydratedTable,
    RunDraws,
    comparison_table,
    row_key,
    sensitivity_table,
    table_values,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stage_layout import DRAWING_WIDTH, LABEL_SIZE, text_width
from ecosemantic.compute.stages import StagePart, StageProcess, StageSplit
from ecosemantic.compute.words import printed_change, printed_number, printed_tick, said
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import ElementaryFlowRef, ForegroundRef
from ecosemantic.ports.reports import (
    CaseBand,
    ComparisonBlock,
    ContributionBlock,
    Language,
    NamedGroup,
    ReportDocument,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    StageOrder,
)
from ecosemantic.ports.types import (
    FlowHotspot,
    Hotspot,
    MonteCarloCategory,
    MonteCarloSummary,
)
from tests.compute.test_attribution import block_of as attribution_block_of
from tests.compute.test_attribution import copper_splits, sources_of, split
from tests.compute.test_reports import (
    FIXTURE_DATABASE,
    GWP,
    WATER,
    attribution_table,
    contribution_table,
    no_cut,
    rollup_table,
    run_of,
    score,
    separate_stages,
    source,
    stage_part,
    staged,
    titles_of,
)
from tests.compute.test_stage_graph import avoided_entry


def stage_result(parts: list[tuple[str, float]], total: float) -> ContributionResult:
    return ContributionResult(
        database=FIXTURE_DATABASE,
        by="stage",
        method=GWP,
        total=score(total),
        credit_loops=[],
        stages=[
            StagePart(
                stage=name,
                score=amount,
                fraction=amount / total,
                processes=[
                    StageProcess(
                        ref=ForegroundRef(code=f"{name}-process"),
                        name=f"{name} process",
                        location="GLO",
                        score=amount,
                        fraction=amount / total,
                        direct=amount,
                        inputs=[],
                    )
                ],
            )
            for name, amount in parts
        ],
    )


def test_a_credit_stands_left_of_zero_with_no_share_printed() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    held = source("mix")
    table = charted(
        block,
        contribution_table(
            block,
            held,
            stage_result([("mining", 3.0), ("use", 1.0), ("end", -2.0)], 2.0),
            GWP,
            "en",
        ),
        {"mix": held},
        "en",
    )
    assert table.state == "ok" and table.causes == []
    assert table.unprinted == ["share"]
    assert table.notes[:2] == [said("line_own", "en"), said("share_unprinted", "en")]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart) and chart.form == "bars"
    [panel] = chart.panels
    assert panel.scale.zero == pytest.approx(0.4)
    by_key = {bar.key: bar for bar in panel.bars}
    credit = by_key[row_key("end")]
    assert (credit.start, credit.end, credit.credit, credit.share) == (
        pytest.approx(0.4),
        pytest.approx(0.0),
        True,
        "",
    )
    assert all(bar.share == "" for bar in panel.bars)
    assert f"share:parts:{credit.key}" in table_values(block, table, {GWP.id: GWP}, {"mix": held})


def test_every_positive_bar_starts_at_zero_and_prints_its_share() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    table = charted(
        block,
        contribution_table(
            block, source("mix"), stage_result([("mining", 3.0), ("use", 1.0)], 4.0), GWP, "en"
        ),
        {"mix": source("mix")},
        "en",
    )
    assert table.unprinted == []
    [chart] = table.drawn
    [panel] = chart.panels
    assert panel.scale.zero == pytest.approx(0.0)
    assert all(bar.start == pytest.approx(0.0) for bar in panel.bars)
    assert all(bar.share != "" for bar in panel.bars)
    assert all(not bar.credit for bar in panel.bars)
    assert table.notes[0] == said("line_own", "en")


def test_a_stage_reported_separately_is_drawn_separate_on_the_scale_with_the_counted_bars() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    held = source("mix", apart=["D"])
    result = separate_stages(("A", 3.0), ("B", 1.0), ("D", -2.0))
    table = charted(
        block,
        contribution_table(block, held, result, GWP, "en"),
        {"mix": held},
        "en",
    )
    assert table.total == 4.0
    assert table.notes == [said("line_own_separate", "en")]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    assert panel.scale.low == pytest.approx(-2.0)
    assert panel.scale.high == pytest.approx(3.0)
    assert panel.scale.zero == pytest.approx(0.4)
    assert [bar.key for bar in panel.bars] == ["a", "b"]
    assert all(not bar.credit for bar in panel.bars)
    assert [bar.share for bar in panel.bars] == ["75.0\u202f%", "25.0\u202f%"]
    assert len(panel.separate) == 1
    [apart] = panel.separate
    assert apart.key == "d"
    assert apart.label == "D (reported separately)"
    assert apart.start == pytest.approx(panel.scale.zero)
    assert apart.end == pytest.approx(0.0)
    assert apart.credit is True
    assert apart.printed == "\u22122.00"
    assert apart.share == ""


def test_a_stage_reported_separately_larger_than_every_counted_bar_sets_the_scale() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage", digits=4)
    held = source("mix", apart=["D"])
    result = separate_stages(("A", 118.33), ("B", -20.0), ("D", -163.7), total=98.33)
    table = charted(
        block,
        contribution_table(block, held, result, GWP, "en"),
        {"mix": held},
        "en",
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    assert panel.scale.low == pytest.approx(-163.7)
    assert panel.scale.high == pytest.approx(118.33)
    span = panel.scale.high - panel.scale.low
    assert panel.scale.zero == pytest.approx((0.0 - panel.scale.low) / span)
    [apart] = panel.separate
    assert apart.key == "d"
    assert apart.start == pytest.approx(panel.scale.zero)
    assert apart.end == pytest.approx(0.0)
    assert apart.credit is True
    assert apart.printed == "\u2212163.7"
    assert apart.share == ""


def test_two_stages_reported_separately_draw_in_the_table_s_order() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    held = source("mix", apart=["E", "D"])
    result = separate_stages(("A", 3.0), ("B", 1.0), ("D", -2.0), ("E", 0.5))
    table = charted(
        block,
        contribution_table(block, held, result, GWP, "en"),
        {"mix": held},
        "en",
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    assert [bar.key for bar in panel.separate] == [row.key for row in table.rows if row.separate]
    assert [bar.key for bar in panel.separate] == ["e", "d"]
    assert [bar.printed for bar in panel.separate] == ["0.500", "\u22122.00"]
    assert all(bar.share == "" for bar in panel.separate)
    assert [bar.credit for bar in panel.separate] == [False, True]


def test_a_stage_reported_separately_above_zero_starts_at_zero_and_is_no_credit() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    held = source("mix", apart=["D"])
    result = separate_stages(("A", 3.0), ("B", 1.0), ("D", 2.0))
    table = charted(
        block,
        contribution_table(block, held, result, GWP, "en"),
        {"mix": held},
        "en",
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    assert panel.scale.low == pytest.approx(0.0)
    assert panel.scale.high == pytest.approx(3.0)
    assert panel.scale.zero == pytest.approx(0.0)
    [apart] = panel.separate
    assert apart.start == pytest.approx(panel.scale.zero)
    assert apart.end == pytest.approx(2.0 / 3.0)
    assert apart.credit is False


def test_a_panel_with_no_stage_reported_separately_holds_no_separate_bar_and_keeps_its_scale() -> (
    None
):
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    held = source("mix")
    result = separate_stages(("A", 3.0), ("B", 1.0))
    table = charted(
        block,
        contribution_table(block, held, result, GWP, "en"),
        {"mix": held},
        "en",
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    assert panel.separate == []
    assert panel.scale.low == pytest.approx(0.0)
    assert panel.scale.high == pytest.approx(3.0)
    assert [bar.key for bar in panel.bars] == ["a", "b"]


def test_bar_panel_draws_a_burden_and_a_credit_on_one_scale_from_zero() -> None:
    panel = bar_panel(
        heading="Mining and end",
        rows=[
            BarRow(key="mining", label="Mining", value=3.0, printed="3.00", share="75.0\u202f%"),
            BarRow(key="end", label="End", value=-1.0, printed="\u22121.00", share=""),
        ],
        separate=[],
        language="en",
    )
    assert panel.heading == "Mining and end"
    assert panel.scale.low == pytest.approx(-1.0)
    assert panel.scale.high == pytest.approx(3.0)
    assert panel.scale.zero == pytest.approx(0.25)
    assert [tick.printed for tick in panel.scale.ticks] == ["\u22121", "0", "1", "2", "3"]
    burden, credit = panel.bars
    assert (
        burden.key,
        burden.label,
        burden.start,
        burden.end,
        burden.credit,
        burden.printed,
        burden.share,
    ) == (
        "mining",
        "Mining",
        pytest.approx(0.25),
        pytest.approx(1.0),
        False,
        "3.00",
        "75.0\u202f%",
    )
    assert (
        credit.key,
        credit.label,
        credit.start,
        credit.end,
        credit.credit,
        credit.printed,
        credit.share,
    ) == (
        "end",
        "End",
        pytest.approx(0.25),
        pytest.approx(0.0),
        True,
        "\u22121.00",
        "",
    )
    assert panel.separate == []


def test_bar_panel_of_rows_all_below_zero_stands_zero_at_the_right_end() -> None:
    panel = bar_panel(
        heading="",
        rows=[
            BarRow(key="a", label="A", value=-2.0, printed="\u22122.00", share=""),
            BarRow(key="b", label="B", value=-5.0, printed="\u22125.00", share=""),
        ],
        separate=[],
        language="en",
    )
    assert panel.scale.low == pytest.approx(-5.0)
    assert panel.scale.high == pytest.approx(0.0)
    assert panel.scale.zero == pytest.approx(1.0)
    assert [tick.printed for tick in panel.scale.ticks] == [
        "\u22125",
        "\u22124",
        "\u22123",
        "\u22122",
        "\u22121",
        "0",
    ]
    assert all(bar.start == pytest.approx(1.0) for bar in panel.bars)
    assert all(bar.end < panel.scale.zero for bar in panel.bars)
    assert all(bar.credit for bar in panel.bars)


def test_bar_panel_of_a_zero_value_draws_a_bar_of_no_length_at_zero() -> None:
    panel = bar_panel(
        heading="",
        rows=[BarRow(key="a", label="A", value=0.0, printed="0", share="")],
        separate=[],
        language="en",
    )
    assert panel.scale.low == pytest.approx(0.0)
    assert panel.scale.high == pytest.approx(1.0)
    assert panel.scale.zero == pytest.approx(0.0)
    [bar] = panel.bars
    assert (bar.start, bar.end, bar.credit, bar.printed, bar.share) == (
        pytest.approx(0.0),
        pytest.approx(0.0),
        False,
        "0",
        "",
    )


def test_bar_panel_lets_a_separate_row_widen_the_one_scale_and_prints_no_share() -> None:
    panel = bar_panel(
        heading="",
        rows=[BarRow(key="a", label="A", value=2.0, printed="2.00", share="20.0\u202f%")],
        separate=[
            BarRow(
                key="d",
                label="D (reported separately)",
                value=-8.0,
                printed="\u22128.00",
                share="80.0\u202f%",
            )
        ],
        language="en",
    )
    assert panel.scale.low == pytest.approx(-8.0)
    assert panel.scale.high == pytest.approx(2.0)
    assert panel.scale.zero == pytest.approx(0.8)
    [counted] = panel.bars
    assert (counted.start, counted.end, counted.credit, counted.printed, counted.share) == (
        pytest.approx(0.8),
        pytest.approx(1.0),
        False,
        "2.00",
        "20.0\u202f%",
    )
    [apart] = panel.separate
    assert (
        apart.key,
        apart.label,
        apart.start,
        apart.end,
        apart.credit,
        apart.printed,
        apart.share,
    ) == (
        "d",
        "D (reported separately)",
        pytest.approx(0.8),
        pytest.approx(0.0),
        True,
        "\u22128.00",
        "",
    )


def test_bar_panel_of_no_row_raises_invalid() -> None:
    with pytest.raises(Invalid, match="bar panel"):
        bar_panel(heading="", rows=[], separate=[], language="en")


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_chart_draws_the_avoided_products_reported_separately_after_the_total(
    language: Language,
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    label = said("avoided_products", language)
    held = source("mix", avoided_label=label, separates_avoided=True)
    split = StageSplit(
        counted=[stage_part("A", 3.0, 4.0), stage_part("B", 1.0, 4.0)],
        separate=[StagePart(stage=label, score=-2.0, fraction=None, processes=[])],
        total=4.0,
        avoided=[avoided_entry("a", label, -2.0)],
        counted_avoided=[],
    )
    table = charted(
        block, contribution_table(block, held, split, GWP, language), {"mix": held}, language
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    assert [bar.key for bar in panel.bars] == ["a", "b"]
    [apart] = panel.separate
    assert apart.key == "avoided_products"
    assert apart.label == said("separate_row", language, stage=label)
    assert apart.share == ""
    assert apart.credit is True
    assert chart.total == printed_number(4.0, 3, language)


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_turned_avoided_product_above_zero_sits_on_the_positive_side_with_no_share(
    language: Language,
) -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    label = said("avoided_products", language)
    held = source("mix", avoided_label=label, separates_avoided=True)
    split = StageSplit(
        counted=[stage_part("A", 3.0, 4.0), stage_part("B", 1.0, 4.0)],
        separate=[StagePart(stage=label, score=2.0, fraction=None, processes=[])],
        total=4.0,
        avoided=[avoided_entry("a", label, 2.0)],
        counted_avoided=[],
    )
    table = charted(
        block, contribution_table(block, held, split, GWP, language), {"mix": held}, language
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    [apart] = panel.separate
    assert apart.start == pytest.approx(panel.scale.zero)
    assert apart.end > apart.start
    assert apart.credit is False
    assert apart.share == ""
    assert panel.scale.high >= 2.0
    assert apart.end == pytest.approx(2.0 / panel.scale.high)
    assert "credit" not in apart.label.lower() and "crédito" not in apart.label.lower()


def test_a_total_of_zero_is_ok_with_no_share_printed() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(0.0),
        credit_loops=[],
        processes=[
            Hotspot(
                rank=1,
                ref=ForegroundRef(code="a"),
                name="a",
                location=None,
                reference_product="widget",
                score=2.0,
                fraction=None,
            ),
            Hotspot(
                rank=2,
                ref=ForegroundRef(code="b"),
                name="b",
                location=None,
                reference_product="widget",
                score=-2.0,
                fraction=None,
            ),
        ],
        cut=no_cut(),
    )
    table = contribution_table(block, source("mix"), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], ["share"])
    assert table.notes[:2] == [said("line_direct", "en"), said("share_zero", "en")]
    assert [row.cells for row in table.rows] == [[2.0, None], [-2.0, None]]
    chart = charted(block, table, {"mix": source("mix")}, "en").drawn[0]
    assert isinstance(chart, BarsChart)
    assert chart.total == "0"


def test_ticks_of_zero_to_five_point_seven_run_from_zero_to_five_by_one() -> None:
    scale = scale_of([0.0, 5.7], True, "en")
    assert [tick.printed for tick in scale.ticks] == ["0", "1", "2", "3", "4", "5"]
    assert scale.ticks[0].at == pytest.approx(0.0)
    assert scale.ticks[-1].at == pytest.approx(5.0 / 5.7)


def test_ticks_of_zero_to_zero_point_five_seven_print_with_a_comma_in_spanish() -> None:
    scale = scale_of([0.0, 0.57], True, "es")
    assert "0,1" in [tick.printed for tick in scale.ticks]
    assert all("," in tick.printed for tick in scale.ticks[1:])


@pytest.mark.parametrize(
    ("value", "step", "largest", "printed"),
    [
        (0.0, 0.2, 1.2, "0"),
        (1.0, 0.2, 1.2, "1.0"),
        (1.2, 0.2, 1.2, "1.2"),
        (1232.0, 2.0, 1238.0, "1232"),
        (1238.0, 2.0, 1238.0, "1238"),
        (4.4, 0.05, 4.55, "4.40"),
        (4.55, 0.05, 4.55, "4.55"),
    ],
)
def test_a_tick_prints_the_figures_its_step_needs(
    value: float, step: float, largest: float, printed: str
) -> None:
    assert printed_tick(value, step, largest, "en") == printed


@pytest.mark.parametrize(
    ("language", "printed"),
    [
        ("en", ["0", "0.0005", "0.0010", "0.0015"]),
        ("es", ["0", "0,0005", "0,0010", "0,0015"]),
    ],
)
def test_ticks_from_zero_to_zero_point_zero_zero_one_five_print_plain(
    language: str, printed: list[str]
) -> None:
    scale = scale_of([0.0, 0.0015], True, language)
    assert [tick.printed for tick in scale.ticks] == printed


@pytest.mark.parametrize(
    ("value", "step", "largest", "language", "printed"),
    [
        (1e-8, 1e-8, 4e-8, "en", "1\u202f×\u202f10⁻⁸"),
        (1.5e-8, 5e-9, 4e-8, "en", "1.5\u202f×\u202f10⁻⁸"),
        (1.5e-8, 5e-9, 4e-8, "es", "1,5\u202f×\u202f10⁻⁸"),
        (2e6, 1e6, 2e6, "en", "2\u202f×\u202f10⁶"),
        (2e6, 1e6, 2e6, "es", "2\u202f×\u202f10⁶"),
    ],
)
def test_a_scientific_tick_uses_scientific_notation(
    value: float, step: float, largest: float, language: str, printed: str
) -> None:
    assert printed_tick(value, step, largest, language) == printed


def test_a_scale_of_narrow_values_prints_in_one_scientific_notation() -> None:
    scale = scale_of([1e-8, 4e-8], False, "en")
    assert [tick.printed for tick in scale.ticks] == [
        "1\u202f×\u202f10⁻⁸",
        "2\u202f×\u202f10⁻⁸",
        "3\u202f×\u202f10⁻⁸",
        "4\u202f×\u202f10⁻⁸",
    ]


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("exponent", list(range(-9, 9)))
def test_no_two_ticks_of_one_scale_print_alike(exponent: int, language: str) -> None:
    high = 10.0**exponent
    for values, from_zero in (([0.0, high], True), ([high, high * 1.7], False)):
        scale = scale_of(values, from_zero, language)
        printed = [tick.printed for tick in scale.ticks]
        assert len(printed) <= 6
        assert len(set(printed)) == len(printed)


def category_between(method: Method, low: float, mid: float, high: float) -> MonteCarloCategory:
    return MonteCarloCategory(
        method_id=method.id,
        summary=MonteCarloSummary(
            n=6,
            mean=mid,
            median=mid,
            median_ci95=(low, high),
            percentiles=(low, high),
            rel_se=0.01,
        ),
    )


def test_two_categories_of_intervals_stand_at_their_places_on_one_scale() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    other = WATER.model_copy(update={"unit": GWP.unit})
    run = run_of(
        [category_between(GWP, 1.0, 1.5, 2.0), category_between(other, 3.0, 4.0, 5.0)],
        [GWP, other],
    )
    table = sensitivity_table(block, source("mix"), run, "en")
    chart = interval_chart(table, "en")
    assert isinstance(chart, IntervalChart)
    assert len(chart.rows) == 2
    span = chart.scale.high - chart.scale.low
    first, second = chart.rows
    assert first.low == pytest.approx((1.0 - chart.scale.low) / span)
    assert first.high == pytest.approx((2.0 - chart.scale.low) / span)
    assert second.low == pytest.approx((3.0 - chart.scale.low) / span)
    assert second.high == pytest.approx((5.0 - chart.scale.low) / span)
    assert chart.heads == ["median", "2.5th percentile", "97.5th percentile", "draws"]
    assert chart.unit == "kg CO2-Eq"


def test_narrow_intervals_stand_apart_on_one_scale() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    other = WATER.model_copy(update={"unit": GWP.unit})
    run = run_of(
        [
            category_between(GWP, 4.4668, 4.46685, 4.4669),
            category_between(other, 4.4670, 4.46705, 4.4671),
        ],
        [GWP, other],
    )
    chart = interval_chart(sensitivity_table(block, source("mix"), run, "en"), "en")
    assert all(row.high - row.low > 0.2 for row in chart.rows)


def test_an_interval_of_minus_three_to_minus_one_beside_a_positive_one_lies_left_of_zero() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    other = WATER.model_copy(update={"unit": GWP.unit})
    run = run_of(
        [category_between(GWP, -3.0, -2.0, -1.0), category_between(other, 0.5, 0.85, 1.2)],
        [GWP, other],
    )
    chart = interval_chart(sensitivity_table(block, source("mix"), run, "en"), "en")
    assert chart.scale.zero is not None
    negative, _ = chart.rows
    assert negative.high < chart.scale.zero


def test_an_interval_of_minus_three_to_minus_one_alone_has_no_zero_and_ticks_below_it() -> None:
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    run = run_of([category_between(GWP, -3.0, -2.0, -1.0)], [GWP])
    table = sensitivity_table(block, source("mix"), run, "en")
    chart = interval_chart(table, "en")
    assert chart.scale.zero is None
    assert all(tick.printed.startswith("\u2212") for tick in chart.scale.ticks)


def test_a_rollup_with_a_credit_draws_its_bars_left_of_zero_and_keeps_its_shares() -> None:
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = {"a": source("a"), "b": source("b")}
    decomposed = {
        "a": staged(4.0, [stage_part("use", 4.0, 4.0)]),
        "b": staged(-1.0, [stage_part("use", -1.0, -1.0)]),
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert table.unprinted == []
    [chart] = charted(block, table, {"a": source("a"), "b": source("b")}, "en").drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    assert panel.scale.zero == pytest.approx(0.2)
    credit = next(bar for bar in panel.bars if bar.key == "b")
    assert credit.credit and credit.end < panel.scale.zero and credit.start == panel.scale.zero
    assert all(bar.share != "" for bar in panel.bars)


COPPER_BASE = 4.466684873780768
COPPER_CASES = [
    ("low_grade", "Low grade", 5.691),
    ("case_a", "Case A", 4.834),
    ("case_b", "Case B", 4.7682),
    ("case_c", "Case C", 4.755),
    ("case_d", "Case D", 4.692),
    ("oxygen", "Oxygen", 4.635),
    ("base", "Base", COPPER_BASE),
    ("case_e", "Case E", 4.467),
    ("tailings", "Tailings", 4.177),
]
COPPER_CONTRACTS = [
    ("contract_a", "Contract A", 3.603),
    ("contract_b", "Contract B", 3.344),
    ("contract_c", "Contract C", 3.027),
]


def comparison_charted(
    block: ComparisonBlock,
    sources: dict[str, HydratedSource],
    amounts: dict[str, float | None],
    language: Language = "en",
    methods: dict[str, Method] | None = None,
) -> HydratedTable:
    held_methods = {GWP.id: GWP} if methods is None else methods
    method_id = block.method_ids[0]
    scores = {
        alias: {method_id: score(value, held_methods[method_id])}
        for alias, value in amounts.items()
        if value is not None and sources[alias].state == "ok"
    }
    table = comparison_table(block, sources, scores, held_methods, language)
    return charted(block, table, sources, language)


def copper_chart(**fields: object) -> tuple[HydratedTable, PointsChart]:
    pairs = [*COPPER_CASES, *COPPER_CONTRACTS]
    block_fields: dict[str, object] = {
        "id": "cases",
        "show_as": "chart",
        "digits": 4,
        "aliases": [alias for alias, _label, _value in pairs],
        "method_ids": [GWP.id],
        "base": "base",
        "bands": [
            CaseBand(
                title="Contratos eléctricos",
                note="Cambian la atribución contable, no la operación física",
                aliases=[alias for alias, _label, _value in COPPER_CONTRACTS],
            )
        ],
    }
    block = ComparisonBlock(**(block_fields | fields))
    sources = {alias: source(alias, label=label) for alias, label, _value in pairs}
    amounts = {alias: value for alias, _label, value in pairs}
    table = comparison_charted(block, sources, amounts, "es")
    [chart] = table.drawn
    assert isinstance(chart, PointsChart)
    return table, chart


def test_the_copper_cases_stand_against_the_base_with_their_changes() -> None:
    table, chart = copper_chart()
    assert table.state == "ok" and chart.form == "points"
    [panel] = chart.panels
    assert panel.heading == ""
    untitled, contracts = panel.bands
    assert (untitled.title, untitled.note, untitled.mark) == ("", "", "dot")
    assert contracts.title == "Contratos eléctricos"
    assert contracts.note == "Cambian la atribución contable, no la operación física"
    assert contracts.mark == "diamond"
    assert [point.change for point in untitled.points] == [
        "+27,4\u202f%",
        "+8,2\u202f%",
        "+6,8\u202f%",
        "+6,5\u202f%",
        "+5,0\u202f%",
        "+3,8\u202f%",
        "",
        "0,0\u202f%",
        "\u22126,5\u202f%",
    ]
    assert [point.change for point in contracts.points] == [
        "\u221219,3\u202f%",
        "\u221225,1\u202f%",
        "\u221232,2\u202f%",
    ]
    base_point = next(point for point in untitled.points if point.base)
    assert base_point.key == "base" and base_point.change == ""
    assert base_point.at == pytest.approx(panel.base_at)
    span = panel.scale.high - panel.scale.low
    assert panel.base_at == pytest.approx((COPPER_BASE - panel.scale.low) / span)
    assert panel.scale.low == pytest.approx(3.027 - 0.05 * (5.691 - 3.027))
    assert panel.scale.high == pytest.approx(5.691 + 0.05 * (5.691 - 3.027))
    assert panel.scale.zero is None


def test_ranked_orders_each_band_largest_first_with_the_base_between_oxygen_and_tailings() -> None:
    table, chart = copper_chart(order="ranked")
    untitled, contracts = chart.panels[0].bands
    keys = [point.key for point in untitled.points]
    assert keys == [
        "low_grade",
        "case_a",
        "case_b",
        "case_c",
        "case_d",
        "oxygen",
        "case_e",
        "base",
        "tailings",
    ]
    assert keys.index("oxygen") < keys.index("base") < keys.index("tailings")
    assert [point.key for point in contracts.points] == [
        "contract_a",
        "contract_b",
        "contract_c",
    ]
    assert [row.key for row in table.rows] == keys + [point.key for point in contracts.points]


def test_a_comparison_withholds_change_for_a_source_counting_or_stated_otherwise() -> None:
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=["base", "same", "fewer", "per_other"],
        method_ids=[GWP.id],
        base="base",
    )
    sources = {
        "base": source("base", label="Base", unit="kg", counted=["A1-A3", "D"], apart=[]),
        "same": source("same", label="Same", unit="kg", counted=["A1-A3", "D"], apart=[]),
        "fewer": source("fewer", label="Fewer", unit="kg", counted=["A1-A3"], apart=["D"]),
        "per_other": source(
            "per_other", label="Per other", unit="m3", counted=["A1-A3", "D"], apart=[]
        ),
    }
    amounts = {"base": 2.0, "same": 3.0, "fewer": 4.0, "per_other": 5.0}
    table = comparison_charted(block, sources, amounts)
    [chart] = table.drawn
    assert isinstance(chart, PointsChart)
    [band] = chart.panels[0].bands
    points = {point.key: point for point in band.points}
    assert points["same"].change == printed_change(3.0, 2.0, GWP.unit, 3, "en")
    assert points["same"].printed == "3.00"
    assert points["fewer"].change == "" and points["fewer"].printed == "4.00"
    assert points["per_other"].change == "" and points["per_other"].printed == "5.00"
    assert points["fewer"].at is not None and points["per_other"].at is not None
    assert table.notes[-1] == (
        said(
            "comparison_no_change",
            "en",
            base="Base",
            sources="Fewer, Per other",
        )
    )
    spanish = comparison_charted(block, sources, amounts, "es")
    assert spanish.notes[-1] == (
        said(
            "comparison_no_change",
            "es",
            base="Base",
            sources="Fewer, Per other",
        )
    )


def test_a_comparison_drawn_as_a_table_alone_notes_no_withheld_change() -> None:
    sources = {
        "base": source("base", label="Base", unit="kg", counted=["A1-A3", "D"], apart=[]),
        "fewer": source("fewer", label="Fewer", unit="kg", counted=["A1-A3"], apart=["D"]),
    }
    amounts = {"base": 2.0, "fewer": 4.0}
    block = ComparisonBlock(
        id="cases",
        show_as="table",
        aliases=["base", "fewer"],
        method_ids=[GWP.id],
        base="base",
    )
    table = comparison_charted(block, sources, amounts)
    assert table.drawn == []
    assert all(
        said("comparison_no_change", "en", base="Base", sources="Fewer") != note
        for note in table.notes
    )
    charted_block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=["base", "fewer"],
        method_ids=[GWP.id],
        base="base",
    )
    drawn = comparison_charted(charted_block, sources, amounts)
    assert drawn.notes[-1] == said("comparison_no_change", "en", base="Base", sources="Fewer")


def test_ranked_keeps_ties_in_the_given_order_and_puts_an_unread_source_last() -> None:
    aliases = ["a", "b", "c", "gone", "d"]
    sources = {alias: source(alias, label=alias) for alias in aliases}
    sources["gone"] = source(
        "gone", label="Gone", state="system_missing", reason="the system is missing"
    )
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=aliases,
        method_ids=[GWP.id],
        base="a",
        order="ranked",
    )
    amounts = {"a": 2.0, "b": 2.0, "c": 3.0, "gone": None, "d": 1.0}
    table = comparison_charted(block, sources, amounts)
    assert table.state == "partial"
    [chart] = table.drawn
    assert isinstance(chart, PointsChart)
    [band] = chart.panels[0].bands
    assert band.title == ""
    assert [point.key for point in band.points] == ["c", "a", "b", "d", "gone"]
    assert [row.key for row in table.rows] == ["c", "a", "b", "d", "gone"]
    gone = band.points[-1]
    assert gone.at is None and gone.change == ""
    assert gone.label == "Gone"
    assert gone.printed == said("case_unread", "en")
    assert said("case_unread", "es") == "sin calcular"


def test_printed_change_prints_a_signed_percentage_above_a_positive_base() -> None:
    assert printed_change(5.691, COPPER_BASE, "kg CO2 eq", 4, "es") == "+27,4\u202f%"
    assert printed_change(3.027, COPPER_BASE, "kg CO2 eq", 4, "es") == "\u221232,2\u202f%"
    assert printed_change(COPPER_BASE, COPPER_BASE, "kg CO2 eq", 4, "en") == "0.0\u202f%"
    assert printed_change(4.4667, COPPER_BASE, "kg CO2 eq", 4, "en") == "0.0\u202f%"


def test_a_percentage_of_five_digits_prints_with_its_groups() -> None:
    assert printed_change(1235.5, 1.0, "kg CO2 eq", 4, "en") == "+123\u202f450.0\u202f%"


def test_printed_change_prints_the_signed_difference_in_the_unit_at_or_below_zero() -> None:
    assert printed_change(0.424, -0.836, "kg CO2 eq", 4, "es") == "+1,260 kg CO2 eq"
    assert printed_change(1.26, 0.0, "kg CO2 eq", 4, "es") == "+1,260 kg CO2 eq"
    assert printed_change(-1.0, -0.836, "kg CO2 eq", 4, "en") == "\u22120.1640 kg CO2 eq"


def test_printed_change_prints_no_change_for_a_value_a_rounding_from_its_base() -> None:
    assert printed_change(2.0 + 1e-12, 2.0, "kg CO2 eq", 4, "en") == "0.0\u202f%"
    assert printed_change(-0.8359999999999999, -0.836, "m3", 3, "es") == "0 m3"


def test_a_base_below_zero_prints_its_change_as_an_amount_in_the_unit() -> None:
    method = GWP.model_copy(update={"unit": "kg CO2 eq"})
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        digits=4,
        aliases=["base", "other"],
        method_ids=[method.id],
        base="base",
    )
    sources = {"base": source("base", label="Base"), "other": source("other", label="Other")}
    table = comparison_charted(
        block, sources, {"base": -0.836, "other": 0.424}, "es", {method.id: method}
    )
    [chart] = table.drawn
    assert isinstance(chart, PointsChart)
    [band] = chart.panels[0].bands
    base, other = band.points
    assert base.base is True and base.change == "" and base.printed == "\u22120,8360"
    assert other.at is not None
    assert other.change == "+1,260 kg CO2 eq"
    assert other.printed == "0,4240"


def test_a_base_of_zero_draws_points_and_prints_the_difference_with_the_unit() -> None:
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        digits=4,
        aliases=["base", "other"],
        method_ids=[GWP.id],
        base="base",
    )
    sources = {"base": source("base", label="Base"), "other": source("other", label="Other")}
    table = comparison_charted(block, sources, {"base": 0.0, "other": 1.26})
    [chart] = table.drawn
    assert isinstance(chart, PointsChart)
    [band] = chart.panels[0].bands
    other = band.points[1]
    assert other.change == f"+1.260 {GWP.unit}"


def test_band_marks_follow_the_band_s_place_and_repeat() -> None:
    aliases = ["base", "a", "b", "c", "d"]
    bands = [
        CaseBand(title=f"Band {index}", aliases=[alias])
        for index, alias in enumerate(["a", "b", "c", "d"])
    ]
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=aliases,
        method_ids=[GWP.id],
        base="base",
        bands=bands,
    )
    sources = {alias: source(alias, label=alias) for alias in aliases}
    amounts = {"base": 2.0, "a": 1.0, "b": 3.0, "c": 4.0, "d": 5.0}
    [chart] = comparison_charted(block, sources, amounts).drawn
    assert isinstance(chart, PointsChart)
    assert [band.title for band in chart.panels[0].bands] == [
        "",
        "Band 0",
        "Band 1",
        "Band 2",
        "Band 3",
    ]
    assert [band.mark for band in chart.panels[0].bands] == [
        "dot",
        "diamond",
        "triangle",
        "dot",
        "diamond",
    ]


def test_a_comparison_with_every_source_in_a_band_holds_no_untitled_part() -> None:
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=["base", "other"],
        method_ids=[GWP.id],
        base="base",
        bands=[CaseBand(title="Pair", aliases=["base", "other"])],
    )
    sources = {"base": source("base", label="Base"), "other": source("other", label="Other")}
    [chart] = comparison_charted(block, sources, {"base": 2.0, "other": 3.0}).drawn
    assert isinstance(chart, PointsChart)
    [band] = chart.panels[0].bands
    assert band.title == "Pair" and band.mark == "dot"
    assert [point.base for point in band.points] == [True, False]


def test_equal_values_and_long_labels_draw_points_without_raising() -> None:
    label = "a" * 400
    word = "b" * 200
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=["base", "long", "word"],
        method_ids=[GWP.id],
        base="base",
    )
    sources = {
        "base": source("base", label="Base"),
        "long": source("long", label=label),
        "word": source("word", label=word),
    }
    table = comparison_charted(block, sources, {"base": 2.0, "long": 2.0, "word": 2.0})
    [chart] = table.drawn
    assert isinstance(chart, PointsChart)
    panel = chart.panels[0]
    [band] = panel.bands
    assert [point.label for point in band.points] == ["Base", label, word]
    assert all(point.at == pytest.approx(panel.base_at) for point in band.points)
    assert all(point.change == "0.0\u202f%" for point in band.points if not point.base)
    assert panel.scale.low < 2.0 < panel.scale.high and panel.scale.zero is None


def test_thirty_sources_give_thirty_points() -> None:
    aliases = [f"case_{index:02d}" for index in range(30)]
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=aliases,
        method_ids=[GWP.id],
        base="case_00",
    )
    sources = {alias: source(alias, label=alias) for alias in aliases}
    amounts = {alias: float(index + 1) for index, alias in enumerate(aliases)}
    table = comparison_charted(block, sources, amounts)
    [chart] = table.drawn
    assert isinstance(chart, PointsChart)
    points = [point for band in chart.panels[0].bands for point in band.points]
    assert len(points) == 30
    assert {point.key for point in points} == set(aliases)


def test_a_base_missing_a_method_draws_no_points_and_the_table_stands() -> None:
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=["base", "other"],
        method_ids=[GWP.id, WATER.id],
        base="base",
    )
    sources = {"base": source("base", label="Base"), "other": source("other", label="Other")}
    scores = {
        "base": {GWP.id: score(2.0)},
        "other": {GWP.id: score(3.0), WATER.id: score(4.0, WATER)},
    }
    methods = {GWP.id: GWP, WATER.id: WATER}
    table = comparison_table(block, sources, scores, methods, "en")
    assert table.state == "partial"
    held = charted(block, table, sources, "en")
    assert held.drawn == []
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Study",
        sources=[
            SourceRef(
                alias=alias,
                product_system_id=uuid.uuid4(),
                content_hash="a" * 64,
            )
            for alias in ("base", "other")
        ],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[block])],
    )
    [section] = sections_of(document, {block.id: held}, sources, methods, "en", titles_of(document))
    [item] = section.items
    assert (item.chart, item.table) == (None, True)
    assert [row.cells for row in held.rows] == [[2.0, None], [3.0, 4.0]]


COPPER_SAMPLES = (
    [3.6113458932210882]
    + [3.8454313569160647] * 337
    + [5.723760868997532] * 661
    + [6.5515930272075265]
)
COPPER_MEDIAN = 4.657708322549261
COPPER_LOW = 3.8454313569160647
COPPER_HIGH = 5.723760868997532
COPPER_METHOD = GWP.model_copy(update={"unit": "kg CO2 eq"})
COPPER_SUMMARY = MonteCarloSummary(
    n=1000,
    mean=4.7,
    median=COPPER_MEDIAN,
    median_ci95=(COPPER_LOW, COPPER_HIGH),
    percentiles=(COPPER_LOW, COPPER_HIGH),
    rel_se=0.01,
)


def summary_of(median: float, low: float, high: float, n: int) -> MonteCarloSummary:
    return MonteCarloSummary(
        n=n,
        mean=median,
        median=median,
        median_ci95=(low, high),
        percentiles=(low, high),
        rel_se=0.01,
    )


def distribution_of(
    samples: list[float],
    *,
    summary: MonteCarloSummary | None = None,
    reported: float | None = 4.2,
    quantity: float = 1.0,
    language: Language = "en",
    method: Method = GWP,
    digits: int = 3,
) -> HydratedTable:
    block = SensitivityBlock(
        id="spread",
        alias="mix",
        mode="monte_carlo",
        run_id=uuid.UUID(int=11),
        draw="distribution",
        digits=digits,
    )
    if summary is None:
        ordered = sorted(samples)
        summary = summary_of(ordered[len(ordered) // 2], ordered[0], ordered[-1], len(ordered))
    category = MonteCarloCategory(method_id=method.id, summary=summary, samples=samples)
    run = run_of([category], [method])
    held = source("mix", quantity=quantity)
    table = sensitivity_table(block, held, run, language)
    draws = RunDraws(
        categories=(category,),
        reported={} if reported is None else {method.id: reported},
        units={method.id: method.unit},
    )
    return charted(block, table, {"mix": held}, language, draws)


def test_samples_from_3_611_to_6_552_give_thirty_bins_of_a_tenth_from_3_6() -> None:
    bins = bins_of(COPPER_SAMPLES)
    assert bins.width == pytest.approx(0.1)
    assert bins.start == pytest.approx(3.6)
    assert len(bins.counts) == 30
    assert sum(bins.counts) == len(COPPER_SAMPLES)
    assert bins.counts[0] == 1 and bins.counts[29] == 1


@pytest.mark.parametrize("span", [0.001, 0.003, 0.01, 0.05, 0.1, 0.3, 1.0, 2.0, 3.0, 5.0, 9.0])
def test_ranges_from_a_thousandth_to_nine_need_thirteen_to_thirty_bins(span: float) -> None:
    bins = bins_of([0.0, span])
    assert 13 <= len(bins.counts) <= 30
    assert sum(bins.counts) == 2


def test_bins_of_seeded_ranges_from_1e_9_to_1e8_hold_every_draw_within_thirty_bins() -> None:
    for exponent in range(-9, 9):
        magnitude = 10.0**exponent
        for low, high in (
            (0.0, magnitude),
            (magnitude, magnitude * 4.3),
            (-magnitude, magnitude * 2.1),
            (-magnitude * 5.0, -magnitude),
        ):
            samples = [
                low + (((position * 2654435761 + exponent * 97) % 1000) / 1000) * (high - low)
                for position in range(257)
            ]
            samples[0] = low
            samples[-1] = high
            bins = bins_of(samples)
            assert 1 <= len(bins.counts) <= 30
            assert sum(bins.counts) == len(samples)
            step = Decimal(repr(bins.width))
            start = Decimal(repr(bins.start))
            assert start == (start / step).to_integral_value() * step
            end = start + step * len(bins.counts)
            for sample in samples:
                draw = Decimal(repr(sample))
                assert start <= draw < end or draw == end


def test_equal_draws_make_one_bin_whose_width_tells_the_third_figure() -> None:
    bins = bins_of([4.47] * 7)
    assert bins.width == pytest.approx(0.01)
    assert bins.start == pytest.approx(4.47)
    assert bins.counts == [7]


def test_a_draw_on_a_bin_edge_starts_its_bin_and_the_last_bin_holds_the_largest() -> None:
    bins = bins_of([0.0, 0.3, 1.6])
    assert bins.width == pytest.approx(0.1)
    assert bins.start == pytest.approx(0.0)
    assert len(bins.counts) == 16
    assert bins.counts[0] == 1
    assert bins.counts[2] == 0
    assert bins.counts[3] == 1
    assert bins.counts[-1] == 1
    assert sum(bins.counts) == 3


def test_the_copper_distribution_draws_thirty_bins_and_prints_its_share() -> None:
    table = distribution_of(
        COPPER_SAMPLES,
        summary=COPPER_SUMMARY,
        reported=COPPER_BASE,
        language="es",
        method=COPPER_METHOD,
        digits=4,
    )
    assert table.state == "ok" and table.causes == []
    [chart] = table.drawn
    assert isinstance(chart, DistributionChart) and chart.form == "distribution"
    [panel] = chart.panels
    assert panel.heading == ""
    span = panel.scale.high - panel.scale.low
    assert panel.scale.low < 3.6 and panel.scale.high > 6.6
    assert len(panel.bins) == 30
    assert panel.bins[0][0] == pytest.approx((3.6 - panel.scale.low) / span)
    assert panel.bins[0][1] == pytest.approx((3.7 - panel.scale.low) / span)
    assert panel.bins[-1][1] == pytest.approx((6.6 - panel.scale.low) / span)
    assert max(height for _start, _end, height in panel.bins) == pytest.approx(1.0)
    assert panel.median.at == pytest.approx((COPPER_MEDIAN - panel.scale.low) / span)
    assert panel.median.printed == "4,658"
    assert panel.low.at == pytest.approx((COPPER_LOW - panel.scale.low) / span)
    assert panel.low.printed == "3,845"
    assert panel.high.at == pytest.approx((COPPER_HIGH - panel.scale.low) / span)
    assert panel.high.printed == "5,724"
    assert panel.reported is not None
    assert panel.reported.at == pytest.approx((COPPER_BASE - panel.scale.low) / span)
    assert panel.reported.printed == "4,467"
    assert panel.note == (
        "Frecuencia por intervalo de 0,1 kg CO2 eq. "
        "El 33,8\u202f% de los resultados queda por debajo del valor informado."
    )


def test_the_vertical_ticks_of_a_distribution_print_whole_counts_only() -> None:
    table = distribution_of([1.0, 1.0, 2.0], reported=1.5, language="en")
    [chart] = table.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert [tick.printed for tick in panel.counts] == ["0", "1", "2"]
    assert [tick.at for tick in panel.counts] == pytest.approx([0.0, 0.5, 1.0])


def test_the_vertical_ticks_of_every_count_to_two_thousand_are_whole_and_distinct() -> None:
    for largest in range(1, 2001):
        ticks = _count_ticks(largest, "en")
        assert 1 <= len(ticks) <= 6
        printed = [tick.printed for tick in ticks]
        assert len(set(printed)) == len(printed)
        values = [int(text) for text in printed]
        assert all(text == str(value) for text, value in zip(printed, values, strict=True))
        assert values[0] == 0
        gaps = {later - earlier for earlier, later in zip(values, values[1:], strict=False)}
        assert len(gaps) <= 1
        assert all(
            tick.at == pytest.approx(value / largest)
            for tick, value in zip(ticks, values, strict=True)
        )
        assert values[-1] * 2 > largest


def test_a_draw_equal_to_the_reported_value_is_not_below_it() -> None:
    table = distribution_of(
        [1.0, 2.0, 2.0, 3.0],
        summary=summary_of(2.0, 1.0, 3.0, 4),
        reported=2.0,
        language="en",
    )
    [chart] = table.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert "25.0\u202f%" in panel.note
    assert "75.0" not in panel.note


@pytest.mark.parametrize("reported", [100.0, -50.0])
def test_a_reported_value_outside_every_bin_stands_on_the_scale(reported: float) -> None:
    table = distribution_of([1.0, 2.0, 3.0], reported=reported, language="en")
    [chart] = table.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert panel.reported is not None
    assert panel.scale.low <= reported <= panel.scale.high
    assert panel.reported.at == pytest.approx(
        (reported - panel.scale.low) / (panel.scale.high - panel.scale.low)
    )
    assert 0.0 <= panel.reported.at <= 1.0
    assert all(0.0 <= start < end <= 1.0 for start, end, _height in panel.bins)


def test_quantity_two_doubles_every_figure_and_leaves_the_counts() -> None:
    single = distribution_of(
        COPPER_SAMPLES,
        summary=COPPER_SUMMARY,
        reported=COPPER_BASE,
        quantity=1.0,
        language="es",
        method=COPPER_METHOD,
        digits=4,
    )
    double = distribution_of(
        COPPER_SAMPLES,
        summary=COPPER_SUMMARY,
        reported=COPPER_BASE,
        quantity=2.0,
        language="es",
        method=COPPER_METHOD,
        digits=4,
    )
    one = single.drawn[0].panels[0]
    two = double.drawn[0].panels[0]
    assert len(two.bins) == len(one.bins) == 30
    assert [height for _start, _end, height in two.bins] == pytest.approx(
        [height for _start, _end, height in one.bins]
    )
    assert two.scale.low == pytest.approx(2 * one.scale.low)
    assert two.scale.high == pytest.approx(2 * one.scale.high)
    assert two.median.printed == printed_number(2 * COPPER_MEDIAN, 4, "es")
    assert two.low.printed == printed_number(2 * COPPER_LOW, 4, "es")
    assert two.high.printed == printed_number(2 * COPPER_HIGH, 4, "es")
    assert two.reported is not None
    assert two.reported.printed == printed_number(2 * COPPER_BASE, 4, "es")
    assert two.median.at == pytest.approx(one.median.at)
    assert two.note == (
        "Frecuencia por intervalo de 0,2 kg CO2 eq. "
        "El 33,8\u202f% de los resultados queda por debajo del valor informado."
    )


def test_a_distribution_without_a_reported_score_leaves_the_share_sentence_out() -> None:
    table = distribution_of([1.0, 2.0, 3.0], reported=None, language="en", method=COPPER_METHOD)
    [chart] = table.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert panel.reported is None
    assert panel.note == "Frequency per interval of 0.1 kg CO2 eq."


@pytest.mark.parametrize(
    ("language", "width", "printed", "note"),
    [
        (
            "en",
            "1.0",
            ("2.50", "3.00", "4.50", "4.00"),
            "Frequency per interval of 1.0 kg CO2 eq. "
            "50.0\u202f% of the results lie below the reported value.",
        ),
        (
            "es",
            "1,0",
            ("2,50", "3,00", "4,50", "4,00"),
            "Frecuencia por intervalo de 1,0 kg CO2 eq. "
            "El 50,0\u202f% de los resultados queda por debajo del valor informado.",
        ),
    ],
)
def test_distribution_panel_places_bins_and_prints_figures_and_share(
    language: Language, width: str, printed: tuple[str, ...], note: str
) -> None:
    panel = distribution_panel(
        heading="Mining",
        unit="kg CO2 eq",
        bins=Bins(width=1.0, start=2.0, counts=[1, 3, 2]),
        width=width,
        figures=DrawnFigures(low=2.5, median=3.0, high=4.5, reported=4.0, below=0.5),
        digits=3,
        language=language,
    )
    assert panel.heading == "Mining"
    assert panel.scale.low == pytest.approx(1.85)
    assert panel.scale.high == pytest.approx(5.15)
    assert panel.scale.zero is None
    assert [tick.printed for tick in panel.scale.ticks] == ["2", "3", "4", "5"]
    span = 5.15 - 1.85
    first, second, third = panel.bins
    assert first == pytest.approx(((2.0 - 1.85) / span, (3.0 - 1.85) / span, 1 / 3))
    assert second == pytest.approx(((3.0 - 1.85) / span, (4.0 - 1.85) / span, 1.0))
    assert third == pytest.approx(((4.0 - 1.85) / span, (5.0 - 1.85) / span, 2 / 3))
    assert [tick.printed for tick in panel.counts] == ["0", "1", "2", "3"]
    assert [tick.at for tick in panel.counts] == pytest.approx([0.0, 1 / 3, 2 / 3, 1.0])
    assert (panel.low.at, panel.median.at, panel.high.at) == pytest.approx(
        ((2.5 - 1.85) / span, (3.0 - 1.85) / span, (4.5 - 1.85) / span)
    )
    assert panel.reported is not None
    assert panel.reported.at == pytest.approx((4.0 - 1.85) / span)
    assert (
        panel.low.printed,
        panel.median.printed,
        panel.high.printed,
        panel.reported.printed,
    ) == printed
    assert panel.note == note


@pytest.mark.parametrize(
    ("language", "width", "note"),
    [
        ("en", "1.0", "Frequency per interval of 1.0 kg CO2 eq."),
        ("es", "1,0", "Frecuencia por intervalo de 1,0 kg CO2 eq."),
    ],
)
def test_distribution_panel_with_a_reported_value_and_no_share_leaves_the_share_sentence_out(
    language: Language, width: str, note: str
) -> None:
    panel = distribution_panel(
        heading="Mining",
        unit="kg CO2 eq",
        bins=Bins(width=1.0, start=2.0, counts=[1, 3, 2]),
        width=width,
        figures=DrawnFigures(low=2.5, median=3.0, high=4.5, reported=4.0, below=None),
        digits=3,
        language=language,
    )
    assert panel.reported is not None
    assert panel.note == note


@pytest.mark.parametrize(
    ("language", "width", "note"),
    [
        ("en", "1.0", "Frequency per interval of 1.0 kg CO2 eq."),
        ("es", "1,0", "Frecuencia por intervalo de 1,0 kg CO2 eq."),
    ],
)
def test_distribution_panel_with_neither_reported_value_nor_share_leaves_its_sentence_out(
    language: Language, width: str, note: str
) -> None:
    panel = distribution_panel(
        heading="Mining",
        unit="kg CO2 eq",
        bins=Bins(width=1.0, start=2.0, counts=[1, 3, 2]),
        width=width,
        figures=DrawnFigures(low=2.5, median=3.0, high=4.5, reported=None, below=None),
        digits=3,
        language=language,
    )
    assert panel.reported is None
    assert panel.note == note


def test_a_distribution_of_two_units_names_each_unit_in_its_panel() -> None:
    other = WATER.model_copy(update={"unit": "MJ"})
    categories = [
        MonteCarloCategory(
            method_id=GWP.id,
            summary=summary_of(2.0, 1.0, 3.0, 3),
            samples=[1.0, 2.0, 3.0],
        ),
        MonteCarloCategory(
            method_id=other.id,
            summary=summary_of(20.0, 10.0, 30.0, 3),
            samples=[10.0, 20.0, 30.0],
        ),
    ]
    block = SensitivityBlock(
        id="spread",
        alias="mix",
        mode="monte_carlo",
        run_id=uuid.UUID(int=11),
        draw="distribution",
    )
    run = run_of(categories, [GWP, other])
    held = source("mix")
    table = sensitivity_table(block, held, run, "en")
    assert [column.unit for column in table.columns][:3] == [None, None, None]
    draws = RunDraws(
        categories=tuple(categories),
        reported={GWP.id: 2.0, other.id: 20.0},
        units={GWP.id: GWP.unit, other.id: "MJ"},
    )
    held_table = charted(block, table, {"mix": held}, "en", draws)
    [chart] = held_table.drawn
    assert isinstance(chart, DistributionChart)
    assert [panel.note for panel in chart.panels] == [
        f"Frequency per interval of 0.1 {GWP.unit}. "
        "33.3\u202f% of the results lie below the reported value.",
        "Frequency per interval of 1 MJ. 33.3\u202f% of the results lie below the reported value.",
    ]


def test_a_distribution_beside_another_study_is_refused_naming_the_mode() -> None:
    with pytest.raises(ValidationError, match="tornado"):
        SensitivityBlock(id="spread", alias="mix", mode="tornado", draw="distribution")


def test_a_distribution_of_ten_categories_draws_ten_panels_with_their_headings() -> None:
    methods = [
        Method.of(
            (FIXTURE_DATABASE.name, "family", f"category {index}", f"indicator {index}"),
            "kg CO2 eq",
            direction=None,
            caveat=None,
        )
        for index in range(10)
    ]
    categories = [
        MonteCarloCategory(
            method_id=method.id,
            summary=summary_of(2.0 + index, 1.9 + index, 2.1 + index, 4),
            samples=[1.0 + index, 2.0 + index, 2.5 + index, 3.0 + index],
        )
        for index, method in enumerate(methods)
    ]
    block = SensitivityBlock(
        id="spread",
        alias="mix",
        mode="monte_carlo",
        run_id=uuid.UUID(int=11),
        draw="distribution",
    )
    run = run_of(categories, methods)
    held = source("mix")
    table = sensitivity_table(block, held, run, "en")
    draws = RunDraws(
        categories=tuple(categories),
        reported={method.id: 2.0 + index for index, method in enumerate(methods)},
        units={method.id: method.unit for method in methods},
    )
    held_table = charted(block, table, {"mix": held}, "en", draws)
    [chart] = held_table.drawn
    assert isinstance(chart, DistributionChart)
    assert len(chart.panels) == 10
    assert [panel.heading for panel in chart.panels] == [row.label for row in table.rows]


@pytest.mark.parametrize(
    "samples",
    [[1.0], [1.0, 2.0], [4.47, 4.47, 4.47], [0.0, 0.0, 0.0]],
)
def test_charted_draws_a_distribution_of_one_two_equal_or_zero_draws(samples: list[float]) -> None:
    table = distribution_of(samples, reported=2.0, language="en")
    assert table.state == "ok"
    [chart] = table.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert len(panel.bins) >= 1
    assert panel.reported is not None


def test_a_distribution_of_a_stripped_run_draws_the_interval_and_says_why() -> None:
    block = SensitivityBlock(
        id="spread",
        alias="mix",
        mode="monte_carlo",
        run_id=uuid.UUID(int=11),
        draw="distribution",
    )
    category = MonteCarloCategory(
        method_id=GWP.id,
        summary=summary_of(4.2, 4.0, 4.4, 3),
        samples=None,
    )
    run = run_of([category], [GWP])
    table = sensitivity_table(block, source("mix"), run, "en")
    draws = RunDraws(categories=(category,), reported={GWP.id: 4.158}, units={GWP.id: GWP.unit})
    held = charted(block, table, {"mix": source("mix")}, "en", draws)
    assert held.state == "ok" and held.causes == []
    assert held.notes == [said("samples_missing", "en")]
    [chart] = held.drawn
    assert isinstance(chart, IntervalChart)


def test_a_distribution_with_one_stripped_category_draws_the_interval_and_says_why() -> None:
    third = Method.of(
        (FIXTURE_DATABASE.name, "family", "third category", "third indicator"),
        GWP.unit,
        direction=None,
        caveat=None,
    )
    methods = [GWP, WATER, third]
    categories = [
        MonteCarloCategory(
            method_id=GWP.id,
            summary=summary_of(2.0, 1.0, 3.0, 3),
            samples=[1.0, 2.0, 3.0],
        ),
        MonteCarloCategory(
            method_id=WATER.id,
            summary=summary_of(2.0, 1.0, 3.0, 3),
            samples=[1.0, 2.0, 3.0],
        ),
        MonteCarloCategory(
            method_id=third.id,
            summary=summary_of(2.0, 1.0, 3.0, 3),
            samples=None,
        ),
    ]
    block = SensitivityBlock(
        id="spread",
        alias="mix",
        mode="monte_carlo",
        run_id=uuid.UUID(int=11),
        draw="distribution",
    )
    run = run_of(categories, methods)
    held = source("mix")
    table = sensitivity_table(block, held, run, "en")
    assert table.notes == []
    draws = RunDraws(
        categories=tuple(categories),
        reported={method.id: 2.0 for method in methods},
        units={method.id: method.unit for method in methods},
    )
    held_table = charted(block, table, {"mix": held}, "en", draws)
    assert held_table.notes == [said("samples_missing", "en")]
    [chart] = held_table.drawn
    assert isinstance(chart, IntervalChart)


def test_a_distribution_block_asking_for_a_table_does_not_note_missing_samples() -> None:
    third = Method.of(
        (FIXTURE_DATABASE.name, "family", "third category", "third indicator"),
        GWP.unit,
        direction=None,
        caveat=None,
    )
    methods = [GWP, WATER, third]
    categories = [
        MonteCarloCategory(
            method_id=GWP.id,
            summary=summary_of(2.0, 1.0, 3.0, 3),
            samples=[1.0, 2.0, 3.0],
        ),
        MonteCarloCategory(
            method_id=WATER.id,
            summary=summary_of(2.0, 1.0, 3.0, 3),
            samples=[1.0, 2.0, 3.0],
        ),
        MonteCarloCategory(
            method_id=third.id,
            summary=summary_of(2.0, 1.0, 3.0, 3),
            samples=None,
        ),
    ]
    block = SensitivityBlock(
        id="spread",
        alias="mix",
        mode="monte_carlo",
        run_id=uuid.UUID(int=11),
        draw="distribution",
        show_as="table",
    )
    run = run_of(categories, methods)
    held = source("mix")
    table = sensitivity_table(block, held, run, "en")
    draws = RunDraws(
        categories=tuple(categories),
        reported={method.id: 2.0 for method in methods},
        units={method.id: method.unit for method in methods},
    )
    held_table = charted(block, table, {"mix": held}, "en", draws)
    assert held_table.drawn == []
    assert said("samples_missing", "en") not in held_table.notes


def test_a_stored_sensitivity_block_with_no_draw_draws_its_interval_even_with_samples_held() -> (
    None
):
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=uuid.UUID(int=11))
    assert block.draw == "interval"
    category = MonteCarloCategory(
        method_id=GWP.id,
        summary=summary_of(4.2, 4.0, 4.4, 3),
        samples=[4.0, 4.2, 4.4],
    )
    run = run_of([category], [GWP])
    table = sensitivity_table(block, source("mix"), run, "en")
    draws = RunDraws(categories=(category,), reported={GWP.id: 4.158}, units={GWP.id: GWP.unit})
    held = charted(block, table, {"mix": source("mix")}, "en", draws)
    [chart] = held.drawn
    assert isinstance(chart, IntervalChart)


def test_cases_a_rounding_apart_share_a_scale_about_their_value() -> None:
    block = ComparisonBlock(
        id="cases", show_as="chart", aliases=["base", "other"], method_ids=[GWP.id], base="base"
    )
    sources = {"base": source("base", label="Base"), "other": source("other", label="Other")}
    [chart] = comparison_charted(
        block, sources, {"base": 4.158, "other": 4.158000000000001}, "es"
    ).drawn
    assert isinstance(chart, PointsChart)
    panel = chart.panels[0]
    assert panel.scale.low == pytest.approx(4.158 - 0.05 * 4.158)
    assert panel.scale.high == pytest.approx(4.158 + 0.05 * 4.158)
    assert [tick.printed for tick in panel.scale.ticks] == ["4,0", "4,1", "4,2", "4,3"]
    assert all(0.0 < point.at < 1.0 for point in panel.bands[0].points)


def test_cases_a_thousandth_apart_still_stand_apart() -> None:
    block = ComparisonBlock(
        id="cases", show_as="chart", aliases=["base", "other"], method_ids=[GWP.id], base="base"
    )
    sources = {"base": source("base", label="Base"), "other": source("other", label="Other")}
    [chart] = comparison_charted(block, sources, {"base": 4.158, "other": 4.158001}).drawn
    assert isinstance(chart, PointsChart)
    first, second = chart.panels[0].bands[0].points
    assert first.at < 0.2 and second.at > 0.8
    scale = scale_of([4.158, 4.158001], False, "en")
    span = scale.high - scale.low
    assert (4.158 - scale.low) / span < 0.2
    assert (4.158001 - scale.low) / span > 0.8


def test_draws_a_rounding_apart_make_one_bin() -> None:
    bins = bins_of([4.158, 4.158000000000001] * 15)
    assert bins.width == pytest.approx(0.01)
    assert bins.counts == [30]


def test_draws_a_thousandth_apart_make_several_bins() -> None:
    bins = bins_of([4.158, 4.158001] * 15)
    assert bins.width < 0.001
    assert len(bins.counts) >= 2
    assert sum(bins.counts) == 30


def test_a_draw_a_rounding_below_the_reported_value_is_not_below_it() -> None:
    samples = [4.158] * 10 + [4.158000000000001] * 10 + [4.157999999999999] * 10
    table = distribution_of(samples, reported=4.158, language="en")
    [chart] = table.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert panel.note == (
        "Frequency per interval of 0.01 kg CO2-Eq. "
        "0.0\u202f% of the results lie below the reported value."
    )


def test_a_base_far_below_the_value_prints_the_change_as_an_amount() -> None:
    assert printed_change(0.5, 1e-17, "kg CO2 eq", 4, "es") == "+0,5000 kg CO2 eq"


def test_the_steps_and_waterfall_of_stages_against_zero_end_at_zero() -> None:
    base, other = sources_of()
    base_split = split({"mine": 0.7, "use": 0.1})
    other_split = staged(0.0, [stage_part("mine", 0.0, 1.0), stage_part("use", 0.0, 1.0)])
    table = attribution_table(
        attribution_block_of(), base, other, base_split, other_split, GWP, "en"
    )
    for chart in (
        waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "en"),
        steps_chart(table, "Base", "Low grade", 4, "en"),
    ):
        assert chart.steps[-1].end == chart.other.at
        assert chart.steps[-1].running == "0"
        assert chart.other.printed == "0"


def test_eight_stages_of_scientific_figures_answer_the_steps_form_at_the_whole_width() -> None:
    base, other = sources_of()
    scores = {f"stage {index}": 1e-5 for index in range(8)}
    changed = {name: amount + 1.23457e-6 for name, amount in scores.items()}
    table = attribution_table(
        attribution_block_of(digits=6), base, other, split(scores), split(changed), GWP, "en"
    )
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 6, "en")
    assert isinstance(chart, StepsChart)


def test_four_copper_stages_stay_a_waterfall_at_the_whole_width() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    table = attribution_table(
        attribution_block_of(), base, other, base_split, other_split, GWP, "es"
    )
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "es")
    assert isinstance(chart, WaterfallChart)
    assert (chart.base.printed, chart.other.printed) == ("4,467", "5,691")
    assert [step.printed for step in chart.steps] == [
        "+0,5723",
        "+0,4033",
        "+0,2459",
        "+0,002506",
    ]


def test_two_neighbouring_figures_one_point_too_wide_do_not_fit() -> None:
    first = 1.1 * text_width("+0,5723", LABEL_SIZE)
    second = 1.1 * text_width("+0,4033", LABEL_SIZE)
    room = (first + second) / 2 + 4
    assert _figures_fit(["+0,5723", "+0,4033"], room, LABEL_SIZE)
    assert not _figures_fit(["+0,5723", "+0,4033"], room - 1.0, LABEL_SIZE)


def test_the_last_step_of_stages_ending_at_a_total_ends_where_its_mark_stands() -> None:
    base, other = sources_of()
    base_split = staged(
        0.0, [stage_part("a", 0.0, 1.0), stage_part("b", 0.0, 1.0), stage_part("c", 0.0, 1.0)]
    )
    other_split = staged(
        0.6,
        [
            stage_part("a", 0.4, 0.6),
            stage_part("b", 0.15, 0.6),
            stage_part("c", 0.05, 0.6),
        ],
    )
    table = attribution_table(
        attribution_block_of(), base, other, base_split, other_split, GWP, "en"
    )
    waterfall = waterfall_chart(table, "Base", "Other", DRAWING_WIDTH, LABEL_SIZE, 4, "en")
    steps = steps_chart(table, "Base", "Other", 4, "en")
    assert isinstance(waterfall, WaterfallChart) and isinstance(steps, StepsChart)
    for chart in (waterfall, steps):
        assert chart.steps[-1].end == chart.other.at


def test_a_steps_chart_prints_a_running_residue_on_the_way_as_zero() -> None:
    base, other = sources_of()
    base_split = staged(
        0.30000000000000004,
        [stage_part("b", 0.2, 1.0), stage_part("a", 0.1, 1.0), stage_part("c", 0.0, 1.0)],
    )
    other_split = staged(
        1.0,
        [stage_part("b", 0.0, 1.0), stage_part("a", 0.0, 1.0), stage_part("c", 1.0, 1.0)],
    )
    table = attribution_table(
        attribution_block_of(), base, other, base_split, other_split, GWP, "en"
    )
    chart = steps_chart(table, "Base", "Other", 4, "en")
    assert chart.steps[1].running == "0"


def test_an_end_figure_wider_than_its_column_does_not_fit_beside_a_short_neighbour() -> None:
    wide = "1.23457 × 10⁻⁶"
    short = "0"
    wide_width = 1.1 * text_width(wide, LABEL_SIZE)
    short_width = 1.1 * text_width(short, LABEL_SIZE)
    column = (wide_width + short_width) / 2 + 5
    assert column < wide_width
    assert not _figures_fit([wide, short], column, LABEL_SIZE)
    assert not _figures_fit([short, wide], column, LABEL_SIZE)


def ring_table_from_split(
    split: StageSplit,
    language: Language = "en",
    order: StageOrder = "chain",
    source_fields: dict[str, object] | None = None,
) -> HydratedTable:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage", order=order)
    held = source("mix", **({} if source_fields is None else source_fields))
    return charted(
        block,
        contribution_table(block, held, split, GWP, language),
        {"mix": held},
        language,
    )


def stage_ring_table(
    parts: list[tuple[str, float]],
    total: float,
    language: Language = "es",
    order: StageOrder = "chain",
) -> HydratedTable:
    return ring_table_from_split(
        StageSplit(
            counted=[stage_part(name, amount, total) for name, amount in parts],
            separate=[],
            total=total,
            avoided=[],
            counted_avoided=[],
        ),
        language,
        order,
    )


def test_the_copper_ring_draws_seven_slices_summing_to_one_turn_with_two_strong() -> None:
    table = stage_ring_table(
        [
            ("Water", 0.006594),
            ("Electricity", 1.555),
            ("Mine", 1.506),
            ("Concentration", 0.6471),
            ("Transport", 0.09763),
            ("Smelting", 0.4575),
            ("Refining", 0.1965),
        ],
        4.466324,
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == [
        "electricity",
        "mine",
        "concentration",
        "smelting",
        "refining",
        "transport",
        "water",
    ]
    # 100 * 1.555 / 4.466324 = 34.82 %, ..., and (1.555 + 1.506) / 4.466324 = 68.535... %.
    assert ring.printed == "68,54 %"
    assert ring.note == "del total"
    assert [piece.strong for piece in ring.slices] == [
        True,
        True,
        False,
        False,
        False,
        False,
        False,
    ]
    assert [piece.number for piece in ring.slices] == [2, 3, 4, 6, 7, 5, 1]
    assert ring.slices[0].start == 0.0
    assert abs(ring.slices[-1].end - 1.0) < 1e-12
    for previous, following in zip(ring.slices, ring.slices[1:], strict=False):
        assert abs(following.start - previous.end) < 1e-12
    assert all(piece.end > piece.start for piece in ring.slices)


def test_the_ring_numbers_the_rows_as_ranked_order_places_them() -> None:
    table = stage_ring_table(
        [
            ("Water", 0.006594),
            ("Electricity", 1.555),
            ("Mine", 1.506),
            ("Concentration", 0.6471),
            ("Transport", 0.09763),
            ("Smelting", 0.4575),
            ("Refining", 0.1965),
        ],
        4.466324,
        order="ranked",
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == [
        "electricity",
        "mine",
        "concentration",
        "smelting",
        "refining",
        "transport",
        "water",
    ]
    assert [piece.number for piece in ring.slices] == [1, 2, 3, 4, 5, 6, 7]


def test_a_stage_holding_eighty_percent_is_strong_alone() -> None:
    table = stage_ring_table([("large", 4.0), ("small", 1.0)], 5.0)
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.strong for piece in ring.slices] == [True, False]
    assert ring.printed == "80,00 %"


def test_four_equal_stages_give_two_strong() -> None:
    table = stage_ring_table(
        [("a", 1.0), ("b", 1.0), ("c", 1.0), ("d", 1.0)],
        4.0,
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == ["a", "b", "c", "d"]
    assert [piece.strong for piece in ring.slices] == [True, True, False, False]


def test_six_equal_stages_give_three_strong_and_half_the_total() -> None:
    table = stage_ring_table(
        [("a", 1.0), ("b", 1.0), ("c", 1.0), ("d", 1.0), ("e", 1.0), ("f", 1.0)],
        6.0,
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert len(ring.slices) == 6
    assert [piece.strong for piece in ring.slices] == [
        True,
        True,
        True,
        False,
        False,
        False,
    ]
    assert ring.printed == "50,00 %"


def test_seven_equal_stages_give_three_strong_at_most() -> None:
    table = stage_ring_table(
        [
            ("a", 1.0),
            ("b", 1.0),
            ("c", 1.0),
            ("d", 1.0),
            ("e", 1.0),
            ("f", 1.0),
            ("g", 1.0),
        ],
        7.0,
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.strong for piece in ring.slices] == [
        True,
        True,
        True,
        False,
        False,
        False,
        False,
    ]
    assert ring.printed == "42,86 %"


def test_a_zero_stage_has_no_slice_and_keeps_its_row_number() -> None:
    table = stage_ring_table(
        [("first", 2.0), ("zero", 0.0), ("third", 1.0)],
        3.0,
        "en",
    )
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == ["first", "third"]
    assert [piece.number for piece in ring.slices] == [1, 3]
    assert ring.slices[0].start == 0.0
    assert ring.slices[0].end == pytest.approx(2.0 / 3.0)
    assert ring.slices[1].start == pytest.approx(2.0 / 3.0)
    assert ring.slices[1].end == pytest.approx(1.0)


def test_a_contribution_over_a_total_below_zero_draws_bars_with_no_ring() -> None:
    table = ring_table_from_split(
        StageSplit(
            counted=[
                StagePart(stage="A", score=2.0, fraction=None, processes=[]),
                StagePart(stage="B", score=-2.836, fraction=None, processes=[]),
            ],
            separate=[],
            total=-0.836,
            avoided=[],
            counted_avoided=[],
        )
    )
    assert table.unprinted == ["share"]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    assert chart.ring is None


def test_a_contribution_over_a_zero_total_draws_bars_with_no_ring() -> None:
    table = ring_table_from_split(
        StageSplit(
            counted=[
                StagePart(stage="A", score=2.0, fraction=None, processes=[]),
                StagePart(stage="B", score=-2.0, fraction=None, processes=[]),
            ],
            separate=[],
            total=0.0,
            avoided=[],
            counted_avoided=[],
        )
    )
    assert table.unprinted == ["share"]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    assert chart.ring is None


def test_a_contribution_with_a_counted_stage_below_zero_draws_bars_with_no_ring() -> None:
    table = stage_ring_table([("use", 4.0), ("credit", -1.0)], 3.0, "en")
    assert table.unprinted == ["share"]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    assert chart.ring is None


def test_a_contribution_of_one_stage_has_no_ring() -> None:
    table = stage_ring_table([("only", 3.0)], 3.0, "en")
    assert table.unprinted == []
    assert ring_of(table, "en") is None


def test_a_contribution_by_process_has_no_ring() -> None:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        processes=[
            Hotspot(
                rank=1,
                ref=ForegroundRef(code="a"),
                name="a",
                location=None,
                reference_product="widget",
                score=3.0,
                fraction=0.75,
            ),
            Hotspot(
                rank=2,
                ref=ForegroundRef(code="b"),
                name="b",
                location=None,
                reference_product="widget",
                score=1.0,
                fraction=0.25,
            ),
        ],
        cut=no_cut(),
    )
    table = charted(
        block,
        contribution_table(block, source("mix"), result, GWP, "en"),
        {"mix": source("mix")},
        "en",
    )
    assert table.unprinted == []
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    assert chart.ring is None


def test_a_contribution_by_flow_has_no_ring() -> None:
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
                sub_compartment=None,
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
    table = charted(
        block,
        contribution_table(block, source("mix"), result, GWP, "en"),
        {"mix": source("mix")},
        "en",
    )
    assert table.unprinted == []
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    assert chart.ring is None


def test_a_rollup_by_stage_has_no_ring() -> None:
    block = RollupBlock(id="roll", aliases=["a"], method_id=GWP.id, by="stage")
    sources = {"a": source("a")}
    decomposed = {
        "a": staged(
            4.0,
            [stage_part("A", 3.0, 4.0), stage_part("B", 1.0, 4.0)],
        )
    }
    table = rollup_table(block, sources, decomposed, GWP, "en")
    assert table.unprinted == []
    held = charted(block, table, sources, "en")
    [chart] = held.drawn
    assert isinstance(chart, BarsChart)
    assert chart.ring is None


def test_a_comparison_has_no_ring() -> None:
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=["a", "b"],
        method_ids=[GWP.id],
    )
    sources = {"a": source("a"), "b": source("b")}
    scores = {"a": {GWP.id: score(3.0)}, "b": {GWP.id: score(1.0)}}
    table = comparison_table(block, sources, scores, {GWP.id: GWP}, "en")
    held = charted(block, table, sources, "en")
    [chart] = held.drawn
    assert isinstance(chart, BarsChart)
    assert chart.ring is None


def test_two_counted_stages_with_avoided_products_beside_the_total_draw_two_slices() -> None:
    label = "Avoided products"
    split = StageSplit(
        counted=[stage_part("first", 3.0, 4.0), stage_part("second", 1.0, 4.0)],
        separate=[StagePart(stage=label, score=-163.66, fraction=None, processes=[])],
        total=4.0,
        avoided=[avoided_entry("a", label, -163.66)],
        counted_avoided=[],
    )
    table = ring_table_from_split(
        split,
        "en",
        source_fields={"avoided_label": label, "separates_avoided": True},
    )
    assert table.total == 4.0
    assert table.unprinted == []
    assert [row.key for row in table.rows] == ["first", "second", "avoided_products"]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == ["first", "second"]
    assert ring.slices[0].end == pytest.approx(0.75)
    assert ring.slices[1].end == pytest.approx(1.0)
    assert ring.printed == "75.00 %"
    assert ring.note == "of the total"


def test_the_ring_note_is_the_english_word_of_the_total() -> None:
    table = stage_ring_table([("large", 3.0), ("small", 1.0)], 4.0, "en")
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert ring.note == "of the total"
    assert ring.printed == "75.00 %"


def test_a_stage_reported_separately_is_in_no_slice_and_moves_no_number() -> None:
    split = StageSplit(
        counted=[stage_part("first", 3.0, 4.0), stage_part("second", 1.0, 4.0)],
        separate=[StagePart(stage="reported", score=2.0, fraction=None, processes=[])],
        total=4.0,
        avoided=[],
        counted_avoided=[],
    )
    table = ring_table_from_split(split, "en")
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == ["first", "second"]
    assert [piece.number for piece in ring.slices] == [1, 2]
    assert ring.slices[-1].end == pytest.approx(1.0)


def test_a_printed_share_label_decides_no_ring() -> None:
    table = stage_ring_table([("first", 3.0), ("second", 1.0)], 4.0, "en")
    retitled = table.model_copy(
        update={
            "columns": [
                column.model_copy(update={"label": "Label"}) if column.key == "share" else column
                for column in table.columns
            ]
        }
    )
    ring = ring_of(retitled, "en")
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == ["first", "second"]


def test_a_bars_chart_without_a_ring_holds_none() -> None:
    assert BarsChart(panels=[], total="0").ring is None


def test_bars_chart_takes_its_ring_with_no_default() -> None:
    assert inspect.signature(bars_chart).parameters["ring"].default is inspect.Parameter.empty
