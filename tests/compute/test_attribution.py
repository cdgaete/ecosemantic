from __future__ import annotations

import uuid

import pytest

from ecosemantic.compute.charts import (
    StepsChart,
    WaterfallChart,
    steps_chart,
    waterfall_chart,
)
from ecosemantic.compute.presentation import caption_of, charted, prose_runs, sections_of
from ecosemantic.compute.reports import table_values
from ecosemantic.compute.stage_layout import DRAWING_WIDTH, LABEL_SIZE
from ecosemantic.compute.stages import StageSplit
from ecosemantic.compute.words import printed_signed, said
from ecosemantic.errors import build_label
from ecosemantic.ports.reports import (
    AttributionBlock,
    Language,
    NamedGroup,
    NarrativeBlock,
    ReportDocument,
    SourceRef,
)
from tests.compute.test_reports import (
    FIXTURE_DATABASE,
    GWP,
    OTHER_DATABASE,
    attribution_table,
    avoided_part,
    source,
    stage_part,
    staged,
    titles_of,
)

BASE_TOTAL = 4.466684873780768
OTHER_TOTAL = 5.690737910302977
BASE_STAGES = {
    "mine": 1.5,
    "electricity": 1.2,
    "concentration": 0.8,
    "water": 0.366684873780768,
    "smelting": 0.3,
    "transport": 0.2,
    "refining": 0.1,
}
CHANGES = {
    "mine": 0.5723,
    "electricity": 0.4033,
    "concentration": 0.245947,
    "water": 0.002506036522209737,
}


def split(scores: dict[str, float]):
    """One stage split of these scores, its total their sum."""
    total = sum(scores.values())
    return staged(total, [stage_part(name, amount, total) for name, amount in scores.items()])


def copper_splits():
    """The copper base and low-grade splits on the copper report's amounts."""
    other = {name: amount + CHANGES.get(name, 0.0) for name, amount in BASE_STAGES.items()}
    return split(BASE_STAGES), split(other)


def block_of(**fields: object) -> AttributionBlock:
    held: dict[str, object] = {
        "id": "why",
        "base_alias": "base",
        "other_alias": "other",
        "method_id": GWP.id,
        "by": "stage",
        "digits": 4,
    }
    return AttributionBlock(**(held | fields))


def sources_of(**fields: object) -> tuple[object, object]:
    base = source("base", label="Base", **fields)
    other = source("other", label="Low grade", **fields)
    return base, other


def test_the_copper_changes_print_in_order_and_name_the_unchanged_stages() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "es")
    assert table.state == "ok" and table.causes == []
    assert table.total == pytest.approx(OTHER_TOTAL - BASE_TOTAL)
    assert [row.key for row in table.rows] == [*BASE_STAGES]
    assert [row.printed[0] for row in table.rows] == [
        "+0,5723",
        "+0,4033",
        "+0,2459",
        "+0,002506",
        "0",
        "0",
        "0",
    ]
    assert table.notes == [
        said("attribution_unchanged", "es", stages="smelting, transport, refining")
    ]


def test_the_copper_rows_sum_to_the_difference_and_the_mine_holds_46_point_8_percent() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "es")
    changes = [float(row.cells[0]) for row in table.rows]
    assert sum(changes) == pytest.approx(float(table.total))
    mine = table.rows[0]
    assert mine.key == "mine"
    assert float(mine.cells[1]) == pytest.approx(46.8, abs=0.1)
    assert table.unprinted == ["share"]
    assert mine.terms == ["part:why:mine", "share:why:mine", None]
    values = table_values(block_of(), table, {GWP.id: GWP}, {"base": base, "other": other})
    assert values["part:why:mine"].value == pytest.approx(0.5723)
    assert values["part:why:mine"].unit == GWP.unit
    assert values["share:why:mine"].value == pytest.approx(46.75451005178859)
    assert values["share:why:mine"].unit == "%"
    assert values["total:why"].value == pytest.approx(OTHER_TOTAL - BASE_TOTAL)
    assert values["total:why"].unit == GWP.unit


def test_an_attribution_scales_each_source_by_its_quantity() -> None:
    base_split, other_split = copper_splits()
    base = source("base", label="Base", quantity=0.5)
    other = source("other", label="Other", quantity=0.5)
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert table.total == pytest.approx((OTHER_TOTAL - BASE_TOTAL) * 0.5)


def test_a_stage_only_the_case_holds_counts_from_zero() -> None:
    base, other = sources_of()
    base_split = split({"mine": 2.0, "smelting": 1.0})
    other_split = split({"mine": 2.0, "smelting": 1.0, "assembly": 0.5})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "en")
    row = next(row for row in table.rows if row.key == "assembly")
    assert row.cells[0] == pytest.approx(0.5)
    assert row.cells[2] == pytest.approx(3.5)
    assert table.total == pytest.approx(0.5)


def test_the_case_against_itself_has_no_step_and_says_so() -> None:
    base, _other = sources_of()
    base_split, _other_split = copper_splits()
    table = attribution_table(block_of(), base, base, base_split, base_split, GWP, "es")
    assert table.state == "ok" and table.total == pytest.approx(0.0)
    assert all(row.cells[0] == 0 for row in table.rows)
    assert table.unprinted == ["share"]
    assert table.notes == [said("attribution_no_change", "es")]
    drawn = charted(block_of(), table, {"base": base, "other": base}, "es")
    assert drawn.drawn == []


def test_changes_print_signed_with_a_minus_sign_and_zero_alone() -> None:
    assert printed_signed(0.5723, 4, "es") == "+0,5723"
    assert printed_signed(-0.15, 4, "es") == "\u22120,1500"
    assert printed_signed(0.0, 4, "en") == "0"


def test_a_waterfall_lists_the_changing_stages_from_largest_rise_and_closes_on_the_totals() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "es")
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "es")
    assert isinstance(chart, WaterfallChart) and chart.form == "waterfall"
    assert [step.key for step in chart.steps] == ["mine", "electricity", "concentration", "water"]
    assert [step.printed for step in chart.steps] == [
        "+0,5723",
        "+0,4033",
        "+0,2459",
        "+0,002506",
    ]
    assert all(step.rises for step in chart.steps)
    assert chart.steps[0].start == pytest.approx(chart.base.at)
    assert chart.steps[-1].end == pytest.approx(chart.other.at)
    assert chart.base.printed == "4,467"
    assert chart.other.printed == "5,691"
    assert all(lines for lines in chart.lines.values())


def test_the_waterfall_orders_rises_first_and_falls_last_while_steps_keep_table_order() -> None:
    base, other = sources_of()
    scores = {
        "electricity": 1.6,
        "mine": 1.3,
        "concentration": 0.8,
        "water": 0.366684873780768,
        "smelting": 0.2,
        "transport": 0.1,
        "refining": 0.1,
    }
    changed = {name: amount + CHANGES.get(name, 0.0) for name, amount in scores.items()}
    table = attribution_table(block_of(), base, other, split(scores), split(changed), GWP, "es")
    waterfall = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "es")
    assert isinstance(waterfall, WaterfallChart)
    assert [step.printed for step in waterfall.steps] == [
        "+0,5723",
        "+0,4033",
        "+0,2459",
        "+0,002506",
    ]
    steps = steps_chart(table, "Base", "Low grade", 4, "es")
    assert [step.key for step in steps.steps] == [row.key for row in table.rows]
    assert [step.key for step in steps.steps[:2]] == ["electricity", "mine"]

    synthetic_base = split({"a": 2.0, "b": 1.5, "c": 1.0, "d": 0.5})
    synthetic_other = split({"a": 0.5, "b": 2.0, "c": 0.5, "d": 2.5})
    synthetic = attribution_table(
        block_of(), base, other, synthetic_base, synthetic_other, GWP, "en"
    )
    chart = waterfall_chart(synthetic, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "en")
    assert isinstance(chart, WaterfallChart)
    assert [step.key for step in chart.steps] == ["d", "b", "c", "a"]
    assert [step.rises for step in chart.steps] == [True, True, False, False]
    assert chart.steps[0].start == pytest.approx(chart.base.at)
    for before, after in zip(chart.steps, chart.steps[1:], strict=False):
        assert after.start == pytest.approx(before.end)
    assert chart.steps[-1].end == pytest.approx(chart.other.at)


def test_a_fall_prints_with_a_minus_and_its_running_total_has_one() -> None:
    base, other = sources_of()
    base_split = split({"mine": 1.0, "smelting": 1.0})
    other_split = split({"mine": 0.0, "smelting": 1.0})
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "es")
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "es")
    assert isinstance(chart, WaterfallChart)
    [step] = chart.steps
    assert step.printed == "\u22121,000"
    assert step.running == "1,000"
    assert not step.rises


def test_a_more_negative_running_total_prints_its_minus_without_a_plus() -> None:
    base, other = sources_of()
    base_split = split({"mine": 1.0, "smelting": 1.0})
    other_split = split({"mine": -3.0, "smelting": 1.0})
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "es")
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "es")
    assert isinstance(chart, WaterfallChart)
    assert chart.steps[0].running == "\u22122,000"


def test_negative_ends_print_with_the_minus_sign_in_both_forms() -> None:
    base, other = sources_of()
    base_split = split({"mine": -0.8, "smelting": -0.036})
    other_split = split({"mine": -0.8, "smelting": -0.099})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "es")
    waterfall = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 3, "es")
    steps = steps_chart(table, "Base", "Low grade", 3, "es")
    for chart in (waterfall, steps):
        figures = [
            chart.base.printed,
            chart.other.printed,
            *[step.printed for step in chart.steps],
            *[step.running for step in chart.steps],
        ]
        assert all("-" not in figure for figure in figures)
        assert chart.base.printed == "\u22120,836"
        assert chart.other.printed == "\u22120,899"


def nine_changing() -> tuple[AttributionBlock, object, object, object]:
    base, other = sources_of()
    scores = {f"stage {index}": float(9 - index) for index in range(9)}
    base_split = split(scores)
    other_split = split({name: amount + 1.0 for name, amount in scores.items()})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "en")
    return block_of(digits=3), base, other, table


def test_nine_changing_stages_answer_the_steps_form() -> None:
    block, base, other, table = nine_changing()
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 3, "en")
    assert isinstance(chart, StepsChart) and chart.form == "steps"
    assert [step.key for step in chart.steps] == [row.key for row in table.rows]
    drawn = charted(block, table, {"base": base, "other": other}, "en")
    assert [one.form for one in drawn.drawn] == ["steps"]


def test_a_label_too_long_for_its_column_answers_the_steps_form() -> None:
    base, other = sources_of()
    long_name = "a long stage name " * 8
    base_split = split({long_name: 2.0, "smelting": 1.0})
    other_split = split({long_name: 2.5, "smelting": 1.0})
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "en")
    assert isinstance(chart, StepsChart)


@pytest.mark.parametrize("width", [DRAWING_WIDTH, (DRAWING_WIDTH - 17.0) / 2])
@pytest.mark.parametrize("long_kind", ["source", "stage"])
def test_a_label_that_fits_nowhere_answers_the_steps_form(width: float, long_kind: str) -> None:
    base, other = sources_of()
    if long_kind == "source":
        base_split = split({"mine": 2.0, "smelting": 1.0})
        other_split = split({"mine": 2.5, "smelting": 1.0})
        base_label, other_label = "L" * 400, "Low grade"
    else:
        word = "W" * 200
        base_split = split({word: 2.0, "smelting": 1.0})
        other_split = split({word: 2.5, "smelting": 1.0})
        base_label, other_label = "Base", "Low grade"
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    chart = waterfall_chart(table, base_label, other_label, width, LABEL_SIZE, 4, "en")
    assert isinstance(chart, StepsChart)
    assert not hasattr(chart, "lines")


def test_only_the_other_case_holds_a_stage_counts_from_zero_and_closes() -> None:
    base, other = sources_of()
    base_split = split({"mine": 2.0})
    other_split = split({"mine": 2.0, "assembly": 0.5})
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    [assembly] = [row for row in table.rows if row.key == "assembly"]
    assert assembly.cells[0] == pytest.approx(0.5)
    assert sum(float(row.cells[0]) for row in table.rows) == pytest.approx(float(table.total))


def test_a_stage_only_the_base_holds_counts_to_zero_and_closes() -> None:
    base, other = sources_of()
    base_split = split({"mine": 2.0, "assembly": 0.5})
    other_split = split({"mine": 2.0})
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    [assembly] = [row for row in table.rows if row.key == "assembly"]
    assert assembly.cells[0] == pytest.approx(-0.5)
    assert assembly.printed[0] == "\u22120.5000"
    assert sum(float(row.cells[0]) for row in table.rows) == pytest.approx(float(table.total))


def test_sources_of_two_databases_differ_naming_the_builds() -> None:
    base, _other = sources_of()
    other = source("other", label="Low grade", database=OTHER_DATABASE)
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes, table.rows) == ("unavailable", ["sources_differ"], [])
    assert table.reason is not None
    assert "database" in table.reason
    assert build_label(FIXTURE_DATABASE.fingerprint) in table.reason
    assert build_label(OTHER_DATABASE.fingerprint) in table.reason


def test_sources_of_two_units_differ_naming_both() -> None:
    base, _other = sources_of()
    other = source("other", label="Low grade", unit="MJ")
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes) == ("unavailable", ["sources_differ"])
    assert table.reason is not None
    assert "kg" in table.reason and "MJ" in table.reason


def test_sources_of_two_reference_products_differ_naming_both() -> None:
    base, _other = sources_of()
    other = source("other", label="Low grade", reference_product="frame")
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes) == ("unavailable", ["sources_differ"])
    assert table.reason is not None
    assert "widget" in table.reason and "frame" in table.reason


def test_a_change_within_one_billionth_of_the_larger_total_is_unchanged() -> None:
    base, other = sources_of()
    base_split = split({"mine": 60.0, "use": 50.0, "smelting": 40.0})
    other_split = split({"mine": 60.0, "use": 51.0, "smelting": 40.0 + 1e-10})
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    row = next(row for row in table.rows if row.key == "smelting")
    assert row.printed[0] == "0"
    assert table.notes == [said("attribution_unchanged", "en", stages="mine, smelting")]
    chart = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "en")
    assert isinstance(chart, WaterfallChart)
    assert [step.key for step in chart.steps] == ["use"]


def test_attribution_rows_ignore_the_order_their_splits_state() -> None:
    base, other = sources_of()
    base_split = split({"small": 1.0, "large": 3.0, "mid": 2.0})
    other_split = split(
        {
            "extra_small": 0.5,
            "large": 3.0,
            "extra_large": 2.0,
            "mid": 2.0,
            "small": 1.0,
        }
    )
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert [row.key for row in table.rows] == [
        "large",
        "mid",
        "small",
        "extra_large",
        "extra_small",
    ]


def test_a_half_block_fits_labels_at_247_points() -> None:
    base = source("base", label="mining mining mining mining")
    other, _ = sources_of()
    base_split = split({"mine": 2.0, "smelting": 1.0})
    other_split = split({"mine": 2.5, "smelting": 1.0})
    block = block_of(width="half")
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    held = charted(block, table, {"base": base, "other": other}, "en")
    assert [chart.form for chart in held.drawn] == ["waterfall"]


def test_sources_of_quantity_one_and_two_differ_naming_both() -> None:
    base, _other = sources_of()
    other = source("other", label="Low grade", quantity=2.0)
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes) == ("unavailable", ["sources_differ"])
    assert table.reason is not None and "quantity" in table.reason
    assert "1" in table.reason and "2" in table.reason


def test_a_split_altered_by_one_percent_does_not_close() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    stages = other_split.stages
    assert stages is not None
    altered = other_split.model_copy(
        update={
            "stages": [
                part.model_copy(update={"score": part.score * 1.01})
                if part.stage == "mine"
                else part
                for part in stages
            ]
        }
    )
    table = attribution_table(block_of(), base, other, base_split, altered, GWP, "en")
    assert (table.state, table.causes, table.rows) == ("unavailable", ["does_not_close"], [])


@pytest.mark.parametrize("other_total", [1e-13, 1e-13 + 3e-12])
def test_cancelling_stages_close_and_a_rounding_change_is_no_change(other_total: float) -> None:
    base, other = sources_of()
    base_split = staged(
        1e-13,
        [stage_part("mine", 1000.0, 1e-13), stage_part("use", -1000.0, 1e-13)],
    )
    other_split = staged(
        other_total,
        [stage_part("mine", 1000.0 + 3e-12, 1e-13), stage_part("use", -1000.0, 1e-13)],
    )
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert table.state == "ok" and table.causes == []
    assert all(row.cells[0] == 0 for row in table.rows)
    assert table.notes == [said("attribution_no_change", "en")]


def test_stages_of_seven_tenths_and_one_tenth_against_zero_end_at_zero() -> None:
    base, other = sources_of()
    base_split = split({"mine": 0.7, "use": 0.1})
    other_split = staged(0.0, [stage_part("mine", 0.0, 1.0), stage_part("use", 0.0, 1.0)])
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert table.state == "ok"
    assert [row.cells[0] for row in table.rows] == [pytest.approx(-0.7), pytest.approx(-0.1)]
    assert table.rows[-1].cells[2] == 0.0
    assert table.rows[-1].printed[2] == "0"
    for chart in (
        waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 4, "en"),
        steps_chart(table, "Base", "Low grade", 4, "en"),
    ):
        assert chart.steps[-1].end == chart.other.at
        assert chart.steps[-1].running == "0"
        assert chart.other.printed == "0"


def test_three_unchanged_stages_of_ordinary_size_keep_their_cells() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "es")
    unchanged = table.rows[-3:]
    assert [row.label for row in unchanged] == ["smelting", "transport", "refining"]
    assert all(row.cells[0] == 0.0 and row.cells[1] == 0.0 for row in unchanged)
    assert [row.printed[0] for row in unchanged] == ["0", "0", "0"]


def test_the_bases_stage_magnitudes_count_in_the_closing_tolerance() -> None:
    base, other = sources_of()
    base_split = staged(
        1e-6,
        [stage_part("mine", 1000.1, 1e-6), stage_part("use", -1000.1, 1e-6)],
    )
    other_split = staged(0.0, [stage_part("mine", 0.0, 1.0)])
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes) == ("ok", [])


def test_the_others_stage_magnitudes_count_in_the_closing_tolerance() -> None:
    base, other = sources_of()
    base_split = staged(0.0, [stage_part("mine", 0.0, 1.0)])
    other_split = staged(
        1e-6,
        [stage_part("mine", 1000.1, 1e-6), stage_part("use", -1000.1, 1e-6)],
    )
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes) == ("ok", [])


def test_gross_stages_close_within_the_totals_they_belong_to() -> None:
    base, other = sources_of()
    base_split = staged(0.0, [stage_part("mine", 1000.0, 1.0), stage_part("use", -1000.0, 1.0)])
    other_split = staged(
        0.0115,
        [stage_part("mine", 1000.01, 0.0115), stage_part("use", -1000.0, 0.0115)],
    )
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes, table.rows) == ("unavailable", ["does_not_close"], [])


def test_the_last_running_total_is_the_others_total_itself() -> None:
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
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert table.state == "ok"
    assert table.rows[-1].cells[2] == 0.6


def test_a_running_residue_on_the_way_is_zero() -> None:
    base, other = sources_of()
    base_split = staged(
        0.30000000000000004,
        [stage_part("b", 0.2, 1.0), stage_part("a", 0.1, 1.0), stage_part("c", 0.0, 1.0)],
    )
    other_split = staged(
        1.0,
        [stage_part("b", 0.0, 1.0), stage_part("a", 0.0, 1.0), stage_part("c", 1.0, 1.0)],
    )
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    assert table.state == "ok"
    assert table.rows[1].cells[2] == 0.0


def report_item(block: AttributionBlock, table, base, other):
    document = ReportDocument(
        id=uuid.UUID(int=13),
        title="Study",
        sources=[
            SourceRef(
                alias="base",
                product_system_id=base.product_system_id,
                content_hash=base.content_hash,
            ),
            SourceRef(
                alias="other",
                product_system_id=other.product_system_id,
                content_hash=other.content_hash,
            ),
        ],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[block])],
    )
    held = charted(block, table, {"base": base, "other": other}, "en")
    [section] = sections_of(
        document,
        {block.id: held},
        {"base": base, "other": other},
        {GWP.id: GWP},
        "en",
        titles_of(document),
    )
    [item] = section.items
    return held, item


def test_show_as_table_draws_the_steps_form_with_no_table_beside_it() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    block = block_of(show_as="table")
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    held, item = report_item(block, table, base, other)
    assert [chart.form for chart in held.drawn] == ["steps"]
    assert (item.chart, item.table) == ("steps", False)


def test_show_as_both_draws_the_waterfall_then_the_steps_and_no_table() -> None:
    base, other = sources_of()
    base_split, other_split = copper_splits()
    block = block_of(show_as="both")
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    held, item = report_item(block, table, base, other)
    assert [chart.form for chart in held.drawn] == ["waterfall", "steps"]
    assert (item.chart, item.table) == ("waterfall", False)


def test_show_as_both_draws_the_steps_once_where_both_would_be_steps() -> None:
    block, base, other, table = nine_changing()
    both = block.model_copy(update={"show_as": "both"})
    held, item = report_item(both, table, base, other)
    assert [chart.form for chart in held.drawn] == ["steps"]
    assert (item.chart, item.table) == ("steps", False)


def test_one_changing_stage_is_a_waterfall_of_one_step() -> None:
    base, other = sources_of()
    base_split = split({"mine": 2.0, "smelting": 1.0})
    other_split = split({"mine": 2.5, "smelting": 1.0})
    table = attribution_table(block_of(), base, other, base_split, other_split, GWP, "en")
    held = charted(block_of(), table, {"base": base, "other": other}, "en")
    [chart] = held.drawn
    assert isinstance(chart, WaterfallChart) and len(chart.steps) == 1


def test_a_stage_reported_separately_changing_alone_shows_no_change_and_both_amounts() -> None:
    base, other = sources_of(apart=["D"])
    block = block_of(digits=3)
    base_split = split({"A": 3.0, "B": 1.0, "D": -2.0})
    other_split = split({"A": 3.0, "B": 1.0, "D": -5.0})
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    assert table.state == "ok" and table.total == pytest.approx(0.0)
    assert [row.key for row in table.rows] == ["a", "b"]
    assert all(row.cells[0] == 0 for row in table.rows)
    assert table.notes == [
        said("attribution_no_change", "en"),
        f"Reported separately for Base: D (\u22122.00 {GWP.unit}).",
        f"Reported separately for Low grade: D (\u22125.00 {GWP.unit}).",
    ]


def test_the_other_source_s_stage_reported_separately_amount_scales_by_its_quantity() -> None:
    base = source("base", label="Base", apart=["D"])
    other = source("other", label="Low grade", apart=["D"])
    base_split = split({"A": 3.0, "D": -1.0})
    other_split = split({"A": 3.0, "D": -0.5})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "en")
    assert table.notes[-2:] == [
        f"Reported separately for Base: D (\u22121.00 {GWP.unit}).",
        f"Reported separately for Low grade: D (\u22120.500 {GWP.unit}).",
    ]


def test_a_stage_reported_separately_of_equal_amounts_is_noted_once_without_a_source() -> None:
    base, other = sources_of(apart=["D"])
    block = block_of(digits=3)
    base_split = split({"A": 3.0, "D": -2.0})
    other_split = split({"A": 4.0, "D": -2.0})
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    assert table.total == pytest.approx(1.0)
    assert table.notes == [f"Reported separately: D (\u22122.00 {GWP.unit})."]


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "Base counts every stage and its avoided products."),
        ("es", "Base cuenta todas las etapas y sus productos evitados."),
    ],
)
def test_an_attribution_says_when_a_source_counts_its_avoided_products(
    language: Language, expected: str
) -> None:
    base = source("base", label="Base", counts_avoided=True)
    other = source("other", label="Low grade")
    base_split = split({"A": 3.0})
    other_split = split({"A": 4.0})
    table = attribution_table(
        block_of(digits=3), base, other, base_split, other_split, GWP, language
    )
    assert expected in table.notes


def test_a_stage_reported_separately_one_source_holds_is_not_absent() -> None:
    base = source("base", label="Base", apart=["D"])
    other = source("other", label="Low grade", apart=["D"])
    block = block_of(digits=3)
    base_split = split({"A": 3.0, "D": -2.0})
    other_split = split({"A": 4.0})
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    assert table.total == pytest.approx(1.0)
    assert table.notes == [f"Reported separately for Base: D (\u22122.00 {GWP.unit})."]


def test_one_source_leaving_stages_out_and_one_counting_every_stage_differ() -> None:
    base = source("base", label="Base")
    other = source("other", label="Low grade", apart=["D"])
    base_split = split({"A": 3.0})
    other_split = split({"A": 4.0, "D": -2.0})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes) == ("unavailable", ["sources_differ"])
    assert table.reason == said(
        "attribution_differs_separate",
        "en",
        base=said("separate_none", "en"),
        other="D",
    )


def test_a_boundary_difference_names_a_source_counting_every_stage_as_none() -> None:
    base = source("base", label="Base", apart=["D"])
    other = source("other", label="Low grade")
    base_split = split({"A": 3.0, "D": -2.0})
    other_split = split({"A": 4.0})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "es")
    assert table.reason == said(
        "attribution_differs_separate",
        "es",
        base="D",
        other=said("separate_none", "es"),
    )


def test_two_sources_each_leaving_stages_out_are_compared_and_noted_by_source() -> None:
    base = source("base", label="Base", apart=["D"])
    other = source("other", label="Low grade", apart=["end"])
    base_split = split({"A": 3.0, "D": -2.0})
    other_split = split({"A": 4.0, "end": -1.0})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "en")
    assert table.state == "ok"
    assert table.notes == [
        f"Reported separately for Base: D (\u22122.00 {GWP.unit}).",
        f"Reported separately for Low grade: end (\u22121.00 {GWP.unit}).",
    ]
    assert table.separate == ["D", "end"]


def test_two_sources_of_one_system_each_counting_what_the_other_leaves_out_differ() -> None:
    base = source("base", label="g", apart=["D"], counted=["A1-A3", "C4"])
    other = source("other", label="h", apart=["C4"], counted=["A1-A3", "D"])
    base_split = split({"A1-A3": 3.0, "C4": 1.0, "D": -2.0})
    other_split = split({"A1-A3": 3.0, "C4": 1.0, "D": -2.0})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "en")
    assert (table.state, table.causes) == ("unavailable", ["sources_differ"])
    assert table.reason == said(
        "attribution_differs_separate",
        "en",
        base="D",
        other="C4",
    )


def test_two_models_naming_module_d_two_ways_and_leaving_it_out_are_compared() -> None:
    base = source("g", label="g", apart=["D"], counted=["A1-A3"])
    other = source("h", label="h", apart=["Beneficios"], counted=["A1-A3"])
    base_split = split({"A1-A3": 3.0, "D": -2.0})
    other_split = split({"A1-A3": 3.0, "Beneficios": -2.0})
    table = attribution_table(block_of(digits=3), base, other, base_split, other_split, GWP, "en")
    assert table.state == "ok"
    assert table.separate == ["D", "Beneficios"]


def test_the_waterfall_and_the_steps_hold_no_stage_reported_separately() -> None:
    base, other = sources_of(apart=["D"])
    block = block_of(digits=3)
    base_split = split({"A": 3.0, "B": 1.0, "D": -2.0})
    other_split = split({"A": 4.0, "B": 1.0, "D": -4.0})
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    waterfall = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 3, "en")
    steps = steps_chart(table, "Base", "Low grade", 3, "en")
    assert isinstance(waterfall, WaterfallChart)
    assert [step.key for step in waterfall.steps] == ["a"]
    assert [step.key for step in steps.steps] == ["a", "b"]


def test_a_difference_with_a_stage_reported_separately_names_the_stages_it_leaves_out() -> None:
    base, other = sources_of(apart=["D"])
    block = block_of(title="Change", digits=3, base_alias="base", other_alias="other")
    base_split = split({"A": 3.0, "B": 1.0, "D": -2.0})
    other_split = split({"A": 4.0, "B": 1.0, "D": -1.0})
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    narrative = NarrativeBlock(id="read", body="{{total:why}}")
    runs = prose_runs(
        narrative,
        table_values(block, table, {GWP.id: GWP}, {"base": base, "other": other}),
        {"why": block},
        {"why": table},
        {"base": base, "other": other},
        {GWP.id: GWP},
        {"why": caption_of(block, {"base": base, "other": other}, {GWP.id: GWP}, "en")},
        "en",
    )
    assert runs is not None
    figures = [run for run in runs if run.kind == "figure"]
    assert [figure.cites[0].label for figure in figures] == [
        "total of Change, with D reported separately"
    ]


def test_difference_stage_keys_stay_with_the_whole_model() -> None:
    base, other = sources_of(apart=["Use A"])
    block = block_of(digits=3)
    base_split = split({"Use A": 1.0, "Use-A": 2.0, "C4": 3.0})
    other_split = split({"Use A": 1.0, "Use-A": 4.0, "C4": 3.0})
    table = attribution_table(block, base, other, base_split, other_split, GWP, "en")
    assert [row.key for row in table.rows] == ["c4", "use_a"]


def test_a_difference_of_two_sources_reporting_avoided_products_has_one_row_beside_the_total() -> (
    None
):
    base = source("base", label="Base", avoided_label="Avoided products", separates_avoided=True)
    other = source(
        "other", label="Low grade", avoided_label="Avoided products", separates_avoided=True
    )
    base_split = StageSplit(
        counted=[stage_part("A", 4.0, 4.0)],
        separate=[stage_part("Avoided products", -2.0, 4.0)],
        total=4.0,
        avoided=[avoided_part("Avoided products", -2.0)],
        counted_avoided=[],
    )
    other_split = StageSplit(
        counted=[stage_part("A", 5.0, 5.0)],
        separate=[stage_part("Avoided products", -3.0, 5.0)],
        total=5.0,
        avoided=[avoided_part("Avoided products", -3.0)],
        counted_avoided=[],
    )
    table = attribution_table(
        block_of(digits=3, base_alias="base", other_alias="other"),
        base,
        other,
        base_split,
        other_split,
        GWP,
        "en",
    )
    row = table.rows[-1]
    assert row.key == "avoided_products"
    assert row.label == "Avoided products (reported separately)"
    assert row.cells[0] == pytest.approx(-1.0)
    assert row.cells[1] is None
    assert row.cells[2] is None
    assert row.printed[2] == ""
    assert row.separate is True
    assert table.separate == ["Avoided products"]
    assert not any("Reported separately" in note for note in table.notes)
    waterfall = waterfall_chart(table, "Base", "Low grade", DRAWING_WIDTH, LABEL_SIZE, 3, "en")
    assert isinstance(waterfall, WaterfallChart)
    assert all(step.key != "avoided_products" for step in waterfall.steps)


def test_an_avoided_products_difference_against_a_source_holding_none_counts_it_from_zero() -> None:
    base = source("base", label="Base", avoided_label="Avoided products", separates_avoided=True)
    other = source("other", label="Low grade")
    base_split = StageSplit(
        counted=[stage_part("A", 4.0, 4.0)],
        separate=[stage_part("Avoided products", -2.0, 4.0)],
        total=4.0,
        avoided=[avoided_part("Avoided products", -2.0)],
        counted_avoided=[],
    )
    other_split = StageSplit(
        counted=[stage_part("A", 5.0, 5.0)], separate=[], total=5.0, avoided=[], counted_avoided=[]
    )
    table = attribution_table(
        block_of(digits=3, base_alias="base", other_alias="other"),
        base,
        other,
        base_split,
        other_split,
        GWP,
        "en",
    )
    row = table.rows[-1]
    assert row.key == "avoided_products"
    assert row.cells[0] == pytest.approx(2.0)
    assert row.cells[1] is None


def test_an_avoided_products_difference_against_a_source_holding_none_is_negative() -> None:
    base = source("base", label="Base")
    other = source(
        "other", label="Low grade", avoided_label="Avoided products", separates_avoided=True
    )
    base_split = StageSplit(
        counted=[stage_part("A", 4.0, 4.0)],
        separate=[],
        total=4.0,
        avoided=[],
        counted_avoided=[],
    )
    other_split = StageSplit(
        counted=[stage_part("A", 4.0, 4.0)],
        separate=[stage_part("Avoided products", -5.0, 4.0)],
        total=4.0,
        avoided=[avoided_part("Avoided products", -5.0)],
        counted_avoided=[],
    )
    table = attribution_table(
        block_of(digits=3, base_alias="base", other_alias="other"),
        base,
        other,
        base_split,
        other_split,
        GWP,
        "en",
    )
    row = table.rows[-1]
    assert row.key == "avoided_products"
    assert row.cells[0] == pytest.approx(-5.0)
