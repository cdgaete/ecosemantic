from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from ecosemantic.compute.labels import short_label, stage_key
from ecosemantic.compute.reports import table_values
from ecosemantic.compute.stage_matrix import matrix_table as _matrix_table
from ecosemantic.compute.stages import StagePart, StageSplit
from ecosemantic.compute.words import said
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, ForegroundRef
from ecosemantic.ports.reports import ContributionBlock, StageMatrixBlock
from ecosemantic.ports.types import AvoidedPart
from tests.compute.test_reports import (
    GWP,
    _legacy_split,
    contribution_table,
    source,
    stage_part,
    staged,
)


def matrix_table(
    block: StageMatrixBlock,
    held: object,
    splits: dict[str, object],
    methods: dict[str, Method],
    language: str,
) -> object:
    converted = {
        method_id: value if isinstance(value, StageSplit) else _legacy_split(value, held)
        for method_id, value in splits.items()
    }
    return _matrix_table(block, held, converted, methods, language)


CHAIN = ["A1-A3", "A4", "C1", "C2", "C3", "D", "C4"]
SCORES = [10.0, 2.0, 1.0, 0.5, 0.25, -2.0, 0.75]
TOTAL = sum(SCORES)


def method_of(index: int) -> Method:
    return Method.of(
        (
            FIXTURE_DATABASE.name,
            "IPCC 2021",
            f"category {index}",
            f"indicator {index}",
        ),
        "kg CO2-Eq",
        direction=None,
        caveat=None,
    )


METHODS = [GWP, *(method_of(index) for index in range(1, 6))]
HELD = {method.id: method for method in METHODS}


def result_of(method: Method) -> object:
    parts = [stage_part(stage, score, TOTAL) for stage, score in zip(CHAIN, SCORES, strict=True)]
    return staged(TOTAL, parts, method)


SPLITS = {method.id: result_of(method) for method in METHODS}


def matrix(alias: str = "mix", **fields: object) -> StageMatrixBlock:
    held: dict[str, object] = {
        "id": "matrix",
        "alias": alias,
        "method_ids": [method.id for method in METHODS],
    }
    return StageMatrixBlock(**(held | fields))


def test_each_cell_matches_the_contribution_and_each_row_sums_to_its_total() -> None:
    block = matrix()
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert (table.state, table.causes) == ("ok", [])
    assert [column.key for column in table.columns] == [
        "unit",
        *(stage_key(stage) for stage in CHAIN),
        "total",
    ]
    assert table.columns[-1].label == "Total"
    for method in METHODS:
        row = next(one for one in table.rows if one.key == method.id)
        assert row.unit == method.unit
        contribution = contribution_table(
            ContributionBlock(id=f"c_{method.id}", alias="mix", method_id=method.id, by="stage"),
            source("mix"),
            SPLITS[method.id],
            method,
            "en",
        )
        parts = {one.key: one.cells[0] for one in contribution.rows}
        for index, stage in enumerate(CHAIN, start=1):
            assert abs(row.cells[index] - parts[stage_key(stage)]) <= 1e-9
        assert row.cells[-1] == pytest.approx(sum(row.cells[1:-1]))
        assert row.cells[-1] == pytest.approx(TOTAL)
    assert [row.terms[0] for row in table.rows] == [None] * len(METHODS)
    assert table.rows[0].terms[-1] == f"total:matrix:{GWP.id}"
    assert table.rows[0].terms[1] == f"part:matrix:{GWP.id}:a1_a3"
    values = table_values(block, table, HELD, {"mix": source("mix")})
    assert values[f"total:matrix:{GWP.id}"].unit == GWP.unit
    assert values[f"total:matrix:{GWP.id}"].method_id == GWP.id
    assert values[f"part:matrix:{GWP.id}:a1_a3"].family == f"{FIXTURE_DATABASE.name}, IPCC 2021"


def test_a_stage_reported_separately_declared_last_heads_a_range_total_in_both_languages() -> None:
    order = [*CHAIN[:5], "C4", "D"]
    block = matrix(method_ids=[GWP.id], stages=order)
    table = matrix_table(block, source("mix", apart=["D"]), SPLITS, HELD, "en")
    assert table.columns[-1].key == "d"
    assert table.columns[-1].label == "D (reported separately)"
    assert table.columns[-2].label == "Total, A1-A3 to C4"
    assert table.rows[0].cells[-2] == pytest.approx(TOTAL - SCORES[5])
    spanish = matrix_table(block, source("mix", apart=["D"]), SPLITS, HELD, "es")
    assert spanish.columns[-1].label == "D (informado por separado)"
    assert spanish.columns[-2].label == "Total, A1-A3 a C4"


def test_a_stage_reported_separately_after_the_counted_stages_heads_a_range_total() -> None:
    block = matrix(method_ids=[GWP.id])
    table = matrix_table(block, source("mix", apart=["D"]), SPLITS, HELD, "en")
    assert [column.key for column in table.columns] == [
        "unit",
        *(stage_key(stage) for stage in [*CHAIN[:5], *CHAIN[6:]]),
        "total",
        "d",
    ]
    assert table.columns[-1].label == "D (reported separately)"
    assert table.columns[-2].label == "Total, A1-A3 to C4"
    assert table.rows[0].cells[-2] == pytest.approx(TOTAL - SCORES[5])


def test_a_counted_stage_whose_name_starts_with_a_reported_stage_is_not_separate() -> None:
    result = staged(
        3.0,
        [stage_part("C4 b", 2.0, 3.0), stage_part("C4", 1.0, 3.0)],
        GWP,
    )
    block = matrix(method_ids=[GWP.id], stages=["C4 b", "C4"])
    table = matrix_table(block, source("mix", apart=["C4"]), {GWP.id: result}, {GWP.id: GWP}, "en")
    columns = {column.key: column for column in table.columns}
    assert columns[stage_key("C4 b")].separate is False
    assert columns[stage_key("C4")].separate is True


def test_a_declared_avoided_label_first_reads_counted_stages_then_total_then_itself() -> None:
    split = StageSplit(
        counted=[stage_part("A1-A3", 2.0, 4.0), stage_part("C4", 1.0, 4.0)],
        separate=[stage_part("D", -1.0, 4.0)],
        total=4.0,
        avoided=[avoided_entry("D", -1.0)],
        counted_avoided=[],
    )
    block = matrix(method_ids=[GWP.id], stages=["D", "A1-A3", "C4"])
    held = source("mix", avoided_label="D", separates_avoided=True)
    table = matrix_table(block, held, {GWP.id: split}, {GWP.id: GWP}, "en")
    assert [column.label for column in table.columns] == [
        "Unit",
        "A1-A3",
        "C4",
        "Total, A1-A3 to C4",
        "D (reported separately)",
    ]
    between = matrix(method_ids=[GWP.id], stages=["A1-A3", "D", "C4"])
    table = matrix_table(between, held, {GWP.id: split}, {GWP.id: GWP}, "en")
    assert [column.label for column in table.columns] == [
        "Unit",
        "A1-A3",
        "C4",
        "Total, A1-A3 to C4",
        "D (reported separately)",
    ]


def test_a_total_head_past_sixty_characters_reads_total_and_names_its_stages_in_a_note() -> None:
    names = [f"Very long stage name number {index:02d}" for index in range(20)]
    total = float(len(names))
    result = staged(total, [stage_part(name, 1.0, total) for name in names], GWP)
    block = matrix(method_ids=[GWP.id], stages=names)
    table = matrix_table(
        block, source("mix", apart=[names[-1]]), {GWP.id: result}, {GWP.id: GWP}, "en"
    )
    counted = ", ".join(names[:-1])
    assert table.columns[-2].label == f"Total, {names[0]} to {names[-2]}"
    assert table.columns[-2].short_label == "Total"
    assert table.notes == [f"The total adds {counted}."]
    spanish = matrix_table(
        block, source("mix", apart=[names[-1]]), {GWP.id: result}, {GWP.id: GWP}, "es"
    )
    assert spanish.columns[-2].label == f"Total, {names[0]} a {names[-2]}"
    assert spanish.columns[-2].short_label == "Total"
    assert spanish.notes == [f"El total suma {counted}."]


def test_declared_order_is_kept_in_the_columns() -> None:
    block = matrix(method_ids=[GWP.id], stages=["C4", "A1-A3", "A4"])
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert [column.key for column in table.columns] == ["unit", "c4", "a1_a3", "a4", "total"]


def test_a_misspelt_stage_prints_not_declared_and_the_note_names_the_one_left_out() -> None:
    block = matrix(
        method_ids=[GWP.id],
        stages=["A1-A3", "A4", "C1", "C2", "C3", "D", "A5"],
    )
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert (table.state, table.causes) == ("ok", [])
    missing = table.columns.index(next(one for one in table.columns if one.key == "a5"))
    assert table.rows[0].cells[missing] == "not declared"
    assert table.notes == ["Left out of the table and its total: C4."]
    spanish = matrix_table(block, source("mix"), SPLITS, HELD, "es")
    assert spanish.rows[0].cells[missing] == "no declarado"
    assert spanish.notes == ["Fuera de la tabla y de su total: C4."]


def test_processes_of_no_stage_are_named_and_left_out_of_the_total() -> None:
    parts = [
        *(
            stage_part(stage, score, TOTAL + 1.0)
            for stage, score in zip(CHAIN, SCORES, strict=True)
        ),
        stage_part(None, 1.0, TOTAL + 1.0),
    ]
    split = staged(TOTAL + 1.0, parts, GWP)
    block = matrix(method_ids=[GWP.id])
    table = matrix_table(block, source("mix"), {GWP.id: split}, HELD, "en")
    assert table.rows[0].cells[-1] == pytest.approx(TOTAL)
    assert table.columns[-1].label == "Total, A1-A3 to C4"
    assert table.notes == ["Left out of the table and its total: no stage."]


def test_a_total_of_a_model_holding_processes_of_no_stage_says_what_it_adds() -> None:
    names = [f"Very long stage name number {index:02d}" for index in range(20)]
    total = float(len(names))
    parts = [stage_part(name, 1.0, total + 1.0) for name in names]
    parts.append(stage_part(None, 1.0, total + 1.0))
    result = staged(total + 1.0, parts, GWP)
    block = matrix(method_ids=[GWP.id], stages=names)
    table = matrix_table(block, source("mix"), {GWP.id: result}, {GWP.id: GWP}, "en")
    assert table.columns[-1].label == f"Total, {names[0]} to {names[-1]}"
    assert table.columns[-1].short_label == "Total"
    assert table.notes == [
        f"The total adds {', '.join(names)}.",
        "Left out of the table and its total: no stage.",
    ]


def test_a_quantity_scales_every_figure_and_the_total() -> None:
    block = matrix(method_ids=[GWP.id])
    table = matrix_table(block, source("mix", quantity=3.0), SPLITS, HELD, "en")
    assert table.rows[0].cells[1] == pytest.approx(SCORES[0] * 3.0)
    assert table.rows[0].cells[-1] == pytest.approx(TOTAL * 3.0)


def test_a_missing_method_stands_as_an_empty_row_and_makes_the_table_partial() -> None:
    block = matrix(method_ids=[GWP.id, "m_0000000000"])
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert (table.state, table.causes, table.missing) == (
        "partial",
        ["method_missing"],
        ["m_0000000000"],
    )
    row = next(one for one in table.rows if one.key == "m_0000000000")
    assert row.unit is None
    assert all(cell is None for cell in row.cells)


def test_every_stage_reported_separately_is_a_whole_table_with_no_total_column() -> None:
    block = matrix(method_ids=[GWP.id])
    table = matrix_table(block, source("mix", apart=CHAIN), SPLITS, HELD, "en")
    assert (table.state, table.causes, table.reason) == ("ok", [], None)
    assert table.notes == [said("matrix_all_separate", "en")]
    assert [column.key for column in table.columns] == [
        "unit",
        *(stage_key(stage) for stage in CHAIN),
    ]
    assert all(column.label.endswith(" (reported separately)") for column in table.columns[1:])
    assert table.rows[0].cells[1:] == pytest.approx(SCORES)
    spanish = matrix_table(block, source("mix", apart=CHAIN), SPLITS, HELD, "es")
    assert spanish.notes == [said("matrix_all_separate", "es")]


def test_one_stage_shown_names_it_in_the_total_and_lists_the_rest_left_out() -> None:
    block = matrix(method_ids=[GWP.id], stages=["A1-A3"])
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert table.columns[-1].label == "Total of A1-A3"
    assert table.rows[0].cells[-1] == pytest.approx(SCORES[0])
    assert table.notes == ["Left out of the table and its total: A4, C1, C2, C3, D, C4."]


def test_a_block_asking_for_no_total_draws_no_total_column() -> None:
    block = matrix(method_ids=[GWP.id], total=False)
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert [column.key for column in table.columns][-1] == "c4"
    assert len(table.rows[0].cells) == len(table.columns)
    assert table.state == "ok"


def test_a_label_of_the_block_wins_over_the_category_s_short_label() -> None:
    other = METHODS[1]
    block = matrix(labels={GWP.id: "Carbon"})
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    labels = {row.key: row.label for row in table.rows}
    assert labels[GWP.id] == "Carbon"
    assert labels[other.id] == short_label(other)


def test_two_stages_naming_one_key_are_told_apart_in_the_columns() -> None:
    parts = [stage_part("Use phase", 3.0, 5.0), stage_part("use-phase", 2.0, 5.0)]
    split = staged(5.0, parts, GWP)
    block = matrix(method_ids=[GWP.id], stages=["Use phase", "use-phase"])
    table = matrix_table(block, source("mix"), {GWP.id: split}, HELD, "en")
    assert [column.key for column in table.columns] == ["unit", "use_phase", "use_phase_2", "total"]
    assert table.rows[0].cells[1:3] == pytest.approx([3.0, 2.0])


def test_stage_keys_follow_the_whole_model_chain_not_the_columns() -> None:
    total = 6.0
    result = staged(
        total,
        [
            stage_part("Use A", 1.0, total),
            stage_part("Use-A", 2.0, total),
            stage_part("C4", 3.0, total),
        ],
        GWP,
    )
    left_out = matrix(method_ids=[GWP.id], stages=["Use-A", "C4"])
    table = matrix_table(left_out, source("mix"), {GWP.id: result}, HELD, "en")
    assert [column.key for column in table.columns] == ["unit", "use_a_2", "c4", "total"]
    reversed_order = matrix(method_ids=[GWP.id], stages=["C4", "Use-A", "Use A"])
    table = matrix_table(reversed_order, source("mix"), {GWP.id: result}, HELD, "en")
    assert [column.key for column in table.columns] == [
        "unit",
        "c4",
        "use_a_2",
        "use_a",
        "total",
    ]


def test_a_stage_named_like_a_matrix_column_takes_a_distinct_key() -> None:
    total = 3.0
    result = staged(
        total,
        [stage_part("Total", 1.0, total), stage_part("Unit", 2.0, total)],
        GWP,
    )
    block = matrix(method_ids=[GWP.id], stages=["Total", "Unit"])
    table = matrix_table(block, source("mix"), {GWP.id: result}, HELD, "en")
    assert [column.key for column in table.columns] == ["unit", "total_2", "unit_2", "total"]
    assert table.rows[0].terms == [
        None,
        f"part:matrix:{GWP.id}:total_2",
        f"part:matrix:{GWP.id}:unit_2",
        f"total:matrix:{GWP.id}",
    ]


def test_a_model_stating_no_stage_answers_no_stages() -> None:
    split = staged(1.0, [stage_part(None, 1.0, 1.0)], GWP)
    block = matrix(method_ids=[GWP.id])
    table = matrix_table(block, source("mix"), {GWP.id: split}, HELD, "en")
    assert (table.state, table.causes) == ("unavailable", ["no_stages"])


@pytest.mark.parametrize(
    "fields",
    [
        {"method_ids": []},
        {"method_ids": [""]},
        {"method_ids": [GWP.id, GWP.id]},
        {"stages": []},
        {"stages": ["A", "A"]},
        {"stages": [" "]},
        {"labels": {"m_other": "Other"}},
        {"labels": {GWP.id: " "}},
    ],
)
def test_a_stage_matrix_refuses_what_is_wrong_naming_it(fields: dict[str, object]) -> None:
    held: dict[str, object] = {"id": "matrix", "alias": "mix", "method_ids": [GWP.id]}
    with pytest.raises(ValidationError):
        StageMatrixBlock(**(held | fields))


def test_a_stage_matrix_is_drawn_at_full_width_only() -> None:
    with pytest.raises(ValidationError, match="a results table is drawn at full width"):
        matrix(width="half")


def test_a_total_of_stages_left_out_of_the_table_names_each_stage() -> None:
    block = matrix(method_ids=[GWP.id], stages=["A1-A3", "C4"])
    english = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert english.columns[-1].label == "Total of A1-A3, C4"
    spanish = matrix_table(block, source("mix"), SPLITS, HELD, "es")
    assert spanish.columns[-1].label == "Total de A1-A3, C4"


def test_a_text_cell_keeps_the_table_ok_while_a_declared_stage_is_absent() -> None:
    block = matrix(method_ids=[GWP.id], stages=["A1-A3", "A5"])
    table = matrix_table(block, source("mix"), SPLITS, HELD, "en")
    assert table.state == "ok"
    assert table.rows[0].cells[2] == said("not_declared", "en")


def test_a_matrix_shows_a_stage_reported_separately_and_the_avoided_products_beside_the_total() -> (
    None
):
    split = StageSplit(
        counted=[stage_part("A", 6.0, 6.0)],
        separate=[
            stage_part("D", -1.0, 6.0),
            StagePart(stage="Avoided products", score=-1.0, fraction=-1.0 / 6.0, processes=[]),
        ],
        total=6.0,
        avoided=[],
        counted_avoided=[],
    )
    held = source(
        "mix",
        stages_out=["D"],
        avoided_label="Avoided products",
        separates_avoided=True,
    )
    for declared in (None, ["A", "D", "Avoided products"]):
        block = matrix(method_ids=[GWP.id], **({} if declared is None else {"stages": declared}))
        table = matrix_table(block, held, {GWP.id: split}, {GWP.id: GWP}, "en")
        assert [column.key for column in table.columns] == [
            "unit",
            "a",
            "total",
            "d",
            "avoided_products",
        ]
        assert table.rows[0].cells[1:] == pytest.approx([6.0, 6.0, -1.0, -1.0])
        assert table.notes == []


def test_a_matrix_total_is_the_split_total_only_where_every_counted_part_is_shown() -> None:
    split = StageSplit(
        counted=[stage_part("A", 6.0, 8.0), stage_part("B", 2.0, 8.0)],
        separate=[stage_part("D", -1.0, 8.0)],
        total=8.0,
        avoided=[],
        counted_avoided=[],
    )
    held = source("mix", stages_out=["D"])
    partial = matrix(method_ids=[GWP.id], stages=["A", "D"])
    table = matrix_table(partial, held, {GWP.id: split}, {GWP.id: GWP}, "en")
    assert table.rows[0].cells[-2] == pytest.approx(6.0)
    whole = matrix(method_ids=[GWP.id], stages=["A", "B", "D"])
    table = matrix_table(whole, held, {GWP.id: split}, {GWP.id: GWP}, "en")
    assert table.rows[0].cells[-2] == pytest.approx(8.0)


def test_a_matrix_total_reads_the_split_s_own_total_where_every_counted_part_is_shown() -> None:
    split = StageSplit(
        counted=[stage_part("A", 6.0, 10.0), stage_part("B", 2.0, 10.0)],
        separate=[stage_part("D", -1.0, 10.0)],
        total=10.0,
        avoided=[],
        counted_avoided=[],
    )
    block = matrix(method_ids=[GWP.id], stages=["A", "B", "D"])
    table = matrix_table(
        block, source("mix", stages_out=["D"]), {GWP.id: split}, {GWP.id: GWP}, "en"
    )
    assert table.rows[0].cells[-2] == pytest.approx(10.0)


def avoided_entry(stage: str, score: float = -1.0) -> AvoidedPart:
    return AvoidedPart(
        taken_by=ForegroundRef(code="widget"),
        taken_by_name="widget",
        stage=stage,
        exchange_id=uuid.uuid4(),
        type="product",
        ref=BackgroundRef(database=FIXTURE_DATABASE.name, id="steel"),
        name="steel, avoided",
        location="GLO",
        score=score,
        counted=False,
    )


def test_a_matrix_orders_counted_stages_total_then_the_shown_parts_beside_it() -> None:
    split = StageSplit(
        counted=[stage_part("A", 6.0, 6.0)],
        separate=[
            stage_part("D", -1.0, 6.0),
            StagePart(stage="Avoided products", score=-1.5, fraction=None, processes=[]),
        ],
        total=6.0,
        avoided=[avoided_entry("Avoided products", -1.5)],
        counted_avoided=[],
    )
    held = source(
        "mix",
        stages_out=["D"],
        avoided_label="Avoided products",
        separates_avoided=True,
    )
    block = matrix(method_ids=[GWP.id], stages=["D", "Avoided products", "A"])
    table = matrix_table(block, held, {GWP.id: split}, {GWP.id: GWP}, "en")
    assert [column.key for column in table.columns] == [
        "unit",
        "a",
        "total",
        "d",
        "avoided_products",
    ]
    assert [column.label for column in table.columns] == [
        "Unit",
        "A",
        "Total of A",
        "D (reported separately)",
        "Avoided products (reported separately)",
    ]
    assert table.rows[0].cells[1:] == pytest.approx([6.0, 6.0, -1.0, -1.5])


@pytest.mark.parametrize(
    ("language", "declared", "label"),
    [
        ("en", "avoided_products", "Avoided products"),
        ("es", "avoided_products", "Productos evitados"),
        ("en", "Productos evitados", "Avoided products"),
        ("es", "Avoided products", "Productos evitados"),
    ],
)
def test_a_matrix_column_declared_by_the_avoided_products_key_or_word_is_the_label_s_column(
    language: str, declared: str, label: str
) -> None:
    split = StageSplit(
        counted=[stage_part("A", 6.0, 6.0)],
        separate=[StagePart(stage=label, score=-1.5, fraction=None, processes=[])],
        total=6.0,
        avoided=[avoided_entry(label, -1.5)],
        counted_avoided=[],
    )
    held = source(
        "mix",
        stages_out=[],
        avoided_label=label,
        separates_avoided=True,
    )
    block = matrix(method_ids=[GWP.id], stages=["A", declared])
    table = matrix_table(block, held, {GWP.id: split}, {GWP.id: GWP}, language)
    assert [column.key for column in table.columns] == ["unit", "a", "total", "avoided_products"]
    assert table.notes == []


def test_a_matrix_declaring_no_avoided_column_names_it_as_left_out() -> None:
    split = StageSplit(
        counted=[stage_part("A", 6.0, 6.0)],
        separate=[StagePart(stage="Avoided products", score=-1.5, fraction=None, processes=[])],
        total=6.0,
        avoided=[avoided_entry("Avoided products", -1.5)],
        counted_avoided=[],
    )
    held = source(
        "mix",
        stages_out=[],
        avoided_label="Avoided products",
        separates_avoided=True,
    )
    block = matrix(method_ids=[GWP.id], stages=["A"])
    table = matrix_table(block, held, {GWP.id: split}, {GWP.id: GWP}, "en")
    assert [column.key for column in table.columns] == ["unit", "a", "total"]
    assert table.notes == ["Left out of the table and its total: Avoided products."]


def test_a_matrix_cites_the_avoided_products_column_by_its_key_and_by_the_label_s_slug() -> None:
    for label, key in (("Avoided products", "avoided_products"), ("D", "d")):
        split = StageSplit(
            counted=[stage_part("A", 6.0, 6.0)],
            separate=[StagePart(stage=label, score=-1.5, fraction=None, processes=[])],
            total=6.0,
            avoided=[avoided_entry(label, -1.5)],
            counted_avoided=[],
        )
        held = source("mix", avoided_label=label, separates_avoided=True)
        block = matrix(method_ids=[GWP.id], stages=["A", label])
        table = matrix_table(block, held, {GWP.id: split}, {GWP.id: GWP}, "en")
        values = table_values(block, table, HELD, {"mix": held})
        term = f"part:matrix:{GWP.id}:{key}"
        assert values[term].value == pytest.approx(-1.5)
