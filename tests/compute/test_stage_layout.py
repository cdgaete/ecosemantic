"""A character's advance, the width table the stage labels are measured with, and where a graph's
stages stand: the boxes, the band, the rows and the arrows between them."""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence

import numpy as np
import pytest

from ecosemantic.compute.label_widths import WIDTHS, advance
from ecosemantic.compute.stage_graph import StageArrow, StageGraph, StageNode, stage_graph
from ecosemantic.compute.stage_layout import (
    BOX_PADDING,
    COLUMN_GAP,
    DRAWING_WIDTH,
    LABEL_SIZE,
    PlacedStage,
    StageDrawing,
    label_lines,
    stage_layout,
    text_width,
)
from ecosemantic.compute.stages import StagePart, StageSplit
from ecosemantic.tables.looks import look_folder
from tests.compute.test_stage_graph import (
    avoided_entry,
    avoided_system,
    chain,
    copper,
    staged,
)
from tests.fonts import advances

PRINTABLE_ASCII = range(0x20, 0x7F)
LATIN_1 = range(0xA0, 0x100)
MINUS = 0x2212
BOLD = {
    "lato": look_folder("plain") / "fonts" / "Lato-Bold.ttf",
    "liberation": look_folder("technical") / "fonts" / "LiberationSans-Bold.ttf",
}


def graph_of_result(system, result, quantity, language, apart=None):
    """The graph of this staged result with these stages reported separately."""
    assert result.stages is not None
    names = set(apart or [])
    counted = [part for part in result.stages if part.stage not in names]
    separate = [part for part in result.stages if part.stage in names]
    split = StageSplit(
        counted=counted,
        separate=separate,
        total=sum(part.score for part in counted),
        avoided=[],
        counted_avoided=[],
    )
    return stage_graph(system, {}, split, result.total.unit, quantity, language)


def test_a_character_advances_by_the_wider_of_the_two_bold_faces() -> None:
    measured = [advances(font) for font in BOLD.values()]
    for code in [*PRINTABLE_ASCII, *LATIN_1, MINUS]:
        wider = max(one.get(code, 1.0) for one in measured)
        assert WIDTHS[chr(code)] == round(wider, 4), code


def test_the_table_holds_printable_ascii_latin_1_and_the_minus_sign_and_nothing_else() -> None:
    assert sorted(WIDTHS) == sorted(chr(code) for code in [*PRINTABLE_ASCII, *LATIN_1, MINUS])


def test_a_character_the_table_holds_advances_by_its_entry() -> None:
    assert advance("\u00e1") == WIDTHS["\u00e1"]
    assert advance("W") == WIDTHS["W"]


def test_a_character_the_table_holds_no_width_for_takes_one_em() -> None:
    for character in ("\u2265", "\u65e5", "\u207b", "\u03b1"):
        assert advance(character) == 1.0


def measured(text: str, size: float) -> float:
    """How wide a text is in points at this size, by the character table."""
    return sum(advance(character) for character in text) * size


def test_a_label_wraps_into_the_words_that_fit_its_box() -> None:
    lines = label_lines("Preparación de agua", 60.0, 8.5)
    assert lines == ["Preparación", "de agua"]
    assert all(measured(line, 8.5) <= 60.0 for line in lines)


def test_a_narrower_box_wraps_the_same_label_into_more_lines() -> None:
    wide = label_lines("Preparación de agua", 90.0, 8.5)
    narrow = label_lines("Preparación de agua", 60.0, 8.5)
    assert wide is not None and narrow is not None
    assert len(narrow) > len(wide)


def test_a_label_past_three_lines_is_none() -> None:
    assert label_lines("Concentración Electrorrefinería Formación", 80.0, 8.5) is not None
    assert label_lines("Concentración Electrorrefinería Formación Preparación", 80.0, 8.5) is None


def test_a_word_wider_than_its_box_is_none() -> None:
    assert label_lines("Electrorrefinería", 20.0, 8.5) is None
    assert label_lines("Electrorrefinería", 200.0, 8.5) == ["Electrorrefinería"]


def a_graph(
    keys: Sequence[str],
    arrows: Sequence[tuple[str, str]],
    product: str,
    labels: Mapping[str, str] | None = None,
    printed: Mapping[str, str] | None = None,
    avoided: str | None = None,
) -> StageGraph:
    """A graph of these stages and arrows, the product standing as the last stage named."""
    return StageGraph(
        nodes=[
            StageNode(
                key=key,
                label=(labels or {}).get(key, key),
                named=True,
                score=1.0,
                share=None,
                printed=(printed or {}).get(key, "1"),
                listed=(printed or {}).get(key, "1"),
            )
            for key in keys
        ],
        arrows=[StageArrow(provider=provider, consumer=consumer) for provider, consumer in arrows],
        product=product,
        avoided=avoided,
        processes=len(keys),
        linked=0,
        shares=False,
        total=float(len(keys)),
        unit="kg",
    )


def chained(prefix: str, count: int) -> list[str]:
    """A chain of these keys, each supplying the next."""
    return [f"{prefix}{index}" for index in range(count)]


def chain_arrows(keys: Sequence[str]) -> list[tuple[str, str]]:
    """The arrows of a chain, each stage supplying the next."""
    return list(zip(keys, keys[1:], strict=False))


def test_a_graph_of_more_than_twenty_stages_is_listed() -> None:
    keys = chained("s", 21)
    layout = stage_layout(a_graph(keys, chain_arrows(keys), "s20"))
    assert (layout.form, layout.why) == ("listed", "stages")
    assert (layout.roomy, layout.close) == (None, None)


def test_a_graph_of_more_than_thirty_two_arrows_is_listed() -> None:
    keys = chained("s", 20)
    arrows = [
        *chain_arrows(keys),
        ("s1", "s3"),
        ("s1", "s4"),
        ("s1", "s5"),
        ("s1", "s6"),
        ("s2", "s4"),
        ("s2", "s5"),
        ("s2", "s6"),
        ("s2", "s7"),
        ("s3", "s5"),
        ("s3", "s6"),
        ("s3", "s7"),
        ("s4", "s6"),
        ("s4", "s7"),
        ("s4", "s8"),
    ]
    assert len(arrows) == 33
    layout = stage_layout(a_graph(keys, arrows, "s19"))
    assert (layout.form, layout.why) == ("listed", "arrows")


def test_a_graph_whose_arrows_make_a_loop_is_listed() -> None:
    layout = stage_layout(a_graph(["a", "b", "p"], [("a", "b"), ("b", "a"), ("b", "p")], "p"))
    assert (layout.form, layout.why) == ("listed", "loop")


def test_two_shared_inputs_give_way_to_the_list() -> None:
    keys = ["x", "y", "a", "b", "c", "p"]
    arrows = [
        ("x", "a"),
        ("x", "b"),
        ("x", "c"),
        ("y", "a"),
        ("y", "b"),
        ("y", "c"),
        ("a", "p"),
        ("b", "p"),
        ("c", "p"),
    ]
    layout = stage_layout(a_graph(keys, arrows, "p"))
    assert (layout.form, layout.why) == ("listed", "shared_inputs")


def test_a_stage_that_supplies_nothing_is_listed() -> None:
    arrows = [("a", "b"), ("a", "p")]
    layout = stage_layout(a_graph(["a", "b", "c", "p"], arrows, "p"))
    assert (layout.form, layout.why) == ("listed", "loose_stage")


def test_a_graph_of_more_than_six_columns_is_listed() -> None:
    keys = chained("s", 7)
    layout = stage_layout(a_graph(keys, chain_arrows(keys), "s6"))
    assert (layout.form, layout.why) == ("listed", "columns")


def test_a_graph_of_more_than_six_rows_is_listed() -> None:
    keys = ["b", "a", "p", "w0", "w1", "w2", "w3", "w4", "w5"]
    arrows = [
        ("a", "p"),
        ("b", "w0"),
        ("b", "w1"),
        ("b", "w2"),
        *((branch, "p") for branch in ["w0", "w1", "w2", "w3", "w4", "w5"]),
    ]
    layout = stage_layout(a_graph(keys, arrows, "p"))
    assert (layout.form, layout.why) == ("listed", "rows")


def test_a_label_that_does_not_fit_three_lines_in_its_box_is_listed() -> None:
    keys = chained("s", 6)
    labels = {"s3": "Electrorrefineríadelcobre"}
    layout = stage_layout(a_graph(keys, chain_arrows(keys), "s5", labels))
    assert (layout.form, layout.why) == ("listed", "label")


def test_a_separate_label_is_measured_and_wrapped_in_a_chain_of_four_stages() -> None:
    graph = graph_of_result(
        chain(["A", "B", "C", "D"]),
        staged({"A": 3.0, "B": 1.0, "C": 1.0, "D": -2.0}),
        1.0,
        "en",
        apart=["D"],
    )
    assert graph is not None
    layout = stage_layout(graph)
    assert layout.form == "drawn" and layout.roomy is not None
    room = layout.roomy.stages[0].width * DRAWING_WIDTH - BOX_PADDING
    placed = {stage.key: stage for stage in layout.roomy.stages}
    node = next(node for node in graph.nodes if node.key == "d")
    assert placed["d"].lines == label_lines(node.label, room, LABEL_SIZE)
    assert " ".join(placed["d"].lines) == node.label


def test_a_separate_label_wider_than_a_chain_of_eight_stages_wraps_to_none() -> None:
    stages = ["A", "B", "C", "D", "E", "F", "G", "H"]
    graph = graph_of_result(
        chain(stages), staged(dict.fromkeys(stages, 1.0)), 1.0, "en", apart=["D"]
    )
    assert graph is not None
    room = (DRAWING_WIDTH - 7 * COLUMN_GAP) / 8 - BOX_PADDING
    node = next(node for node in graph.nodes if node.key == "d")
    lines = label_lines(node.label, room, LABEL_SIZE)
    assert lines is None
    assert text_width("separately)", LABEL_SIZE) > room


def test_a_separate_label_that_no_longer_fits_answers_the_list_and_the_list_holds_it() -> None:
    long_stage = "Electrorrefineríadelcobre"
    stages = ["A", "B", long_stage, "C", "D", "E"]
    graph = graph_of_result(
        chain(stages),
        staged(dict.fromkeys(stages, 1.0)),
        1.0,
        "en",
        apart=[long_stage],
    )
    assert graph is not None
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("listed", "label")
    node = next(node for node in graph.nodes if node.separate)
    assert node.label == f"{long_stage} (reported separately)"


def test_a_graph_with_avoided_products_draws_them_last_after_the_product() -> None:
    split = StageSplit(
        counted=[StagePart(stage="A", score=3.0, fraction=None, processes=[])],
        separate=[StagePart(stage="Avoided products", score=-2.0, fraction=None, processes=[])],
        total=3.0,
        avoided=[avoided_entry("d", "D"), avoided_entry("a", "A")],
        counted_avoided=[],
    )
    graph = stage_graph(avoided_system(), {}, split, "kg CO2-Eq", 1.0, "en")
    assert graph is not None
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None
    held = {stage.key: stage for stage in layout.roomy.stages}
    assert held["avoided_products"].x > held["a"].x
    assert [stage.key for stage in layout.roomy.stages] == ["a", "avoided_products"]


def test_a_stage_d_holding_avoided_products_alone_is_the_avoided_node_and_terminal() -> None:
    split = StageSplit(
        counted=[StagePart(stage="A", score=3.0, fraction=None, processes=[])],
        separate=[StagePart(stage="D", score=-2.0, fraction=None, processes=[])],
        total=3.0,
        avoided=[avoided_entry("d", "D")],
        counted_avoided=[],
    )
    graph = stage_graph(avoided_system(), {}, split, "kg CO2-Eq", 1.0, "en")
    assert graph is not None
    assert [node.key for node in graph.nodes] == ["a", "d"]
    assert graph.avoided == "d"
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None
    assert [stage.key for stage in layout.roomy.stages] == ["a", "d"]


def test_an_empty_separate_holds_the_layout_it_did() -> None:
    plain = stage_layout(copper_graph())
    empty = stage_layout(graph_of_result(copper(), staged(), 1.0, "es", apart=[]))
    assert empty == plain


def test_a_stage_whose_figure_is_wider_than_its_box_is_listed() -> None:
    keys = chained("s", 6)
    printed = {"s2": "123456789,0123"}
    layout = stage_layout(a_graph(keys, chain_arrows(keys), "s5", None, printed))
    assert (layout.form, layout.why) == ("listed", "label")


def copper_graph() -> StageGraph:
    """The copper model read as its seven stages and ten arrows."""
    graph = graph_of_result(copper(), staged(), 1.0, "es")
    assert graph is not None
    return graph


def boxes(drawing: StageDrawing) -> dict[str, PlacedStage]:
    """Each stage's box by its key."""
    return {stage.key: stage for stage in drawing.stages}


def test_the_copper_model_is_drawn_with_electricity_as_its_band() -> None:
    layout = stage_layout(copper_graph())
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None
    assert layout.close is not None
    check_drawing(copper_graph(), layout.roomy)
    check_drawing(copper_graph(), layout.close)
    assert [stage.key for stage in layout.roomy.stages if stage.band] == ["electricity"]
    assert [stage.key for stage in layout.roomy.stages] == [
        "electricity",
        "water",
        "mine",
        "concentration",
        "transport",
        "smelting",
        "refining",
    ]


def test_the_five_chain_stages_stand_on_the_bottom_row_with_the_product_last() -> None:
    [drawing] = [stage_layout(copper_graph()).roomy]
    assert drawing is not None
    held = boxes(drawing)
    bottom = held["refining"].y
    row = sorted(
        (stage for stage in drawing.stages if stage.y == bottom), key=lambda stage: stage.x
    )
    assert [stage.key for stage in row] == [
        "mine",
        "concentration",
        "transport",
        "smelting",
        "refining",
    ]
    assert row[-1].x + row[-1].width == max(stage.x + stage.width for stage in drawing.stages)


def test_water_stands_above_the_chain_half_a_column_aside() -> None:
    layout = stage_layout(copper_graph())
    assert layout.roomy is not None
    held = boxes(layout.roomy)
    water, mine, concentration = held["water"], held["mine"], held["concentration"]
    assert water.y < mine.y
    assert mine.x < water.x < concentration.x


def test_the_copper_graph_is_ten_arrows_between_its_two_boxes_each() -> None:
    layout = stage_layout(copper_graph())
    assert layout.roomy is not None
    graph = copper_graph()
    assert [(arrow.provider, arrow.consumer) for arrow in layout.roomy.arrows] == [
        (arrow.provider, arrow.consumer) for arrow in graph.arrows
    ]
    assert all(len(arrow.points) >= 2 for arrow in layout.roomy.arrows)


def test_the_same_places_are_drawn_roomy_and_closed() -> None:
    layout = stage_layout(copper_graph())
    assert layout.roomy is not None and layout.close is not None
    roomy, close = layout.roomy, layout.close
    assert [(stage.key, stage.x, stage.width) for stage in roomy.stages] == [
        (stage.key, stage.x, stage.width) for stage in close.stages
    ]
    assert all(
        stage.height < other.height for stage, other in zip(close.stages, roomy.stages, strict=True)
    )
    assert close.height < roomy.height


STRESS = [
    "Electricidad de planta",
    "Recepción de pulpa",
    "Formación de lámina",
    "Secado",
    "Moldeo",
    "Acabado",
    "Recogida de recortes",
    "Separación",
    "Desfibrado",
    "Crédito por fibra",
    "Acondicionado",
    "Preparación de agua",
    "Bombeo",
    "Sin etapa",
    "Recuperación de calor",
    "Intercambio térmico",
    "Crédito por calor",
    "Resinas",
    "Dilución",
    "Mezcla",
]
STRESS_ARROWS = [
    (10, 11),
    (12, 13),
    (16, 4),
    (9, 5),
    (8, 9),
    (18, 19),
    (0, 5),
    (0, 10),
    (0, 12),
    (0, 11),
    (0, 13),
    (2, 3),
    (15, 16),
    (19, 4),
    (4, 5),
    (11, 12),
    (1, 2),
    (6, 7),
    (14, 15),
    (17, 18),
    (3, 4),
    (7, 8),
    (13, 5),
]


def stress_graph() -> StageGraph:
    """The twenty stages and twenty-three arrows the stress screen draws."""
    keys = [f"s{index}" for index in range(len(STRESS))]
    labels = dict(zip(keys, STRESS, strict=True))
    arrows = [(keys[provider], keys[consumer]) for provider, consumer in STRESS_ARROWS]
    return a_graph(keys, arrows, keys[5], labels)


def test_the_stress_graph_of_twenty_stages_and_twenty_three_arrows_is_drawn() -> None:
    graph = stress_graph()
    assert len(graph.nodes) == 20
    assert len(graph.arrows) == 23
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None
    assert layout.close is not None
    check_drawing(graph, layout.roomy)
    check_drawing(graph, layout.close)
    assert len(layout.roomy.stages) == 20
    assert len(layout.roomy.arrows) == 23
    assert [stage.key for stage in layout.roomy.stages if stage.band] == ["s0"]


def test_the_stress_graph_keeps_the_product_at_the_bottom_right() -> None:
    layout = stage_layout(stress_graph())
    assert layout.roomy is not None
    held = boxes(layout.roomy)
    product = held["s5"]
    assert product.x == max(stage.x for stage in layout.roomy.stages)
    assert product.y == max(stage.y for stage in layout.roomy.stages)


def test_a_feeder_chain_of_four_stages_leaves_the_product_at_the_bottom_right() -> None:
    keys = ["x1", "x2", "x3", "x4", "a", "b", "c", "d", "p"]
    arrows = [
        ("x1", "x2"),
        ("x2", "x3"),
        ("x3", "x4"),
        ("x4", "p"),
        ("a", "b"),
        ("b", "c"),
        ("c", "d"),
        ("d", "p"),
    ]
    layout = stage_layout(a_graph(keys, arrows, "p"))
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None
    held = boxes(layout.roomy)
    chain = [held[key] for key in ["a", "b", "c", "d", "p"]]
    assert [stage.y for stage in chain] == [chain[0].y] * 5
    assert [stage.x for stage in chain] == sorted(stage.x for stage in chain)
    assert chain[-1].x == max(stage.x for stage in layout.roomy.stages)
    feeders = [held[key] for key in ["x1", "x2", "x3", "x4"]]
    assert {stage.y for stage in feeders} == {feeders[0].y}
    assert feeders[0].y < chain[0].y
    assert [stage.x for stage in feeders] == sorted(stage.x for stage in feeders)


def test_an_arrow_that_finds_no_way_is_listed() -> None:
    keys = ["k0", "k1", "k2", "k3", "k4", "k5", "k6", "k7"]
    arrows = [
        ("k0", "k4"),
        ("k1", "k5"),
        ("k2", "k7"),
        ("k3", "k4"),
        ("k3", "k7"),
        ("k4", "k5"),
        ("k4", "k6"),
        ("k5", "k7"),
        ("k6", "k7"),
    ]
    layout = stage_layout(a_graph(keys, arrows, "k7"))
    assert (layout.form, layout.why) == ("listed", "no_way")


def a_random_graph(rng: np.random.Generator) -> StageGraph:
    """A graph of up to twenty stages, each stage but the product feeding a later one, half of them
    feeding a second too, the last stage the product."""
    count = int(rng.integers(1, 21))
    keys = [f"k{index}" for index in range(count)]
    arrows = set()
    for index in range(count - 1):
        arrows.add((keys[index], keys[int(rng.integers(index + 1, count))]))
        if rng.random() < 0.5:
            arrows.add((keys[index], keys[int(rng.integers(index + 1, count))]))
    ordered = sorted(arrows, key=lambda one: (keys.index(one[0]), keys.index(one[1])))
    return a_graph(keys, ordered, keys[-1])


def inside(point: tuple[float, float], stage: PlacedStage, inset: float) -> bool:
    """Whether a point lies inside a box, a little in from each edge."""
    x, y = point
    return (
        stage.x + inset < x < stage.x + stage.width - inset
        and stage.y + inset < y < stage.y + stage.height - inset
    )


def along(points: Sequence[tuple[float, float]], step: int = 40) -> list[tuple[float, float]]:
    """Points of every segment of a path, each segment walked in this many steps."""
    walked = []
    for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
        assert x1 == pytest.approx(x2) or y1 == pytest.approx(y2)
        for index in range(step + 1):
            walked.append((x1 + (x2 - x1) * index / step, y1 + (y2 - y1) * index / step))
    return walked


def shared_segment(
    left: Sequence[tuple[float, float]], right: Sequence[tuple[float, float]]
) -> bool:
    """Whether two paths run along one segment of positive length, either path running in either
    direction."""
    for (ax, ay), (bx, by) in zip(left, left[1:], strict=False):
        for (cx, cy), (dx, dy) in zip(right, right[1:], strict=False):
            if ax == pytest.approx(bx) and cx == pytest.approx(dx) and ax == pytest.approx(cx):
                low, high = min(ay, by), max(ay, by)
                other_low, other_high = min(cy, dy), max(cy, dy)
                if low < other_high - 1e-9 and other_low < high - 1e-9:
                    return True
            if ay == pytest.approx(by) and cy == pytest.approx(dy) and ay == pytest.approx(cy):
                low, high = min(ax, bx), max(ax, bx)
                other_low, other_high = min(cx, dx), max(cx, dx)
                if low < other_high - 1e-9 and other_low < high - 1e-9:
                    return True
    return False


def on_edge(point: tuple[float, float], stage: PlacedStage) -> bool:
    """Whether a point lies on one of a box's four edges."""
    x, y = point
    left, right = stage.x, stage.x + stage.width
    top, bottom = stage.y, stage.y + stage.height
    along_x = left - 1e-4 <= x <= right + 1e-4
    along_y = top - 0.05 <= y <= bottom + 0.05
    return (along_x and (abs(y - top) <= 0.05 or abs(y - bottom) <= 0.05)) or (
        along_y and (abs(x - left) <= 1e-4 or abs(x - right) <= 1e-4)
    )


def check_drawing(graph: StageGraph, drawing: StageDrawing) -> None:
    """What every drawing holds: each stage's box inside the drawing, no box over another, no
    arrow through the inside of any box, its own two included, no two arrows along one segment,
    and every arrow leaving its provider's edge and ending on its consumer's."""
    held = {stage.key: stage for stage in drawing.stages}
    assert sorted(held) == sorted(node.key for node in graph.nodes)
    inset = 1e-6
    for stage in drawing.stages:
        assert -inset <= stage.x <= 1 + inset
        assert -inset <= stage.y <= drawing.height + inset
        assert 0 < stage.width <= 1
        assert stage.y + stage.height <= drawing.height + inset
    for left, right in itertools.combinations(drawing.stages, 2):
        over = (
            left.x < right.x + right.width - inset
            and right.x < left.x + left.width - inset
            and left.y < right.y + right.height - inset
            and right.y < left.y + left.height - inset
        )
        assert not over, (left.key, right.key)
    for arrow in drawing.arrows:
        walked = along(arrow.points)
        for stage in drawing.stages:
            assert not any(inside(point, stage, inset) for point in walked), (arrow, stage.key)
        assert on_edge(arrow.points[0], held[arrow.provider])
        assert on_edge(arrow.points[-1], held[arrow.consumer])
        (x0, y0), (x1, y1) = arrow.points[-2], arrow.points[-1]
        assert abs(x1 - x0) * DRAWING_WIDTH + abs(y1 - y0) >= 6.0, arrow
    for left, right in itertools.combinations(drawing.arrows, 2):
        assert not shared_segment(left.points, right.points), (left, right)


def test_three_hundred_random_graphs_draw_no_box_over_a_box_and_no_shared_segment() -> None:
    drawn = 0
    for seed in range(300):
        graph = a_random_graph(np.random.default_rng(seed))
        layout = stage_layout(graph)
        assert layout == stage_layout(graph)
        if layout.form == "listed":
            assert layout.why is not None
            assert layout.roomy is None and layout.close is None
            continue
        drawn += 1
        assert layout.why is None
        for drawing in (layout.roomy, layout.close):
            assert drawing is not None
            check_drawing(graph, drawing)
    assert drawn >= 60


def test_a_triangle_of_stages_is_drawn_over_and_under_its_row() -> None:
    keys = ["k0", "k1", "k2"]
    arrows = [("k0", "k1"), ("k0", "k2"), ("k1", "k2")]
    graph = a_graph(keys, arrows, "k2")
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None and layout.close is not None
    check_drawing(graph, layout.roomy)
    check_drawing(graph, layout.close)


def test_a_side_exit_whose_first_run_would_cross_its_own_box_is_routed_another_way() -> None:
    keys = [f"k{index}" for index in range(6)]
    arrows = [
        ("k0", "k3"),
        ("k0", "k4"),
        ("k1", "k4"),
        ("k2", "k3"),
        ("k3", "k5"),
        ("k4", "k5"),
    ]
    graph = a_graph(keys, arrows, "k5")
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None and layout.close is not None
    check_drawing(graph, layout.roomy)
    check_drawing(graph, layout.close)


def test_an_entry_run_whose_ends_stand_reversed_meets_no_other_arrow() -> None:
    keys = [f"k{index}" for index in range(7)]
    arrows = [
        ("k0", "k5"),
        ("k1", "k4"),
        ("k1", "k5"),
        ("k2", "k4"),
        ("k2", "k6"),
        ("k3", "k5"),
        ("k4", "k6"),
        ("k5", "k6"),
    ]
    graph = a_graph(keys, arrows, "k6")
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("drawn", None)
    assert layout.roomy is not None and layout.close is not None
    check_drawing(graph, layout.roomy)
    check_drawing(graph, layout.close)


def test_no_more_than_a_hundredth_of_the_small_graphs_find_no_way() -> None:
    """Over the first six hundred seeded graphs, none of those of two to five stages and at most a
    tenth of those of six to eight answer no way."""
    found: dict[str, list[int]] = {"few": [0, 0], "some": [0, 0]}
    for seed in range(600):
        graph = a_random_graph(np.random.default_rng(seed))
        size = len(graph.nodes)
        held = "few" if 2 <= size <= 5 else "some" if 6 <= size <= 8 else None
        if held is None:
            continue
        found[held][0] += 1
        if stage_layout(graph).why == "no_way":
            found[held][1] += 1
    few, some = found["few"], found["some"]
    assert few[0] > 50 and some[0] > 50
    assert few[1] <= 0.01 * few[0], few
    assert some[1] <= 0.10 * some[0], some


CROWDED_ARROWS = [
    ("k0", "k9"),
    ("k0", "k12"),
    ("k1", "k10"),
    ("k1", "k11"),
    ("k2", "k3"),
    ("k2", "k6"),
    ("k3", "k4"),
    ("k4", "k5"),
    ("k4", "k10"),
    ("k5", "k13"),
    ("k6", "k9"),
    ("k6", "k12"),
    ("k7", "k10"),
    ("k8", "k9"),
    ("k8", "k10"),
    ("k9", "k13"),
    ("k10", "k14"),
    ("k11", "k12"),
    ("k11", "k14"),
    ("k12", "k13"),
    ("k12", "k14"),
    ("k13", "k14"),
]


def test_a_drawing_that_would_lay_two_arrows_on_one_segment_is_listed() -> None:
    graph = a_graph([f"k{index}" for index in range(15)], CROWDED_ARROWS, "k14")
    layout = stage_layout(graph)
    assert (layout.form, layout.why) == ("listed", "no_way")
