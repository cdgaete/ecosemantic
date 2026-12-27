from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from ecosemantic.compute.presentation import GAP_LINES, caption_of
from ecosemantic.compute.reports import HydratedSource
from ecosemantic.compute.stage_inputs import stage_inputs_table
from ecosemantic.compute.stages import StageInput, StagePart, StageProcess, StageSplit
from ecosemantic.compute.words import said
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, ForegroundRef
from ecosemantic.ports.reports import ContributionBlock
from ecosemantic.ports.types import AvoidedPart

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
HASH = "9c1d" + "0" * 60


def source(alias: str = "mix", quantity: float = 1.0, **fields: object) -> HydratedSource:
    held: dict[str, object] = {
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


def supplier(
    ref_id: str,
    name: str,
    part: float,
    total: float,
    location: str | None = "RER",
) -> StageInput:
    return StageInput(
        kind="process",
        ref=BackgroundRef(database="ei", id=ref_id),
        name=name,
        location=location,
        score=part,
        fraction=part / total,
    )


def process(
    code: str,
    name: str,
    score: float,
    total: float,
    direct: float = 0.0,
    inputs: tuple[StageInput, ...] = (),
    location: str | None = "GLO",
) -> StageProcess:
    return StageProcess(
        ref=ForegroundRef(code=code),
        name=name,
        location=location,
        score=score,
        fraction=score / total,
        direct=direct,
        inputs=list(inputs),
    )


def part(stage: str | None, score: float, processes: list[StageProcess], total: float) -> StagePart:
    return StagePart(stage=stage, score=score, fraction=score / total, processes=processes)


def staged(total: float, parts: list[StagePart], method: Method = GWP) -> StageSplit:
    return StageSplit(counted=parts, separate=[], total=total, avoided=[], counted_avoided=[])


def block(**fields: object) -> ContributionBlock:
    held = {
        "id": "inputs",
        "alias": "mix",
        "method_id": GWP.id,
        "by": "process",
        "stage": "Use phase",
    }
    return ContributionBlock(**(held | fields))


def use_phase() -> StageSplit:
    steel = supplier("steel", "Steel", 3.0, 10.5)
    electricity = supplier("electricity", "Electricity", 1.0, 10.5)
    transport = supplier("transport", "Transport", 1.0, 10.5)
    first = process("use-1", "Use one", 6.0, 10.5, direct=2.0, inputs=(steel, electricity))
    second = process(
        "use-2",
        "Use two",
        3.0,
        10.5,
        direct=0.0,
        inputs=(supplier("steel", "Steel", 2.0, 10.5), transport),
    )
    third = process("use-3", "Use three", 1.5, 10.5, direct=1.5, location=None)
    other = process(
        "end-1",
        "Disposal",
        4.0,
        14.5,
        direct=4.0,
        inputs=(supplier("landfill", "Landfill", 4.0, 14.5),),
    )
    return staged(
        14.5,
        [
            part("Use phase", 10.5, [first, second, third], 14.5),
            part("End of life", 4.0, [other], 14.5),
        ],
    )


def test_the_rows_of_a_stage_sum_to_its_part_of_the_split() -> None:
    result = use_phase()
    table = stage_inputs_table(block(), source(), result, GWP, "en")
    assert table.state == "ok"
    assert sum(row.cells[0] for row in table.rows) == pytest.approx(10.5, abs=1e-9)
    assert table.total == 10.5
    assert [row.key for row in table.rows] == [
        "steel",
        "direct_use_1",
        "direct_use_3",
        "electricity",
        "transport",
    ]
    assert all("landfill" not in row.key for row in table.rows)


def test_a_supplier_two_processes_share_is_one_row_that_sums_them() -> None:
    table = stage_inputs_table(block(), source(), use_phase(), GWP, "en")
    steel = [row for row in table.rows if row.key == "steel"]
    assert len(steel) == 1
    assert steel[0].cells == pytest.approx([5.0, 100 * 5.0 / 10.5])
    assert steel[0].label == "Steel [RER]"


def test_the_rows_stand_largest_magnitude_first() -> None:
    inputs = (
        supplier("three", "Three", 3.0, -1.0),
        supplier("minus-five", "Minus five", -5.0, -1.0),
        supplier("one", "One", 1.0, -1.0),
    )
    processes = [process("use", "Use", -1.0, -1.0, inputs=inputs)]
    result = staged(-1.0, [part("Use phase", -1.0, processes, -1.0)])
    table = stage_inputs_table(block(), source(), result, GWP, "en")
    assert [row.key for row in table.rows] == ["minus_five", "three", "one"]


def test_the_cutoff_is_a_share_of_the_stage_score() -> None:
    small = supplier("small", "Small", 0.1, 100.0)
    use = process("use", "Use", 1.0, 100.0, direct=0.9, inputs=(small,))
    other = process("other", "Other", 99.0, 100.0, direct=99.0)
    result = staged(
        100.0,
        [
            part("use", 1.0, [use], 100.0),
            part("other", 99.0, [other], 100.0),
        ],
    )
    table = stage_inputs_table(block(stage="use", cutoff=0.05), source(), result, GWP, "en")
    assert [row.key for row in table.rows] == ["direct_use", "small"]


def test_each_process_with_direct_emissions_has_its_own_row_and_one_without_has_none() -> None:
    table = stage_inputs_table(block(), source(), use_phase(), GWP, "en")
    directs = [
        (row.key, row.label, row.cells[0]) for row in table.rows if row.key.startswith("direct_")
    ]
    assert directs == [
        ("direct_use_1", "Direct emissions, Use one [GLO]", 2.0),
        ("direct_use_3", "Direct emissions, Use three", 1.5),
    ]
    assert all("use_2" not in row.key for row in table.rows)


def test_a_supplier_adding_zero_is_no_row_and_leaves_no_rest() -> None:
    zero = supplier("zero", "Zero", 0.0, 5.0)
    cancel_plus = supplier("cancel", "Cancel", 2.0, 5.0)
    cancel_minus = supplier("cancel", "Cancel", -2.0, 5.0)
    positive = supplier("positive", "Positive", 5.0, 5.0)
    first = process("one", "One", 5.0, 5.0, inputs=(positive, zero, cancel_plus))
    second = process("two", "Two", 0.0, 5.0, inputs=(cancel_minus,))
    result = staged(5.0, [part("Use phase", 5.0, [first, second], 5.0)])
    table = stage_inputs_table(block(top_n=1, cutoff=0.05), source(), result, GWP, "en")
    assert [row.key for row in table.rows] == ["positive"]
    assert all(row.cells[0] != 0 for row in table.rows)


def test_top_n_and_cutoff_fold_into_one_rest_row_and_the_sum_still_holds() -> None:
    inputs = tuple(
        supplier(f"input-{index}", f"Input {index}", score, 12.1)
        for index, score in enumerate((5.0, 4.0, 3.0, 0.4, -0.3), start=1)
    )
    processes = [process("use", "Use", 12.1, 12.1, inputs=inputs)]
    result = staged(12.1, [part("Use phase", 12.1, processes, 12.1)])
    table = stage_inputs_table(block(top_n=1, cutoff=0.05), source(), result, GWP, "en")
    assert [row.key for row in table.rows] == ["input_1", "rest"]
    assert table.rows[1].cells[0] == pytest.approx(7.1)
    assert sum(row.cells[0] for row in table.rows) == pytest.approx(12.1, abs=1e-9)
    assert "2 inputs under the" in table.notes[1]
    assert "2 more inputs reach the" in table.notes[2]
    spanish = stage_inputs_table(block(top_n=1, cutoff=0.05), source(), result, GWP, "es")
    assert "2 entradas bajo el corte" in spanish.notes[1]
    assert "2 entradas más alcanzan" in spanish.notes[2]


def test_a_stage_with_a_credit_withholds_its_shares() -> None:
    credit = supplier("credit", "Credit", -2.0, 4.0)
    use = supplier("use", "Use", 6.0, 4.0)
    processes = [process("use", "Use", 4.0, 4.0, inputs=(use, credit))]
    result = staged(4.0, [part("Use phase", 4.0, processes, 4.0)])
    table = stage_inputs_table(block(), source(), result, GWP, "en")
    assert (table.state, table.causes, table.unprinted) == ("ok", [], ["share"])
    assert table.notes[0] == said("line_stage", "en", stage="Use phase")
    assert table.notes[1] == said("share_unprinted", "en")


def test_a_stage_of_a_negative_total_withholds_its_shares() -> None:
    inputs = (
        supplier("one", "One", -6.0, -4.0),
        supplier("two", "Two", 2.0, -4.0),
    )
    processes = [process("use", "Use", -4.0, -4.0, inputs=inputs)]
    result = staged(-4.0, [part("Use phase", -4.0, processes, -4.0)])
    table = stage_inputs_table(block(), source(), result, GWP, "en")
    assert table.unprinted == ["share"]
    assert table.total == -4.0
    assert sum(row.cells[0] for row in table.rows) == pytest.approx(-4.0, abs=1e-9)


def test_every_row_and_the_total_scale_by_the_sources_quantity() -> None:
    table = stage_inputs_table(block(), source(quantity=3.0), use_phase(), GWP, "en")
    assert table.total == pytest.approx(31.5)
    assert table.rows[0].cells[0] == pytest.approx(15.0)
    assert table.rows[0].cells[1] == pytest.approx(100 * 5.0 / 10.5)
    assert sum(row.cells[0] for row in table.rows) == pytest.approx(31.5, abs=1e-9)


def test_a_stage_the_model_holds_not_answers_stage_missing_naming_its_stages() -> None:
    table = stage_inputs_table(block(stage="Mine"), source(), use_phase(), GWP, "en")
    assert table.state == "unavailable"
    assert table.causes == ["stage_missing"]
    assert table.reason == (
        "the model of mix holds no stage 'Mine'; it holds Use phase, End of life"
    )
    assert GAP_LINES["stage_missing"] == (
        "This figure is not shown: the model holds no stage of that name."
    )
    assert said("gap_stage_missing", "es") == (
        "Esta figura no se muestra: el modelo no tiene una etapa con ese nombre."
    )


def test_an_avoided_part_answers_by_label_or_key_and_names_the_stage_it_holds_alone() -> None:
    heat = supplier("heat", "Heat", -40.0, -40.0)
    credit = process("credit", "Credit", -40.0, -40.0, inputs=(heat,))
    avoided = AvoidedPart(
        taken_by=ForegroundRef(code="credit"),
        taken_by_name="Credit",
        stage="D",
        exchange_id=uuid.uuid4(),
        type="product",
        ref=BackgroundRef(database="ei", id="heat"),
        name="Heat",
        location="RER",
        score=-40.0,
        counted=False,
    )
    result = StageSplit(
        counted=[],
        separate=[part("Avoided products", -40.0, [credit], -40.0)],
        total=-40.0,
        avoided=[avoided],
        counted_avoided=[],
    )
    for named in ("Avoided products", "avoided_products"):
        table = stage_inputs_table(block(stage=named), source(), result, GWP, "en")
        assert table.state == "ok"
        assert sum(row.cells[0] for row in table.rows) == pytest.approx(-40.0)
    held = stage_inputs_table(block(stage="D"), source(), result, GWP, "en")
    assert held.state == "unavailable"
    assert held.reason == (
        "'D' holds avoided products alone, reported separately as 'Avoided products'"
    )


def test_rows_of_one_key_take_distinct_keys() -> None:
    inputs = (
        supplier("steel, low", "First", 3.0, 5.0),
        supplier("steel low", "Second", 2.0, 5.0),
    )
    processes = [process("use", "Use", 5.0, 5.0, inputs=inputs)]
    result = staged(5.0, [part("Use phase", 5.0, processes, 5.0)])
    table = stage_inputs_table(block(), source(), result, GWP, "en")
    assert [row.key for row in table.rows] == ["steel_low", "steel_low_2"]


def test_a_stage_inputs_table_heads_its_share_column_plain() -> None:
    english = stage_inputs_table(block(), source(), use_phase(), GWP, "en")
    spanish = stage_inputs_table(block(), source(), use_phase(), GWP, "es")
    assert english.columns[1].label == "Share"
    assert spanish.columns[1].label == "Aporte"


def test_a_supplier_under_the_negligible_share_is_no_row() -> None:
    inputs = (
        supplier("big", "Big", 1.0, 1.0),
        supplier("tiny", "Tiny", -1e-24, 1.0),
    )
    processes = [process("use", "Use", 1.0, 1.0, inputs=inputs)]
    result = staged(1.0, [part("Use phase", 1.0, processes, 1.0)])
    table = stage_inputs_table(block(cutoff=0.0), source(), result, GWP, "en")
    assert [row.key for row in table.rows] == ["big"]
    assert table.unprinted == []
    assert all(row.printed[1] for row in table.rows)
    assert table.state == "ok"


def test_a_supplier_under_the_negligible_share_leaves_no_row_and_no_rest() -> None:
    total = 1.27 + 0.237
    inputs = (
        supplier("big", "Big", 1.27, total),
        supplier("small", "Small", 0.237, total),
        supplier("tiny", "Tiny", -4.65e-24, total),
    )
    processes = [process("use", "Use", total, total, inputs=inputs)]
    result = staged(total, [part("Use phase", total, processes, total)])
    table = stage_inputs_table(block(cutoff=0.0), source(), result, GWP, "en")
    assert [row.key for row in table.rows] == ["big", "small"]
    assert [row.cells[0] for row in table.rows] == [1.27, 0.237]
    assert table.rows[0].cells[1] == pytest.approx(100 * 1.27 / total)
    assert table.rows[1].cells[1] == pytest.approx(100 * 0.237 / total)


def test_both_languages_word_the_note_caption_and_direct_row() -> None:
    result = use_phase()
    english = stage_inputs_table(block(), source(), result, GWP, "en")
    spanish = stage_inputs_table(block(), source(), result, GWP, "es")
    assert english.notes[0] == (
        "Each row counts a supplier with everything upstream of it, or what a process of Use "
        "phase emits itself; the rows add up to Use phase."
    )
    assert spanish.notes[0] == (
        "Cada fila cuenta un proveedor con todo lo que hay aguas arriba, o lo que un proceso "
        "de Use phase emite por sí mismo; las filas suman Use phase."
    )
    assert spanish.rows[1].label == "Emisiones directas, Use one [GLO]"
    document_block = block()
    assert caption_of(document_block, {"mix": source()}, {GWP.id: GWP}, "en") == (
        "Climate change: fossil, GWP100 of mix, what Use phase takes in"
    )
    assert caption_of(document_block, {"mix": source()}, {GWP.id: GWP}, "es") == (
        "Climate change: fossil, GWP100 de mix, lo que entra en Use phase"
    )


def test_a_stage_with_another_by_is_refused_and_a_blank_stage_is_refused() -> None:
    with pytest.raises(ValidationError, match="a contribution by flow takes no stage"):
        ContributionBlock(id="p", alias="mix", method_id=GWP.id, by="flow", stage="Use phase")
    with pytest.raises(ValidationError, match="holds no character other than space"):
        ContributionBlock(id="p", alias="mix", method_id=GWP.id, by="process", stage="  ")
    assert ContributionBlock(id="p", alias="mix", method_id=GWP.id, by="process").stage is None


def test_the_inputs_of_a_stage_reported_separately_are_shown() -> None:
    steel = supplier("steel", "Steel", 3.0, 4.0)
    use = process("use", "Use", 4.0, 4.0, inputs=(steel,))
    split = StageSplit(
        counted=[part("Other", 1.0, [], 1.0)],
        separate=[part("Use phase", 4.0, [use], 4.0)],
        total=1.0,
        avoided=[],
        counted_avoided=[],
    )
    table = stage_inputs_table(block(), source(), split, GWP, "en")
    assert table.state == "ok"
    assert [row.key for row in table.rows] == ["steel"]
    assert table.total == pytest.approx(4.0)
