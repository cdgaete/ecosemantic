from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from ecosemantic.compute.headline import headline_of as _headline_of
from ecosemantic.compute.presentation import GAP_LINES
from ecosemantic.compute.reports import HydratedHeadline, HydratedSource, PrintedFact
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stages import StagePart, StageProcess, StageSplit
from ecosemantic.compute.words import printed_amount, rendered
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, DemandItem, ForegroundRef
from ecosemantic.ports.reports import KeyResultBlock, Language, ResultFact
from ecosemantic.ports.types import AvoidedPart, Score
from tests.compute.test_reports import GWP, _legacy_split, source, stage_part, staged

DECLARED = "un kilogramo de cátodo de cobre Grado A en la puerta de la refinería"
NUMBER = 4.466684873780768
FAMILY = "IPCC 2021 (ISO 14067)"
TOTAL = Method.of(
    ("fixture", FAMILY, f"{FAMILY} - Total", "total"),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)


def block(**fields: object) -> KeyResultBlock:
    held: dict[str, object] = {"id": "headline", "alias": "base", "method_id": GWP.id}
    return KeyResultBlock(**(held | fields))


def demand(amount: float = 1.0) -> list[DemandItem]:
    return [DemandItem(ref=ForegroundRef(code="refining"), amount=amount)]


def scored(value: float = NUMBER) -> Score:
    return Score(value=value, unit=GWP.unit, method_id=GWP.id)


def split_for(value: float = NUMBER) -> ContributionResult:
    return staged(value, [stage_part("A", value, value)])


def headline_of(
    block: KeyResultBlock,
    source: HydratedSource,
    items: list[DemandItem],
    score: Score | None,
    method: Method | None,
    language: Language,
    split: ContributionResult | StageSplit | None,
) -> HydratedHeadline:
    if isinstance(split, ContributionResult):
        split = _legacy_split(split, source)
    return _headline_of(block, source, items, score, method, language, split)


def test_a_headline_prints_its_number_at_the_digits_it_states() -> None:
    result = headline_of(block(), source("base"), demand(), scored(), GWP, "es", split_for())
    assert (result.form, result.kind, result.id) == ("headline", "key_result", "headline")
    assert result.value == pytest.approx(NUMBER)
    assert result.unit == "kg CO2-Eq"
    assert result.printed == "4,467"
    assert (result.state, result.causes, result.reason) == ("ok", [], None)


def test_a_headline_prints_its_number_at_another_digit_count() -> None:
    result = headline_of(
        block(digits=1), source("base"), demand(), scored(), GWP, "en", split_for()
    )
    assert result.printed == "4"


def test_a_headline_states_what_its_result_is_per_in_the_words_of_the_key_it_names() -> None:
    held = source("base", metadata={"declared_unit": DECLARED})
    result = headline_of(
        block(per="declared_unit"), held, demand(), scored(), GWP, "es", split_for()
    )
    assert result.per == f"por {DECLARED}"
    assert result.state == "ok"
    english = headline_of(
        block(per="declared_unit"), held, demand(), scored(), GWP, "en", split_for()
    )
    assert english.per == f"per {DECLARED}"


def test_a_source_of_three_times_the_quantity_prints_the_multiple_and_scales_the_value() -> None:
    held = source("base", quantity=3.0, metadata={"declared_unit": DECLARED})
    result = headline_of(
        block(per="declared_unit"), held, demand(), scored(), GWP, "es", split_for()
    )
    assert result.per == f"por 3 × {DECLARED}"
    assert result.value == pytest.approx(3 * NUMBER)
    assert result.printed == "13,40"


def test_a_headline_naming_no_key_words_the_per_line_from_the_demand() -> None:
    held = source("base", unit="kilogram", reference_product="copper cathode, Grade A")
    result = headline_of(block(), held, demand(), scored(), GWP, "es", split_for())
    assert result.per == "por 1 kilogram copper cathode, Grade A"
    english = headline_of(block(), held, demand(), scored(), GWP, "en", split_for())
    assert english.per == "per 1 kilogram copper cathode, Grade A"


def test_the_demand_of_two_units_words_the_per_line_without_a_multiple() -> None:
    held = source("base", quantity=2.0, unit="kilogram", reference_product="copper cathode")
    result = headline_of(block(), held, demand(1.5), scored(), GWP, "en", split_for())
    assert result.per == f"per {printed_amount(3.0, 'en')} kilogram copper cathode"


def test_a_headline_scales_by_quantity_and_words_its_per_line_from_quantity_and_unit() -> None:
    held = source("base", quantity=2.0, unit="kg", reference_product="widget")
    result = headline_of(block(), held, demand(), scored(), GWP, "en", split_for())
    assert result.value == pytest.approx(2.0 * NUMBER)
    assert result.per == "per 2 kg widget"


def test_a_headline_scales_reported_stages_by_quantity_and_keeps_their_amounts() -> None:
    split = staged(
        2.0, [stage_part("A", 3.0, 2.0), stage_part("B", 1.0, 2.0), stage_part("D", -2.0, 2.0)]
    )
    held = source("base", apart=["D"], quantity=0.5, unit="kg")
    result = headline_of(block(digits=3), held, demand(), scored(4.25), GWP, "en", split)
    assert result.value == pytest.approx(2.125)
    assert result.separate == f"Reported separately: D (\u22121.00 {GWP.unit})."
    assert result.per == "per 0.5 kg widget"


def test_a_key_the_source_lacks_makes_the_block_partial_and_names_it() -> None:
    result = headline_of(
        block(per="declared_unit"), source("base"), demand(), scored(), GWP, "en", split_for()
    )
    assert (result.state, result.causes) == ("partial", ["metadata_missing"])
    assert "declared_unit" in (result.reason or "")
    assert result.printed == "4.467"
    assert result.per == ""


def test_a_key_whose_value_is_no_text_and_no_number_makes_the_block_partial() -> None:
    held = source("base", metadata={"declared_unit": ["a", "b"]})
    result = headline_of(
        block(per="declared_unit"), held, demand(), scored(), GWP, "en", split_for()
    )
    assert (result.state, result.causes) == ("partial", ["metadata_missing"])
    assert "declared_unit" in (result.reason or "")


def test_a_key_stating_a_number_words_the_per_line_with_it() -> None:
    held = source("base", metadata={"year": 2024})
    result = headline_of(block(per="year"), held, demand(), scored(), GWP, "en", split_for())
    assert (result.per, result.state) == ("per 2024", "ok")


@pytest.mark.parametrize(
    ("value", "english", "spanish"),
    [
        (1.5, "1.5", "1,5"),
        (2024, "2024", "2024"),
        (2018, "2018", "2018"),
        (12345, "12345", "12345"),
        (0.5, "0.5", "0,5"),
        (481.6, "481.6", "481,6"),
        (-0.25, "\u22120.25", "\u22120,25"),
        (1e-9, "1e\u221209", "1e\u221209"),
    ],
)
def test_a_number_a_source_states_prints_in_full_whatever_digits_the_block_states(
    value: int | float, english: str, spanish: str
) -> None:
    held = source("base", metadata={"year": value})
    for language, printed in (("en", english), ("es", spanish)):
        per = headline_of(
            block(digits=1, per="year"), held, demand(), scored(), GWP, language, split_for()
        )
        assert per.per == f"{'per' if language == 'en' else 'por'} {printed}"
        facts = headline_of(
            block(digits=1, facts=[ResultFact(label="Year", key="year")]),
            held,
            demand(),
            scored(),
            GWP,
            language,
            split_for(),
        )
        assert facts.facts == [PrintedFact(label="Year", value=printed)]


def test_each_fact_prints_its_label_and_the_words_of_its_key() -> None:
    held = source("base", metadata={"system_boundary": "cradle to gate", "year": 2024})
    facts = [
        ResultFact(label="Límite del sistema", key="system_boundary"),
        ResultFact(label="Año", key="year"),
    ]
    result = headline_of(block(facts=facts), held, demand(), scored(), GWP, "es", split_for())
    assert result.facts == [
        PrintedFact(label="Límite del sistema", value="cradle to gate"),
        PrintedFact(label="Año", value="2024"),
    ]
    assert result.state == "ok"


def test_a_fact_key_the_source_lacks_makes_the_block_partial_and_names_it() -> None:
    facts = [ResultFact(label="Límite del sistema", key="system_boundary")]
    result = headline_of(
        block(facts=facts), source("base"), demand(), scored(), GWP, "es", split_for()
    )
    assert (result.state, result.causes) == ("partial", ["metadata_missing"])
    assert "system_boundary" in (result.reason or "")
    assert result.facts == []


def test_a_headline_holds_at_most_three_facts() -> None:
    facts = [ResultFact(label=f"Fact {index}", key=f"key_{index}") for index in range(4)]
    with pytest.raises(ValidationError, match="at most 3 items"):
        block(facts=facts)


def test_a_headline_names_no_key_twice() -> None:
    facts = [
        ResultFact(label="One", key="system_boundary"),
        ResultFact(label="Two", key="system_boundary"),
    ]
    with pytest.raises(ValidationError, match="names system_boundary twice"):
        block(facts=facts)


def test_a_headline_names_a_fact_by_a_label_it_speaks() -> None:
    with pytest.raises(ValidationError, match="holds no character other than space"):
        ResultFact(label="  ", key="system_boundary")


def test_a_source_of_another_build_answers_unavailable_naming_that_cause() -> None:
    held = source("base", state="other_build", reason="Alpha names another build")
    result = headline_of(block(), held, demand(), scored(), GWP, "en", split_for())
    assert (result.state, result.causes) == ("unavailable", ["source_unread"])
    assert (result.value, result.unit, result.printed) == (None, None, "")
    assert result.reason == "base is other_build: Alpha names another build"


def test_a_method_the_database_holds_not_answers_unavailable() -> None:
    result = headline_of(block(), source("base"), demand(), scored(), None, "en", split_for())
    assert (result.state, result.causes) == ("unavailable", ["method_missing"])
    assert GWP.id in (result.reason or "")


def test_a_score_the_engine_answers_not_answers_unavailable() -> None:
    result = headline_of(block(), source("base"), demand(), None, GWP, "en", None)
    assert (result.state, result.causes) == ("unavailable", ["score_missing"])
    assert result.printed == ""


def test_the_case_of_a_headline_is_the_label_its_source_is_named_by() -> None:
    held = source("base", label="Caso base: red SEN 2024")
    result = headline_of(block(), held, demand(), scored(), GWP, "es", split_for())
    assert result.case == "Caso base: red SEN 2024"


def test_a_source_read_as_a_variant_is_named_by_its_label_not_by_the_variant() -> None:
    held = source("base", variant="case_2024", label="Red SEN 2024")
    assert (
        headline_of(block(), held, demand(), scored(), GWP, "en", split_for()).case
        == "Red SEN 2024"
    )


def test_a_per_line_of_no_key_names_the_one_item_of_the_demand() -> None:
    held = source("base", unit="kilogram", reference_product="copper cathode")
    with pytest.raises(Invalid, match="the demand of base holds 0 items"):
        headline_of(block(), held, [], scored(), GWP, "en", split_for())
    with pytest.raises(Invalid, match="the demand of base holds 2 items"):
        headline_of(block(), held, demand() + demand(2.0), scored(), GWP, "en", split_for())


def test_a_per_line_naming_a_key_reads_no_demand() -> None:
    held = source("base", metadata={"declared_unit": DECLARED})
    result = headline_of(block(per="declared_unit"), held, [], scored(), GWP, "es", split_for())
    assert result.per == f"por {DECLARED}"


def test_the_method_line_names_the_family_and_the_category() -> None:
    result = headline_of(block(), source("base"), demand(), scored(), GWP, "en", split_for())
    assert result.method == "IPCC 2021: Climate change: fossil, GWP100"


def test_the_method_line_of_a_label_starting_with_its_family_names_the_label_alone() -> None:
    result = headline_of(
        block(method_id=TOTAL.id),
        source("base"),
        demand(),
        Score(value=NUMBER, unit=TOTAL.unit, method_id=TOTAL.id),
        TOTAL,
        "en",
        split_for(),
    )
    assert result.method == f"{FAMILY} - Total"


def test_a_headline_that_is_ok_names_no_cause() -> None:
    with pytest.raises(ValidationError, match="headline 'h' is ok and names the causes"):
        HydratedHeadline(
            kind="key_result",
            id="h",
            title="",
            state="ok",
            causes=["metadata_missing"],
        )


def test_a_headline_that_is_not_ok_names_a_cause() -> None:
    with pytest.raises(ValidationError, match="headline 'h' is partial and names no cause"):
        HydratedHeadline(kind="key_result", id="h", title="", state="partial")


def test_the_reader_s_line_of_a_missing_key_states_it() -> None:
    assert GAP_LINES["metadata_missing"] == (
        "This figure names a metadata key its source does not state."
    )


def test_a_headline_with_a_stage_reported_separately_answers_the_counted_total_and_notes_it() -> (
    None
):
    split = staged(
        2.0, [stage_part("A", 3.0, 2.0), stage_part("B", 1.0, 2.0), stage_part("D", -2.0, 2.0)]
    )
    result = headline_of(
        block(digits=3),
        source("base", apart=["D"]),
        demand(),
        scored(4.25),
        GWP,
        "en",
        split,
    )
    assert (result.state, result.causes) == ("ok", [])
    assert result.value == 4.25
    assert result.printed == "4.25"
    assert result.separate == f"Reported separately: D (\u22122.00 {GWP.unit})."


def test_a_headline_with_no_stage_reported_separately_answers_the_score_it_reads() -> None:
    split = staged(99.0, [stage_part("A", 99.0, 99.0)])
    result = headline_of(block(), source("base"), demand(), scored(4.25), GWP, "en", split)
    assert result.value == 4.25
    assert result.separate == ""


def test_a_headline_naming_stages_reported_separately_without_a_split_raises() -> None:
    with pytest.raises(Invalid, match="reads no stage split"):
        headline_of(block(), source("base", apart=["D"]), demand(), scored(2.0), GWP, "en", None)


def test_a_headline_with_a_score_and_no_split_raises_without_a_stage_reported_separately() -> None:
    with pytest.raises(Invalid, match="reads no stage split"):
        headline_of(block(), source("base", apart=[]), demand(), scored(2.0), GWP, "en", None)


def taken_part(stage: str | None, process: str, score: float, others: float = 0.0) -> StagePart:
    """One stage whose part holds this process and others whose own parts make up the rest."""
    processes = [
        StageProcess(
            ref=ForegroundRef(code=process.replace(" ", "_")),
            name=process,
            location="GLO",
            score=score,
            fraction=None,
            direct=score,
            inputs=[],
        )
    ]
    if others != 0.0:
        processes.append(
            StageProcess(
                ref=ForegroundRef(code="rest"),
                name="rest",
                location="GLO",
                score=others,
                fraction=None,
                direct=others,
                inputs=[],
            )
        )
    return StagePart(stage=stage, score=score + others, fraction=None, processes=processes)


def test_a_headline_states_each_part_below_zero_in_both_languages() -> None:
    split = staged(
        -65.4,
        [
            stage_part("A1-A3", 98.3, 98.3),
            stage_part("D", -163.7, -163.7),
        ],
    )
    held = source("base", apart=[])
    english = headline_of(block(), held, demand(), scored(-65.4), GWP, "en", split)
    spanish = headline_of(block(), held, demand(), scored(-65.4), GWP, "es", split)
    assert english.taken == ("This total counts amounts below zero: D (\u2212163.7 kg CO2-Eq).")
    assert spanish.taken == ("Este total cuenta cantidades negativas: D (\u2212163,7 kg CO2-Eq).")


def test_a_headline_names_a_credit_inside_a_positive_stage_by_its_process() -> None:
    split = staged(
        100.0,
        [taken_part("A1-A3", "removal of biogenic carbon", -20.0, 120.0)],
    )
    result = headline_of(
        block(), source("base", apart=[]), demand(), scored(100.0), GWP, "en", split
    )
    assert result.taken == (
        "This total counts amounts below zero: removal of biogenic carbon (\u221220.00 kg CO2-Eq)."
    )


def test_a_headline_names_a_credit_in_a_model_of_no_stage_by_its_process() -> None:
    split = staged(5.0, [taken_part(None, "frame production", -2.5, 7.5)])
    result = headline_of(block(), source("base", apart=[]), demand(), scored(5.0), GWP, "en", split)
    assert result.taken == (
        "This total counts amounts below zero: frame production (\u22122.500 kg CO2-Eq)."
    )


def test_a_headline_counts_the_rest_past_four_below_zero() -> None:
    split = staged(
        -1371.0,
        [
            stage_part("A", -1234.0, -1371.0),
            stage_part("B", -123.4, -1371.0),
            stage_part("C", -12.34, -1371.0),
            stage_part("D", -1.234, -1371.0),
            stage_part("E", -0.1234, -1371.0),
        ],
    )
    result = headline_of(
        block(), source("base", apart=[]), demand(), scored(-1371.0), GWP, "en", split
    )
    assert result.taken == (
        "This total counts amounts below zero: A (\u22121234 kg CO2-Eq), "
        "B (\u2212123.4 kg CO2-Eq), C (\u221212.34 kg CO2-Eq), "
        "D (\u22121.234 kg CO2-Eq), and 1 more."
    )


def test_a_headline_counts_no_credit_when_none_is_below_zero() -> None:
    split = staged(98.3, [stage_part("A1-A3", 98.3, 98.3)])
    result = headline_of(
        block(), source("base", apart=[]), demand(), scored(98.3), GWP, "en", split
    )
    assert result.taken == ""


def test_a_headline_leaves_a_stage_reported_separately_out_of_its_credit_line() -> None:
    split = staged(
        -65.4,
        [
            stage_part("A1-A3", 98.3, 98.3),
            stage_part("D", -163.7, -163.7),
        ],
    )
    result = headline_of(
        block(), source("base", apart=["D"]), demand(), scored(98.3), GWP, "en", split
    )
    assert result.taken == ""
    assert result.separate == f"Reported separately: D (\u2212163.7 {GWP.unit})."


def test_a_headline_scales_each_credit_by_the_source_quantity() -> None:
    split = staged(
        -2.0,
        [stage_part("A", 3.0, 1.0), stage_part("D", -2.0, -2.0)],
    )
    result = headline_of(
        block(digits=3),
        source("base", apart=[], quantity=0.5),
        demand(),
        scored(-1.0),
        GWP,
        "en",
        split,
    )
    assert result.taken == ("This total counts amounts below zero: D (\u22121.00 kg CO2-Eq).")


def test_a_headline_names_counted_avoided_products_as_substitution_credits() -> None:
    split = StageSplit(
        counted=[stage_part("A1-A3", 98.33, 98.33), stage_part("C4", -163.66, 98.33)],
        separate=[],
        total=-65.33,
        avoided=[],
        counted_avoided=[avoided_part("C4", "C4-process", "heat from natural gas", -163.66)],
    )
    for language, expected in (
        ("en", "This total counts substitution credits: C4 (\u2212163.7 kg CO2-Eq)."),
        ("es", "Este total cuenta créditos por sustitución: C4 (\u2212163,7 kg CO2-Eq)."),
    ):
        result = headline_of(
            block(),
            source("base", apart=[], counts_avoided=True),
            demand(),
            scored(-65.33),
            GWP,
            language,
            split,
        )
        assert result.taken == expected


def avoided_part(stage: str | None, process: str, name: str, score: float) -> AvoidedPart:
    """One counted avoided product taken by this process at this stage."""
    return AvoidedPart(
        taken_by=ForegroundRef(code=process.replace(" ", "_")),
        taken_by_name=process,
        stage=stage,
        exchange_id=uuid.uuid4(),
        type="product",
        ref=BackgroundRef(database="fixture", id="steel"),
        name=name,
        location="GLO",
        score=score,
        counted=True,
    )


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_headline_gives_a_counted_credit_and_an_uptake_each_its_own_sentence(
    language: Language,
) -> None:
    split = StageSplit(
        counted=[
            stage_part("A1-A3", -1375.5, -1539.6),
            taken_part("D", "D process", -164.1, 0.0),
        ],
        separate=[],
        total=-1539.6,
        avoided=[],
        counted_avoided=[avoided_part("D", "D process", "steam from biomass", -164.1)],
    )
    result = headline_of(
        block(), source("base", apart=[]), demand(), scored(-1539.6), GWP, language, split
    )
    credit = rendered(-164.1, GWP.unit, 4, language)
    uptake = rendered(-1375.5, GWP.unit, 4, language)
    if language == "en":
        assert result.taken == (
            f"This total counts substitution credits: D ({credit}). "
            f"This total counts amounts below zero: A1-A3 ({uptake})."
        )
    else:
        assert result.taken == (
            f"Este total cuenta créditos por sustitución: D ({credit}). "
            f"Este total cuenta cantidades negativas: A1-A3 ({uptake})."
        )


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_headline_names_a_counted_credit_in_a_stage_that_emits_more(language: Language) -> None:
    split = StageSplit(
        counted=[taken_part("C3", "incineration", -2.0, 5.0)],
        separate=[],
        total=3.0,
        avoided=[],
        counted_avoided=[avoided_part("C3", "incineration", "heat from natural gas", -2.0)],
    )
    result = headline_of(
        block(digits=3), source("base", apart=[]), demand(), scored(3.0), GWP, language, split
    )
    amount = rendered(-2.0, GWP.unit, 3, language)
    if language == "en":
        assert result.taken == f"This total counts substitution credits: C3 ({amount})."
    else:
        assert result.taken == f"Este total cuenta créditos por sustitución: C3 ({amount})."


def test_a_headline_names_no_credit_that_turned_above_zero() -> None:
    split = StageSplit(
        counted=[taken_part("C3", "incineration", 2.0, 5.0)],
        separate=[],
        total=7.0,
        avoided=[],
        counted_avoided=[avoided_part("C3", "incineration", "heat from natural gas", 2.0)],
    )
    result = headline_of(block(), source("base", apart=[]), demand(), scored(7.0), GWP, "en", split)
    assert result.taken == ""


def test_a_headline_leaves_a_credit_reported_separately_out_of_its_taken_sentence() -> None:
    split = StageSplit(
        counted=[stage_part("A1-A3", 98.33, 98.33)],
        separate=[StagePart(stage="Avoided products", score=-163.66, fraction=None, processes=[])],
        total=98.33,
        avoided=[avoided_part(None, "credit", "heat from natural gas", -163.66)],
        counted_avoided=[],
    )
    result = headline_of(
        block(),
        source("base", avoided_label="Avoided products", separates_avoided=True),
        demand(),
        scored(98.33),
        GWP,
        "en",
        split,
    )
    assert result.taken == ""
    assert "credit" not in result.separate.lower()


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_headline_names_the_avoided_products_reported_separately_by_their_label(
    language: Language,
) -> None:
    split = StageSplit(
        counted=[stage_part("A1-A3", 100.0, 100.0)],
        separate=[StagePart(stage="Avoided products", score=-163.66, fraction=None, processes=[])],
        total=100.0,
        avoided=[],
        counted_avoided=[],
    )
    result = headline_of(
        block(digits=4),
        source("base", avoided_label="Avoided products", separates_avoided=True),
        demand(),
        scored(100.0),
        GWP,
        language,
        split,
    )
    amount = rendered(-163.66, GWP.unit, 4, language)
    assert result.separate.endswith(f"Avoided products ({amount}).")
    assert result.taken == ""


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_turned_avoided_part_above_zero_reads_as_its_positive_amount_with_no_credit_word(
    language: Language,
) -> None:
    split = StageSplit(
        counted=[stage_part("A1-A3", 100.0, 100.0)],
        separate=[StagePart(stage="Avoided products", score=20.0, fraction=None, processes=[])],
        total=100.0,
        avoided=[],
        counted_avoided=[],
    )
    result = headline_of(
        block(digits=4),
        source("base", avoided_label="Avoided products", separates_avoided=True),
        demand(),
        scored(100.0),
        GWP,
        language,
        split,
    )
    amount = rendered(20.0, GWP.unit, 4, language)
    assert result.separate.endswith(f"Avoided products ({amount}).")
    assert result.taken == ""
    assert "credit" not in result.separate.lower()
    assert "crédito" not in result.separate.lower()


def test_a_headline_passes_over_the_solver_s_rounding() -> None:
    split = staged(100.0, [stage_part("A", 100.0, 100.0), stage_part("B", -1e-10, 100.0)])
    result = headline_of(
        block(), source("base", apart=[]), demand(), scored(100.0), GWP, "en", split
    )
    assert result.taken == ""
