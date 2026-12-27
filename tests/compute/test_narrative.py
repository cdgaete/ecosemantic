from __future__ import annotations

import json
import uuid

import pytest

from ecosemantic.compute.narrative import (
    PROSE_RULE,
    Ref,
    Term,
    bare_numbers,
    cited_aliases,
    claim_errors,
    grade_staleness,
    moved_figures,
    moved_sources,
    parse_ref,
    parse_term,
    placeholder_of,
    placeholders,
    printed_value,
    prose_fault,
    term_value,
    unresolved,
    verify_narrative,
    written_narrative,
)
from ecosemantic.compute.reports import (
    BareNumberFinding,
    BlockCause,
    CitedText,
    MissingValue,
    MovedFigure,
    MovedSource,
    PlaceholderValue,
    Side,
    moved_lines,
)
from ecosemantic.compute.titles import title_of
from ecosemantic.compute.words import printed_number, rendered
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import (
    Language,
    NamedGroup,
    NarrativeBlock,
    PinnedSource,
    RankClaim,
    ReportDocument,
    RollupBlock,
    Sign,
    SignClaim,
    SourceRef,
    SourceTableBlock,
)


def test_every_ref_form_parses() -> None:
    score = parse_ref("score:mix:gwp100")
    assert score == Ref(text="score:mix:gwp100", kind="score", owner="mix", method_id="gwp100")
    total = parse_ref("total:rollup")
    assert total == Ref(text="total:rollup", kind="total", owner="rollup")
    part = parse_ref("part:parts:coal")
    assert part == Ref(text="part:parts:coal", kind="part", owner="parts", part="coal")
    share = parse_ref("share:mix_2:gas")
    assert share == Ref(text="share:mix_2:gas", kind="share", owner="mix_2", part="gas")


@pytest.mark.parametrize("key", ["año", "iso-norma", "v1.2", "a/b"])
def test_a_meta_ref_parses_a_key_with_an_accent_a_hyphen_a_dot_or_a_slash(key: str) -> None:
    text = f"meta:base:{key}"
    assert parse_ref(text) == Ref(text=text, kind="meta", owner="base", name=key)


def test_a_stage_matrix_ref_parses_its_method_and_stage_and_total() -> None:
    part = parse_ref("part:matrix:m_gwp:assembly")
    assert part == Ref(
        text="part:matrix:m_gwp:assembly",
        kind="part",
        owner="matrix",
        method_id="m_gwp",
        part="assembly",
    )
    total = parse_ref("total:matrix:m_gwp")
    assert total == Ref(text="total:matrix:m_gwp", kind="total", owner="matrix", method_id="m_gwp")
    assert parse_ref("part:parts:coal").method_id is None
    assert parse_ref("total:rollup").method_id is None


@pytest.mark.parametrize(
    "ref",
    [
        "score:Mix:gwp",
        "score:mix:gwp-100",
        "score:mix",
        "total:Rollup",
        "total:matrix:m-gwp",
        "total:matrix:m_gwp:extra",
        "part:matrix:m-gwp:assembly",
        "part:matrix:m_gwp:Assembly",
        "part:matrix::assembly",
        "part:parts:Coal",
        "share:parts",
        "sum:parts",
        "",
    ],
)
def test_a_ref_no_form_answers_is_refused_naming_the_form_it_takes(ref: str) -> None:
    with pytest.raises(Invalid, match="is no ref; a ref takes the form score:"):
        parse_ref(ref)


@pytest.mark.parametrize(
    "ref",
    [
        "meta:base:",
        "meta:base:a b",
        "meta:base:a:b",
        "meta:base:a|b",
        "meta:base:a,b",
        "meta:base:a{b",
        "meta:base:a}b",
        "meta:base:a(b)",
    ],
)
def test_a_meta_key_that_is_empty_or_holds_a_refused_character_is_refused(ref: str) -> None:
    with pytest.raises(Invalid, match="meta:<alias>:<key>"):
        parse_ref(ref)


def test_a_meta_ref_takes_no_significant_figures() -> None:
    with pytest.raises(Invalid) as refused:
        parse_term("meta:base:norma|3")
    assert str(refused.value) == "meta:base:norma is a text and takes no significant figures"


def test_no_operator_takes_a_meta_ref() -> None:
    text = "sum(meta:base:a,meta:base:b)"
    with pytest.raises(Invalid) as refused:
        parse_term(text)
    assert str(refused.value) == "meta:base:a is a text and no operator takes one"


def test_a_param_ref_parses_its_alias_and_name_and_takes_digits() -> None:
    text = "param:base:ore_grade"
    assert parse_ref(text) == Ref(text=text, kind="param", owner="base", name="ore_grade")
    assert parse_term(f"{text}|2") == Term(
        text=text,
        refs=[Ref(text=text, kind="param", owner="base", name="ore_grade")],
        digits=2,
    )


@pytest.mark.parametrize(
    "ref",
    ["param:base:", "param:base:ore-grade", "param:base:ore grade"],
)
def test_a_param_with_no_name_or_a_foreign_character_in_it_is_refused(ref: str) -> None:
    with pytest.raises(Invalid, match="param:<alias>:<name>"):
        parse_ref(ref)


@pytest.mark.parametrize("operator", ["sum", "difference", "percent", "change", "factor"])
@pytest.mark.parametrize("side", ["left", "right"])
def test_no_operator_takes_a_param_ref_on_either_side(operator: str, side: str) -> None:
    param = "param:base:ore_grade"
    score = "score:mix:gwp"
    operands = (param, score) if side == "left" else (score, param)
    with pytest.raises(Invalid) as refused:
        parse_term(f"{operator}({operands[0]},{operands[1]})")
    assert str(refused.value) == f"{param} is a parameter and no operator takes one"


@pytest.mark.parametrize("column", ["median", "p2_5", "p97_5", "n"])
def test_a_run_ref_parses_its_block_row_and_column(column: str) -> None:
    text = f"run:mc:climate_change_fossil:{column}"
    assert parse_ref(text) == Ref(
        text=text,
        kind="run",
        owner="mc",
        part="climate_change_fossil",
        column=column,
    )


@pytest.mark.parametrize(
    "ref",
    [
        "run:mc:climate_change_fossil",
        "run:mc:climate_change_fossil:mean",
        "run:mc:Climate:median",
        "run:Mc:climate:median",
        "run:mc::median",
    ],
)
def test_a_run_ref_with_no_known_column_or_a_foreign_name_is_refused(ref: str) -> None:
    with pytest.raises(Invalid, match="run:<block_id>:<row_key>:<column>"):
        parse_ref(ref)


@pytest.mark.parametrize("operator", ["sum", "difference", "percent", "change", "factor"])
@pytest.mark.parametrize("side", ["left", "right"])
def test_no_operator_takes_a_run_ref_on_either_side(operator: str, side: str) -> None:
    run = "run:mc:climate_change_fossil:median"
    other = "score:mix:gwp"
    operands = (run, other) if side == "left" else (other, run)
    with pytest.raises(Invalid) as refused:
        parse_term(f"{operator}({operands[0]},{operands[1]})")
    assert str(refused.value) == f"{run} is a run's figure, which is read, not calculated with"


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("digits", [1, 4, 6])
def test_a_run_count_prints_whole_with_no_grouping_in_both_languages(
    language: Language, digits: int
) -> None:
    value = PlaceholderValue(
        key="run:mc:climate_change_fossil:n",
        value=1000.0,
        unit="",
        method_id="gwp100",
        family="fixture, IPCC 2021",
        count=True,
    )
    assert printed_value(value, digits, language) == "1000"


def test_every_operator_form_parses() -> None:
    for operator in ["sum", "difference", "percent", "change", "factor"]:
        term = parse_term(f"{operator}(share:mix:coal,share:mix:gas)")
        assert term.operator == operator
        assert term.text == f"{operator}(share:mix:coal,share:mix:gas)"
        assert [ref.text for ref in term.refs] == ["share:mix:coal", "share:mix:gas"]
        assert term.digits == 3


def test_a_ref_alone_is_a_term_of_one_ref() -> None:
    term = parse_term("score:mix:gwp")
    assert term.operator is None
    assert term.refs == [Ref(text="score:mix:gwp", kind="score", owner="mix", method_id="gwp")]


def test_the_suffix_states_the_significant_figures_and_the_text_holds_none() -> None:
    assert parse_term("score:mix:gwp|5") == Term(
        text="score:mix:gwp",
        refs=[Ref(text="score:mix:gwp", kind="score", owner="mix", method_id="gwp")],
        digits=5,
    )
    assert parse_term("difference(total:a,total:b)|1").digits == 1


@pytest.mark.parametrize("suffix", ["0", "7", "x", "", "3.5"])
def test_a_suffix_outside_one_to_six_is_refused(suffix: str) -> None:
    with pytest.raises(Invalid, match="names no significant figures"):
        parse_term(f"score:mix:gwp|{suffix}")


def test_a_placeholder_holds_no_space() -> None:
    with pytest.raises(Invalid, match="holds a space; a placeholder holds none"):
        parse_term("score: mix:gwp")
    with pytest.raises(Invalid, match="holds a space"):
        placeholders("the score is {{score:mix:gwp }}.")


def test_an_unknown_operator_is_refused_naming_the_ones_that_exist() -> None:
    with pytest.raises(Invalid, match="names no operator; it takes one of sum, difference"):
        parse_term("mean(total:a,total:b)")


def test_a_nested_call_is_refused() -> None:
    with pytest.raises(Invalid, match="operators do not nest"):
        parse_term("sum(difference(total:a,total:b),total:c)")


def test_sum_takes_two_to_twelve_refs() -> None:
    for count in (2, 12):
        operands = ",".join(f"total:b{index}" for index in range(count))
        term = parse_term(f"sum({operands})")
        assert term.operator == "sum"
        assert len(term.refs) == count
    with pytest.raises(Invalid) as refused:
        parse_term("sum(total:a)")
    assert str(refused.value) == "sum(total:a) takes 1 refs and sum takes 2 to 12"
    thirteen = ",".join(f"total:b{index}" for index in range(13))
    with pytest.raises(Invalid) as refused:
        parse_term(f"sum({thirteen})")
    assert str(refused.value) == f"sum({thirteen}) takes 13 refs and sum takes 2 to 12"


@pytest.mark.parametrize("operator", ["difference", "percent", "change", "factor"])
@pytest.mark.parametrize("count", [1, 3])
def test_every_other_operator_takes_two_refs(operator: str, count: int) -> None:
    operands = ",".join(f"score:mix:gwp{index}" for index in range(count))
    with pytest.raises(Invalid) as refused:
        parse_term(f"{operator}({operands})")
    assert str(refused.value) == f"{operator}({operands}) takes {count} refs and {operator} takes 2"


def test_per_is_refused_as_an_unknown_operator() -> None:
    text = "per(score:mix:gwp,param:mix:density)"
    with pytest.raises(Invalid) as refused:
        parse_term(text)
    assert str(refused.value) == (
        f"{text} names no operator; it takes one of sum, difference, percent, change, factor"
    )


def test_a_parameter_is_refused_by_every_operator() -> None:
    with pytest.raises(Invalid) as refused:
        parse_term("sum(param:mix:density,param:mix:cost)")
    assert str(refused.value) == "param:mix:density is a parameter and no operator takes one"


def test_a_parameter_is_refused_inside_a_call() -> None:
    with pytest.raises(Invalid, match="operators do not nest"):
        parse_term("per(sum(total:a,total:b),param:mix:density)")


def test_an_unclosed_placeholder_is_refused() -> None:
    with pytest.raises(Invalid, match="is closed with no"):
        placeholders("the score is {{score:mix:gwp.")


def test_an_unclosed_placeholder_names_the_braces_it_lacks() -> None:
    with pytest.raises(Invalid) as refused:
        placeholders("the score is {{score:mix:gwp.")
    assert str(refused.value) == "the placeholder at 13 of the body is closed with no }}"


def test_every_placeholder_is_placed_with_its_offsets() -> None:
    body = "{{total:rollup}} and {{share:parts:coal|2}}"
    first, second = placeholders(body)
    assert (first.start, first.end) == (0, 16)
    assert body[first.start : first.end] == "{{total:rollup}}"
    assert (second.start, second.end) == (21, 43)
    assert body[second.start : second.end] == "{{share:parts:coal|2}}"
    assert first.term.text == "total:rollup"
    assert second.term.refs[0].kind == "share"
    assert second.term.digits == 2


def test_a_body_of_no_placeholder_holds_none() -> None:
    assert placeholders("the report says nothing it cites.") == []


@pytest.mark.parametrize(
    ("term", "text", "digits"),
    [
        ("score:base:m", "score:base:m", 3),
        ("share:b1:mining|2", "share:b1:mining", 2),
        ("sum(share:b1:a,share:b1:b)", "sum(share:b1:a,share:b1:b)", 3),
    ],
)
def test_a_placeholder_written_is_the_placeholder_read(term: str, text: str, digits: int) -> None:
    written = placeholder_of(term)
    assert written == "{{" + term + "}}"
    [placed] = placeholders(written)
    assert placed.term.text == text
    assert placed.term.digits == digits
    assert (placed.start, placed.end) == (0, len(written))


def test_a_number_is_printed_with_so_many_significant_figures() -> None:
    assert printed_number(1234.5, 3, "en") == "1230"
    assert printed_number(0.012345, 3, "en") == "0.0123"
    assert printed_number(1.5e-5, 3, "en") == "1.50\u202f×\u202f10⁻⁵"
    assert printed_number(0.0, 3, "en") == "0"
    assert printed_number(-7.0, 2, "en") == "\u22127.0"
    assert printed_number(1.5e6, 4, "en") == "1.500\u202f×\u202f10⁶"


def test_a_figure_is_rendered_with_its_unit() -> None:
    assert rendered(12.34, "%", 3, "en") == "12.3\u202f%"
    assert rendered(1.2, "pp", 2, "en") == "1.2 pp"
    assert rendered(2.1, "×", 3, "en") == "2.10×"
    assert rendered(1.234, "kg", 3, "en") == "1.23 kg"


def held(key: str, figure: float, unit: str = "kg", method_id: str = "gwp100") -> PlaceholderValue:
    return PlaceholderValue(
        key=key, value=figure, unit=unit, method_id=method_id, family="database, method"
    )


def shares(coal: float = 40.0, gas: float = 60.0) -> dict[str, PlaceholderValue]:
    return {
        "share:mix:coal": held("share:mix:coal", coal, "%"),
        "share:mix:gas": held("share:mix:gas", gas, "%"),
    }


def scores(left: float = 2.0, right: float = 3.5) -> dict[str, PlaceholderValue]:
    return {
        "score:mix:gwp": held("score:mix:gwp", left),
        "score:mix_2:gwp": held("score:mix_2:gwp", right),
    }


def narrative(
    body: str = "{{score:mix:gwp}} and {{score:mix_2:gwp}}",
    ranks: list[RankClaim] | None = None,
    signs: list[SignClaim] | None = None,
    pinned: dict[str, float] | None = None,
    pinned_hashes: dict[str, str] | None = None,
    pinned_sources: dict[str, PinnedSource] | None = None,
) -> NarrativeBlock:
    return NarrativeBlock(
        id="prose",
        body=body,
        declared_ranks=ranks or [],
        declared_signs=signs or [],
        pinned=pinned or {},
        pinned_hashes=pinned_hashes or {},
        pinned_sources=pinned_sources or {},
    )


def test_a_sum_of_scores_adds_them_in_their_unit() -> None:
    term = parse_term("sum(score:mix:gwp,score:mix_2:gwp)")
    assert unresolved(term, scores()) is None
    assert term_value(term, scores(), "en") == held(term.text, 5.5)


def test_a_sum_of_shares_is_a_share() -> None:
    term = parse_term("sum(share:mix:coal,share:mix:gas)")
    assert term_value(term, shares(), "en") == held(term.text, 100.0, "%")


def test_a_difference_of_scores_is_in_their_unit() -> None:
    term = parse_term("difference(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(5.0, 2.0), "en") == held(term.text, 3.0)


def test_a_difference_of_shares_is_in_percentage_points() -> None:
    term = parse_term("difference(share:mix:coal,share:mix:gas)")
    assert term_value(term, shares(), "en") == held(term.text, -20.0, "pp")


def test_a_percent_is_the_second_operand_as_a_share_of_the_first() -> None:
    term = parse_term("percent(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(2.0, 8.0), "en") == held(term.text, 25.0, "%")


def test_a_change_is_the_second_operand_against_the_first() -> None:
    term = parse_term("change(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(2.0, 3.0), "en") == held(term.text, 50.0, "%")
    assert term_value(term, scores(-2.0, -3.0), "en") == held(term.text, -50.0, "%")


def test_a_factor_is_the_ratio_of_the_operands() -> None:
    term = parse_term("factor(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(4.0, 2.0), "en") == held(term.text, 2.0, "×")


def categories(family: str, unit: str = "MJ") -> dict[str, PlaceholderValue]:
    return {
        "score:ced:fossil": PlaceholderValue(
            key="score:ced:fossil",
            value=120.0,
            unit=unit,
            method_id="fossil",
            family=family,
        ),
        "score:ced:nuclear": PlaceholderValue(
            key="score:ced:nuclear",
            value=30.0,
            unit=unit,
            method_id="nuclear",
            family=family,
        ),
        "score:ced:renewable": PlaceholderValue(
            key="score:ced:renewable",
            value=50.0,
            unit=unit,
            method_id="renewable",
            family=family,
        ),
    }


def test_three_categories_of_one_family_sum_to_the_sum_of_their_cells() -> None:
    term = parse_term("sum(score:ced:fossil,score:ced:nuclear,score:ced:renewable)")
    assert term_value(term, categories("database, Cumulative Energy Demand"), "en") == (
        PlaceholderValue(
            key=term.text,
            value=200.0,
            unit="MJ",
            method_id=None,
            family="database, Cumulative Energy Demand",
        )
    )


def test_two_categories_of_one_family_add_and_a_percent_answers() -> None:
    values = categories("database, Cumulative Energy Demand")
    summed = parse_term("sum(score:ced:fossil,score:ced:nuclear)")
    ratio = parse_term("percent(score:ced:fossil,score:ced:nuclear)")
    assert term_value(summed, values, "en") == PlaceholderValue(
        key=summed.text,
        value=150.0,
        unit="MJ",
        method_id=None,
        family="database, Cumulative Energy Demand",
    )
    assert term_value(ratio, values, "en") == PlaceholderValue(
        key=ratio.text,
        value=400.0,
        unit="%",
        method_id=None,
        family="database, Cumulative Energy Demand",
    )


def test_three_matrix_totals_of_one_family_sum() -> None:
    values = {
        "total:m1:gwp": held("total:m1:gwp", 2.0, method_id="gwp_fossil"),
        "total:m2:gwp": held("total:m2:gwp", 3.0, method_id="gwp_biogenic"),
        "total:m3:gwp": held("total:m3:gwp", 5.0, method_id="gwp_land"),
    }
    for key in values:
        values[key] = values[key].model_copy(update={"family": "database, IPCC 2021"})
    term = parse_term("sum(total:m1:gwp,total:m2:gwp,total:m3:gwp)")
    assert unresolved(term, values) is None
    assert term_value(term, values, "en") == PlaceholderValue(
        key=term.text,
        value=10.0,
        unit="kg",
        method_id=None,
        family="database, IPCC 2021",
    )


def test_a_sum_of_two_families_is_refused_naming_both() -> None:
    term = parse_term("sum(score:ced:fossil,score:ced:nuclear)")
    values = {
        **categories("database, IPCC 2021"),
        "score:ced:nuclear": PlaceholderValue(
            key="score:ced:nuclear",
            value=30.0,
            unit="MJ",
            method_id="nuclear",
            family="database, IPCC 2013",
        ),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == (
        f"{term.text} joins operands of two families: database, IPCC 2021 and database, IPCC 2013"
    )


def test_the_same_impact_method_on_two_databases_is_two_families() -> None:
    term = parse_term("sum(score:ced:fossil,score:ced:nuclear)")
    values = {
        **categories("database one, IPCC 2021"),
        "score:ced:nuclear": PlaceholderValue(
            key="score:ced:nuclear",
            value=30.0,
            unit="MJ",
            method_id="nuclear",
            family="database two, IPCC 2021",
        ),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.reason == (
        f"{term.text} joins operands of two families: "
        "database one, IPCC 2021 and database two, IPCC 2021"
    )


def test_a_sum_of_two_units_is_refused_naming_both() -> None:
    term = parse_term("sum(score:ced:fossil,score:ced:nuclear)")
    values = categories("database, Cumulative Energy Demand")
    values["score:ced:nuclear"] = PlaceholderValue(
        key="score:ced:nuclear",
        value=30.0,
        unit="GJ",
        method_id="nuclear",
        family="database, Cumulative Energy Demand",
    )
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == f"{term.text} joins operands of two units: MJ and GJ"


def test_a_sum_of_two_figures_counting_boundaries_differently_names_both() -> None:
    term = parse_term("sum(score:all:gwp,score:fewer:gwp)")
    values = {
        "score:all:gwp": PlaceholderValue(
            key="score:all:gwp",
            value=3.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="all",
                    stages_out=[],
                    counted=["A1-A3", "D"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:fewer:gwp": PlaceholderValue(
            key="score:fewer:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="fewer",
                    stages_out=["D"],
                    counted=["A1-A3"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == (
        f"{term.text} joins two sources that count differently: "
        "all counts every stage, fewer leaves out D"
    )


def test_two_figures_each_leaving_stages_out_join_and_keep_what_they_leave_out() -> None:
    term = parse_term("sum(score:one:gwp,score:two:gwp)")
    values = {
        "score:one:gwp": PlaceholderValue(
            key="score:one:gwp",
            value=3.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="one",
                    stages_out=["D"],
                    counted=["A1-A3"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:two:gwp": PlaceholderValue(
            key="score:two:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="two",
                    stages_out=["C4"],
                    counted=["A1-A3"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    assert unresolved(term, values) is None
    joined = term_value(term, values, "en")
    assert joined.sides == [
        Side(
            source="one",
            stages_out=["D"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="two",
            stages_out=["C4"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        ),
    ]


def test_a_difference_of_two_sources_each_counting_what_the_other_leaves_out_is_refused() -> None:
    term = parse_term("difference(score:g:gwp,score:h:gwp)")
    values = {
        "score:g:gwp": PlaceholderValue(
            key="score:g:gwp",
            value=3.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="g",
                    stages_out=["D"],
                    counted=["A1-A3", "C4"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:h:gwp": PlaceholderValue(
            key="score:h:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="h",
                    stages_out=["C4"],
                    counted=["A1-A3", "D"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == (
        f"{term.text} joins two sources that count differently: g leaves out D, h leaves out C4"
    )


def test_a_sum_names_the_second_and_third_operand_where_only_those_count_differently() -> None:
    term = parse_term("sum(score:a:gwp,score:b:gwp,score:c:gwp)")
    values = {
        "score:a:gwp": PlaceholderValue(
            key="score:a:gwp",
            value=1.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="a",
                    stages_out=["D"],
                    counted=["A1-A3"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:b:gwp": PlaceholderValue(
            key="score:b:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="b",
                    stages_out=["D"],
                    counted=["A1-A3", "C4"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:c:gwp": PlaceholderValue(
            key="score:c:gwp",
            value=3.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="c",
                    stages_out=["C4"],
                    counted=["A1-A3"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.reason == (
        f"{term.text} joins two sources that count differently: b leaves out D, c leaves out C4"
    )


def test_an_operator_refuses_two_sides_of_one_operand_that_count_differently() -> None:
    term = parse_term("difference(total:rs:gwp,score:a:gwp)")
    values = {
        "total:rs:gwp": PlaceholderValue(
            key="total:rs:gwp",
            value=5.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="g",
                    stages_out=["D"],
                    counted=["A1-A3", "C4"],
                    counts_avoided=False,
                    separates_avoided=False,
                ),
                Side(
                    source="h",
                    stages_out=["C4"],
                    counted=["A1-A3", "D"],
                    counts_avoided=False,
                    separates_avoided=False,
                ),
            ],
        ),
        "score:a:gwp": PlaceholderValue(
            key="score:a:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="a",
                    stages_out=[],
                    counted=["A1-A3", "C4", "D"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    why = unresolved(term, values)
    assert why is not None and why.cause == "figure_unstated"
    assert why.reason == (
        f"{term.text} joins two sources that count differently: g leaves out D, h leaves out C4"
    )


def test_an_operator_carries_each_source_side_once() -> None:
    term = parse_term("sum(total:one:gwp,total:two:gwp)")
    sides = [
        Side(
            source="g",
            stages_out=["D"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="h",
            stages_out=["C4"],
            counted=["A1-A3"],
            counts_avoided=False,
            separates_avoided=False,
        ),
    ]
    values = {
        "total:one:gwp": held("total:one:gwp", 2.0).model_copy(update={"sides": sides}),
        "total:two:gwp": held("total:two:gwp", 3.0).model_copy(update={"sides": sides}),
    }
    assert unresolved(term, values) is None
    joined = term_value(term, values, "en")
    assert joined.sides == sides


def test_a_single_figure_with_several_sides_is_cited_as_it_is() -> None:
    term = parse_term("total:rs:gwp")
    sides = [
        Side(
            source="g",
            stages_out=["D"],
            counted=["A1-A3", "C4"],
            counts_avoided=False,
            separates_avoided=False,
        ),
        Side(
            source="h",
            stages_out=["C4"],
            counted=["A1-A3", "D"],
            counts_avoided=False,
            separates_avoided=False,
        ),
    ]
    values = {
        "total:rs:gwp": held("total:rs:gwp", 5.0).model_copy(update={"sides": sides}),
    }
    assert unresolved(term, values) is None
    assert term_value(term, values, "en").sides == sides


def test_two_products_of_two_units_join() -> None:
    term = parse_term("sum(score:one:gwp,score:two:gwp)")
    values = {
        "score:one:gwp": PlaceholderValue(
            key="score:one:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="one",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:two:gwp": PlaceholderValue(
            key="score:two:gwp",
            value=3.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="two",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    assert unresolved(term, values) is None
    joined = term_value(term, values, "en")
    assert joined.value == 5.0
    assert joined.sides == [
        Side(
            source="one", stages_out=[], counted=[], counts_avoided=False, separates_avoided=False
        ),
        Side(
            source="two", stages_out=[], counted=[], counts_avoided=False, separates_avoided=False
        ),
    ]


def test_a_source_counting_avoided_products_and_one_separating_them_do_not_join() -> None:
    term = parse_term("sum(score:one:gwp,score:two:gwp)")
    values = {
        "score:one:gwp": PlaceholderValue(
            key="score:one:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="one",
                    stages_out=[],
                    counted=[],
                    counts_avoided=True,
                    separates_avoided=False,
                )
            ],
        ),
        "score:two:gwp": PlaceholderValue(
            key="score:two:gwp",
            value=3.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="two",
                    stages_out=[],
                    counted=[],
                    separates_avoided=True,
                    counts_avoided=False,
                )
            ],
        ),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.reason == (
        f"{term.text} joins two sources that count differently: "
        "one counts its avoided products, two reports its avoided products separately"
    )


def test_a_rank_over_two_sides_counting_differently_is_refused_in_the_operator_words() -> None:
    block = narrative(
        body="{{score:g:gwp}} and {{score:a:gwp}}",
        ranks=[RankClaim(order="ascending", terms=["score:g:gwp", "score:a:gwp"])],
    )
    values = {
        "score:g:gwp": PlaceholderValue(
            key="score:g:gwp",
            value=1.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="g",
                    stages_out=["D"],
                    counted=["A1-A3"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:a:gwp": PlaceholderValue(
            key="score:a:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="a",
                    stages_out=[],
                    counted=["A1-A3", "D"],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    assert claim_errors(block, values) == [
        "the declared ascending order of score:g:gwp, score:a:gwp joins two sources that count "
        "differently: g leaves out D, a counts every stage"
    ]


def test_two_products_counted_in_the_same_unit_join() -> None:
    term = parse_term("difference(score:k:gwp,score:p:gwp)")
    values = {
        "score:k:gwp": PlaceholderValue(
            key="score:k:gwp",
            value=4.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="k",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
        "score:p:gwp": PlaceholderValue(
            key="score:p:gwp",
            value=1.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="p",
                    stages_out=[],
                    counted=[],
                    counts_avoided=False,
                    separates_avoided=False,
                )
            ],
        ),
    }
    assert unresolved(term, values) is None
    assert term_value(term, values, "en").value == 3.0


def test_a_sum_whose_third_ref_alone_is_of_another_family_names_the_first_and_third() -> None:
    term = parse_term("sum(score:ced:fossil,score:ced:nuclear,score:ced:renewable)")
    values = categories("database, Cumulative Energy Demand")
    values["score:ced:renewable"] = PlaceholderValue(
        key="score:ced:renewable",
        value=50.0,
        unit="MJ",
        method_id="renewable",
        family="database, IPCC 2021",
    )
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == (
        f"{term.text} joins operands of two families: "
        "database, Cumulative Energy Demand and database, IPCC 2021"
    )


def test_a_sum_whose_third_ref_alone_is_of_another_unit_names_the_first_and_third() -> None:
    term = parse_term("sum(score:ced:fossil,score:ced:nuclear,score:ced:renewable)")
    values = categories("database, Cumulative Energy Demand")
    values["score:ced:renewable"] = PlaceholderValue(
        key="score:ced:renewable",
        value=50.0,
        unit="GJ",
        method_id="renewable",
        family="database, Cumulative Energy Demand",
    )
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == f"{term.text} joins operands of two units: MJ and GJ"


def test_a_sum_of_two_totals_and_a_share_is_refused_as_a_share_and_no_share() -> None:
    term = parse_term("sum(total:a,total:b,share:c:row)")
    values = {
        "total:a": held("total:a", 10.0),
        "total:b": held("total:b", 20.0),
        "share:c:row": held("share:c:row", 40.0, "%"),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == (f"{term.text} takes the sum of a share and a value that is no share")


def test_a_sum_of_shares_of_two_categories_is_refused_as_before() -> None:
    term = parse_term("sum(share:mix:coal,share:mix:gas)")
    values = shares()
    values["share:mix:gas"] = PlaceholderValue(
        key="share:mix:gas",
        value=60.0,
        unit="%",
        method_id="recipe",
        family="database, method",
    )
    why = unresolved(term, values)
    assert why is not None
    assert why.reason == f"{term.text} joins operands of two methods: gwp100, recipe"


def test_a_sum_keeps_the_method_its_operands_all_name() -> None:
    term = parse_term("sum(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(), "en").method_id == "gwp100"


@pytest.mark.parametrize(
    ("text", "values", "reason", "cause"),
    [
        (
            "score:mix:gwp",
            {},
            "the report holds no value for score:mix:gwp",
            "figure_missing",
        ),
        (
            "sum(score:mix:gwp,score:mix_2:gwp)",
            {
                "score:mix:gwp": held("score:mix:gwp", 1.0),
                "score:mix_2:gwp": PlaceholderValue(
                    key="score:mix_2:gwp",
                    value=1.0,
                    unit="kg",
                    method_id="gwp100",
                    family="other, method",
                ),
            },
            "sum(score:mix:gwp,score:mix_2:gwp) joins operands of two families: "
            "database, method and other, method",
            "figure_unstated",
        ),
        (
            "sum(share:mix:coal,score:mix:gwp)",
            {**shares(), **scores()},
            "sum(share:mix:coal,score:mix:gwp) takes the sum of a share and a value that is no "
            "share",
            "figure_unstated",
        ),
        (
            "difference(score:mix:gwp,share:mix:coal)",
            {**shares(), **scores()},
            "difference(score:mix:gwp,share:mix:coal) takes the difference of a share and a "
            "value that is no share",
            "figure_unstated",
        ),
        (
            "percent(share:mix:coal,share:mix:gas)",
            shares(),
            "percent(share:mix:coal,share:mix:gas) takes the percent of a share",
            "figure_unstated",
        ),
        (
            "change(share:mix:coal,share:mix:gas)",
            shares(),
            "change(share:mix:coal,share:mix:gas) takes the change of a share",
            "figure_unstated",
        ),
        (
            "factor(score:mix:gwp,share:mix:coal)",
            {**shares(), **scores()},
            "factor(score:mix:gwp,share:mix:coal) takes the factor of a share",
            "figure_unstated",
        ),
        (
            "percent(score:mix:gwp,score:mix_2:gwp)",
            scores(2.0, 0.0),
            "percent(score:mix:gwp,score:mix_2:gwp) divides by zero",
            "figure_unstated",
        ),
        (
            "change(score:mix:gwp,score:mix_2:gwp)",
            scores(0.0, 3.0),
            "change(score:mix:gwp,score:mix_2:gwp) divides by zero",
            "figure_unstated",
        ),
        (
            "factor(score:mix:gwp,score:mix_2:gwp)",
            scores(3.0, 0.0),
            "factor(score:mix:gwp,score:mix_2:gwp) divides by zero",
            "figure_unstated",
        ),
    ],
)
def test_a_term_that_does_not_resolve_names_why(
    text: str, values: dict[str, PlaceholderValue], reason: str, cause: BlockCause
) -> None:
    term = parse_term(text)
    why = unresolved(term, values)
    assert why is not None
    assert why.reason == reason
    assert why.cause == cause
    with pytest.raises(Invalid) as refused:
        term_value(term, values, "en")
    assert str(refused.value) == reason


def test_a_narrative_check_carries_the_causes_of_its_terms() -> None:
    block = narrative(
        body=("Gone is {{score:gone:gwp}} and the sum is {{sum(score:mix:gwp,score:mix_2:gwp)}}.")
    )
    values = {
        "score:mix:gwp": held("score:mix:gwp", 1.0),
        "score:mix_2:gwp": PlaceholderValue(
            key="score:mix_2:gwp",
            value=1.0,
            unit="kg",
            method_id="gwp100",
            family="other, method",
        ),
    }
    check = verify_narrative(block, values, {}, {})
    assert check.causes == ["figure_missing", "figure_unstated"]


def test_a_typed_number_matching_a_value_is_found_with_its_key() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 12.34)}
    assert bare_numbers("the score is 12.3 kg.", values) == [
        BareNumberFinding(text="12.3", start=13, value=12.3, matches=["score:mix:gwp"])
    ]


def test_a_typed_number_matching_no_value_has_no_match() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 1.0)}
    assert bare_numbers("the score is 12.3 kg.", values) == [
        BareNumberFinding(text="12.3", start=13, value=12.3, matches=[])
    ]


def test_a_percent_number_is_matched_only_against_percent_values() -> None:
    values = {
        "share:mix:coal": held("share:mix:coal", 40.0, "%"),
        "score:mix:gwp": held("score:mix:gwp", 40.0),
    }
    found = bare_numbers("40% of the mix, and 40 kg of it.", values)
    assert [finding.matches for finding in found] == [["share:mix:coal"], ["score:mix:gwp"]]


def test_a_number_inside_a_word_is_no_bare_number() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 2.0)}
    assert bare_numbers("CO2 and PM2.5 are no figures.", values) == []


@pytest.mark.parametrize(
    "body",
    [
        "CFC-11",
        "uranium-235",
        "bafu-2026-v1",
        "año-2020",
        "ISO-14067-1",
        "a-1-2",
        "señ-2",
        "é-14",
    ],
)
def test_an_identifier_types_no_bare_number(body: str) -> None:
    assert bare_numbers(body, {}) == []


def test_a_standard_number_types_its_numbers() -> None:
    found = bare_numbers("ISO 14067:2018", {})
    assert [(finding.text, finding.start) for finding in found] == [("14067", 4), ("2018", 10)]


def test_a_number_after_an_identifier_space_is_found() -> None:
    found = bare_numbers("CFC-11 -4,5", {})
    assert [(finding.text, finding.start) for finding in found] == [("-4", 7), ("5", 10)]
    found = bare_numbers("CFC-11 2,5", {})
    assert [(finding.text, finding.start) for finding in found] == [("2", 7), ("5", 9)]


def test_a_number_typed_with_a_minus_sign_is_read_as_one_typed_with_a_hyphen() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", -4.5)}
    with_minus = bare_numbers("the score is \u22124.5 kg.", values)
    with_hyphen = bare_numbers("the score is -4.5 kg.", values)
    assert [(found.start, found.value, found.matches) for found in with_minus] == [
        (found.start, found.value, found.matches) for found in with_hyphen
    ]
    assert with_minus[0].value == -4.5
    assert with_minus[0].matches == ["score:mix:gwp"]


def test_a_placeholder_is_blanked_to_spaces_and_a_number_keeps_its_offset() -> None:
    values = {"total:rollup": held("total:rollup", 12.4)}
    found = bare_numbers("{{total:rollup}} is 12 kg.", values)
    assert [(finding.text, finding.start) for finding in found] == [("12", 20)]
    assert found[0].matches == ["total:rollup"]


def test_a_pinned_figure_that_stayed_is_none() -> None:
    current = {"score:mix:gwp": held("score:mix:gwp", 10.05)}
    assert grade_staleness({"score:mix:gwp": 10.0}, current) == "none"


def test_a_pinned_figure_shifted_by_a_hundredth_is_a_review() -> None:
    current = {"score:mix:gwp": held("score:mix:gwp", 10.2)}
    assert grade_staleness({"score:mix:gwp": 10.0}, current) == "review"


def test_a_pinned_figure_shifted_by_a_tenth_is_a_rewrite() -> None:
    current = {"score:mix:gwp": held("score:mix:gwp", 11.0)}
    assert grade_staleness({"score:mix:gwp": 10.0}, current) == "rewrite"


@pytest.mark.parametrize(("then", "figure"), [(-10.0, 10.0), (0.0, 1.0), (1.0, 0.0)])
def test_a_change_of_sign_is_a_rewrite(then: float, figure: float) -> None:
    current = {"score:mix:gwp": held("score:mix:gwp", figure)}
    assert grade_staleness({"score:mix:gwp": then}, current) == "rewrite"


def test_two_zeroes_are_none() -> None:
    current = {"score:mix:gwp": held("score:mix:gwp", 0.0)}
    assert grade_staleness({"score:mix:gwp": 0.0}, current) == "none"


def test_a_share_crossing_a_band_is_a_rewrite() -> None:
    current = {"share:mix:coal": held("share:mix:coal", 5.1, "%")}
    assert grade_staleness({"share:mix:coal": 4.9}, current) == "rewrite"


def test_a_share_inside_its_band_is_judged_by_its_shift() -> None:
    current = {"share:mix:coal": held("share:mix:coal", 39.5, "%")}
    assert grade_staleness({"share:mix:coal": 40.0}, current) == "review"


def test_a_pinned_key_the_values_hold_not_is_broken() -> None:
    assert grade_staleness({"score:mix:gwp": 10.0}, {}) == "broken"


def test_the_worst_grade_wins() -> None:
    pinned = {"score:mix:gwp": 10.0, "score:mix_2:gwp": 10.0}
    current = {"score:mix:gwp": held("score:mix:gwp", 10.0)}
    assert grade_staleness(pinned, current) == "broken"


def test_a_claim_naming_a_term_the_body_cites_not_is_an_error() -> None:
    block = narrative(ranks=[RankClaim(order="ascending", terms=["score:mix:gwp", "total:rollup"])])
    assert claim_errors(block, scores()) == [
        "the declared ascending order names total:rollup, which the body does not cite"
    ]


def test_a_rank_claim_over_two_units_is_an_error() -> None:
    block = narrative(
        ranks=[RankClaim(order="ascending", terms=["score:mix:gwp", "score:mix_2:gwp"])]
    )
    values = {
        "score:mix:gwp": held("score:mix:gwp", 1.0),
        "score:mix_2:gwp": held("score:mix_2:gwp", 2.0, "%"),
    }
    assert claim_errors(block, values) == [
        "the declared ascending order of score:mix:gwp, score:mix_2:gwp holds terms of two "
        "units: %, kg"
    ]


def test_a_rank_claim_the_figures_do_not_hold_is_an_error() -> None:
    block = narrative(
        ranks=[RankClaim(order="ascending", terms=["score:mix:gwp", "score:mix_2:gwp"])]
    )
    assert claim_errors(block, scores(2.0, 1.0)) == [
        "the declared ascending order of score:mix:gwp, score:mix_2:gwp does not hold: 2.0, 1.0"
    ]


def test_a_rank_claim_the_figures_hold_is_no_error() -> None:
    block = narrative(
        ranks=[RankClaim(order="descending", terms=["score:mix:gwp", "score:mix_2:gwp"])]
    )
    assert claim_errors(block, scores(2.0, 1.0)) == []


@pytest.mark.parametrize(
    ("sign", "figure"),
    [("positive", 1.0), ("negative", -1.0), ("zero", 0.0)],
)
def test_a_sign_claim_the_figure_holds_is_no_error(sign: Sign, figure: float) -> None:
    block = narrative(signs=[SignClaim(term="score:mix:gwp", sign=sign)])
    assert claim_errors(block, scores(figure, 2.0)) == []


def test_a_sign_claim_the_figure_contradicts_is_an_error() -> None:
    block = narrative(signs=[SignClaim(term="score:mix:gwp", sign="positive")])
    assert claim_errors(block, scores(-1.0, 2.0)) == [
        "score:mix:gwp is declared positive and is -1.0"
    ]


def test_a_sign_claim_naming_a_term_the_body_cites_not_is_an_error() -> None:
    block = narrative(signs=[SignClaim(term="total:rollup", sign="zero")])
    assert claim_errors(block, scores()) == [
        "the declared sign names total:rollup, which the body does not cite"
    ]


def test_a_narrative_renders_each_placeholder_with_its_figure() -> None:
    block = narrative(
        body="Coal is {{share:mix:coal}} and the difference is "
        "{{difference(share:mix:coal,share:mix:gas)}}."
    )
    check = verify_narrative(block, shares(), {}, {})
    assert check.rendered == "Coal is 40.0\u202f% and the difference is \u221220.0 pp."
    assert check.terms == {
        "share:mix:coal": held("share:mix:coal", 40.0, "%"),
        "difference(share:mix:coal,share:mix:gas)": held(
            "difference(share:mix:coal,share:mix:gas)", -20.0, "pp"
        ),
    }
    assert check.missing == []
    assert check.staleness == "none"
    assert check.open_points == []


def test_a_narrative_and_a_title_print_a_runs_draw_count_whole_through_term_value() -> None:
    key = "run:mc:climate_change_fossil:n"
    values = {
        key: PlaceholderValue(
            key=key,
            value=837.0,
            unit="",
            method_id=None,
            family=None,
            count=True,
        )
    }
    block = narrative(body=f"The run took {{{{{key}|1}}}} draws.")
    check = verify_narrative(block, values, {}, {})
    assert check.rendered == "The run took 837 draws."
    assert check.terms[key].count is True
    read = title_of(f"Draws {{{{{key}|1}}}}", values, None, {}, {}, "en")
    assert read.printed == "Draws 837"


def test_a_narrative_with_a_missing_term_renders_not_and_is_broken() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.")
    check = verify_narrative(block, {}, {}, {})
    assert check.rendered is None
    assert check.terms == {}
    assert check.missing == ["score:mix:gwp: the report holds no value for score:mix:gwp"]
    assert check.staleness == "broken"
    assert check.open_points == check.missing


def test_a_prompt_is_unanswered_and_states_its_words_as_its_one_open_point() -> None:
    block = NarrativeBlock(id="prose", prompt="Write about the mix.")
    check = verify_narrative(block, scores(), {"mix": "a" * 64}, {"mix": PinnedSource(label="Mix")})
    assert check.rendered is None
    assert check.terms == {}
    assert check.missing == ["the text is still to be written: Write about the mix."]
    assert check.causes == ["prompt_unanswered"]
    assert check.bare_numbers == []
    assert check.claim_errors == []
    assert check.staleness == "none"
    assert check.moved == []
    assert check.moved_sources == []
    assert check.open_points == ["the text is still to be written: Write about the mix."]


def test_written_narrative_answers_a_prompt_as_it_is_and_raises_nothing() -> None:
    block = NarrativeBlock(id="prose", prompt="# Write **about** the mix.")
    written, check = written_narrative(
        block, scores(), {"mix": "a" * 64}, {"mix": PinnedSource(label="Mix")}
    )
    assert written == block
    assert written.prompt == "# Write **about** the mix."
    assert (written.pinned, written.pinned_hashes, written.pinned_sources) == ({}, {}, {})
    assert check == verify_narrative(block, scores(), {"mix": "a" * 64}, {})


def test_a_typed_number_is_an_open_point_naming_what_it_matches() -> None:
    block = narrative(body="The score is {{score:mix:gwp}} and 12.3 kg was typed.")
    values = {"score:mix:gwp": held("score:mix:gwp", 12.34)}
    check = verify_narrative(block, values, {}, {})
    assert check.open_points == [
        "the number 12.3 at 35 is typed, not cited; it matches score:mix:gwp"
    ]
    assert check.staleness == "none"


def test_a_typed_number_matching_no_value_names_the_meta_form() -> None:
    block = narrative(body="The score is {{score:mix:gwp}} and 12.3 kg was typed.")
    values = {"score:mix:gwp": held("score:mix:gwp", 1.0)}
    check = verify_narrative(block, values, {}, {})
    assert check.open_points == [
        "the number 12.3 at 35 is typed, not cited; cite a standard's number, a release or a "
        "year from a source's metadata, as {{meta:<alias>:<key>}}"
    ]


def test_a_contradicted_claim_makes_the_narrative_a_rewrite() -> None:
    block = narrative(
        ranks=[RankClaim(order="descending", terms=["score:mix:gwp", "score:mix_2:gwp"])]
    )
    check = verify_narrative(block, scores(1.0, 2.0), {}, {})
    assert check.claim_errors == [
        "the declared descending order of score:mix:gwp, score:mix_2:gwp does not hold: 1.0, 2.0"
    ]
    assert check.staleness == "rewrite"
    assert check.open_points == check.claim_errors


def test_written_narrative_pins_each_term_and_grades_none() -> None:
    block = narrative(body="Coal is {{share:mix:coal}} and the total is {{total:rollup}}.")
    values = {**shares(40.0, 60.0), "total:rollup": held("total:rollup", 120.0)}
    written, check = written_narrative(block, values, {}, {})
    assert written.pinned == {"share:mix:coal": 40.0, "total:rollup": 120.0}
    assert written.body == block.body
    assert check.rendered == "Coal is 40.0\u202f% and the total is 120 kg."
    assert check.staleness == "none"


def test_written_narrative_refuses_a_missing_ref() -> None:
    block = narrative(body="Coal is {{share:mix:coal}}.")
    with pytest.raises(Invalid) as refused:
        written_narrative(block, {}, {}, {})
    assert str(refused.value) == "share:mix:coal: the report holds no value for share:mix:coal"


def test_written_narrative_refuses_a_contradicted_claim() -> None:
    block = narrative(signs=[SignClaim(term="score:mix:gwp", sign="positive")])
    with pytest.raises(Invalid) as refused:
        written_narrative(block, scores(-1.0, 2.0), {}, {})
    assert str(refused.value) == "score:mix:gwp is declared positive and is -1.0"


def test_a_typed_number_is_no_refusal_when_writing() -> None:
    block = narrative(body="Coal is {{share:mix:coal}} and 40% of the mix.")
    written, check = written_narrative(block, shares(), {}, {})
    assert written.pinned == {"share:mix:coal": 40.0}
    assert check.bare_numbers[0].matches == ["share:mix:coal"]
    assert check.staleness == "none"


def test_a_figure_moved_by_a_twentieth_is_a_review_naming_both_values() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.", pinned={"score:mix:gwp": 10.0})
    check = verify_narrative(block, scores(10.5), {}, {})
    assert [figure.grade for figure in moved_figures(block.pinned, scores(10.5))] == ["review"]
    assert check.staleness == "review"
    assert check.moved == [
        MovedFigure(key="score:mix:gwp", pinned=10.0, current=10.5, unit="kg", grade="review")
    ]
    assert moved_lines(check.moved, check.moved_sources, "en") == [
        "score:mix:gwp 10.0 kg → 10.5 kg"
    ]


def test_a_pinned_figure_the_report_answers_not_is_broken_and_named() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.", pinned={"score:mix:gwp": 10.0})
    check = verify_narrative(block, {}, {}, {})
    assert check.staleness == "broken"
    assert check.moved == [
        MovedFigure(key="score:mix:gwp", pinned=10.0, current=None, unit=None, grade="broken")
    ]
    assert moved_lines(check.moved, check.moved_sources, "en") == [
        "score:mix:gwp 10.0 → does not resolve"
    ]


def test_a_figure_that_stayed_is_no_moved_figure() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.", pinned={"score:mix:gwp": 10.0})
    check = verify_narrative(block, scores(10.05), {}, {})
    assert moved_figures(block.pinned, scores(10.05)) == []
    assert check.staleness == "none"
    assert moved_lines(check.moved, check.moved_sources, "en") == []


def test_a_source_rebased_onto_another_hash_is_named_with_both_hashes() -> None:
    block = narrative(pinned_hashes={"mix": "a" * 64})
    check = verify_narrative(block, scores(), {"mix": "b" * 64}, {})
    assert moved_sources(block.pinned_hashes, {"mix": "b" * 64}, {}, {}) == [
        MovedSource(alias="mix", pinned_hash="a" * 64, current_hash="b" * 64)
    ]
    assert check.moved_sources == [
        MovedSource(alias="mix", pinned_hash="a" * 64, current_hash="b" * 64)
    ]
    assert moved_lines(check.moved, check.moved_sources, "en") == [
        "mix aaaaaaaaaaaa → bbbbbbbbbbbb"
    ]


def test_a_source_the_report_holds_not_has_no_current_hash() -> None:
    moved = moved_sources({"mix": "a" * 64, "mix_2": "b" * 64}, {"mix_2": "b" * 64}, {}, {})
    assert moved == [MovedSource(alias="mix", pinned_hash="a" * 64, current_hash=None)]


def test_a_narrative_whose_cited_source_counts_other_stages_grades_review() -> None:
    block = narrative(
        body="The score is {{score:mix:gwp}}.",
        pinned={"score:mix:gwp": 10.0},
        pinned_hashes={"mix": "a" * 64},
        pinned_sources={"mix": PinnedSource()},
    )
    current = {"mix": PinnedSource(stages=["C1"])}
    check = verify_narrative(block, scores(10.01), {"mix": "a" * 64}, current)
    assert check.moved == []
    assert check.staleness == "review"
    assert check.moved_sources == [
        MovedSource(
            alias="mix",
            pinned_hash="a" * 64,
            current_hash="a" * 64,
            counts_other_stages=True,
        )
    ]
    assert moved_lines(check.moved, check.moved_sources, "en") == ["mix counts other stages"]
    back = verify_narrative(
        block, scores(10.01), {"mix": "a" * 64}, {"mix": block.pinned_sources["mix"]}
    )
    assert back.staleness == "none"
    assert back.moved_sources == []


def test_a_narrative_source_counting_the_same_stages_in_another_order_grades_nothing() -> None:
    block = narrative(
        body="The score is {{score:mix:gwp}}.",
        pinned={"score:mix:gwp": 10.0},
        pinned_hashes={"mix": "a" * 64},
        pinned_sources={"mix": PinnedSource(stages=["C1", "D"])},
    )
    current = {"mix": PinnedSource(stages=["D", "C1"])}
    check = verify_narrative(block, scores(10.01), {"mix": "a" * 64}, current)
    assert check.staleness == "none"
    assert check.moved_sources == []


def test_a_narrative_pin_without_pinned_sources_grades_as_it_did() -> None:
    block = narrative(
        body="The score is {{score:mix:gwp}}.",
        pinned={"score:mix:gwp": 10.0},
        pinned_hashes={"mix": "a" * 64},
    )
    current = {"mix": PinnedSource(stages=["C1"])}
    check = verify_narrative(block, scores(10.01), {"mix": "a" * 64}, current)
    assert check.staleness == "none"
    assert check.moved_sources == []


def report_document() -> ReportDocument:
    return ReportDocument(
        id=uuid.UUID(int=7),
        title="Study",
        sources=[
            SourceRef(alias="mix", product_system_id=uuid.UUID(int=1), content_hash="a" * 64),
            SourceRef(alias="mix_2", product_system_id=uuid.UUID(int=2), content_hash="b" * 64),
        ],
        groups=[
            NamedGroup(
                id="rollups",
                title="Roll-ups",
                blocks=[
                    RollupBlock(
                        id="rollup", aliases=["mix", "mix_2"], method_id="gwp", by="source"
                    ),
                    SourceTableBlock(id="sources"),
                ],
            )
        ],
    )


def test_the_aliases_a_narrative_cites_are_its_scores_and_the_blocks_it_names() -> None:
    block = narrative(
        body="{{score:mix:gwp}}, {{total:rollup}} and {{share:gone:coal}}",
        pinned_hashes={"mix": "a" * 64},
    )
    assert cited_aliases(report_document(), block.body) == ["mix", "mix_2"]


def test_a_meta_ref_reaches_its_own_alias() -> None:
    block = narrative(body="{{meta:mix:año}} and {{meta:mix_2:norma}}")
    assert cited_aliases(report_document(), block.body) == ["mix", "mix_2"]


def test_the_instructions_name_the_meta_form_as_a_source_s_metadata() -> None:
    from ecosemantic.mcp.server import INSTRUCTIONS

    assert "{{meta:<alias>:<key>}}" in INSTRUCTIONS
    assert "a source's metadata" in INSTRUCTIONS


def test_the_instructions_name_the_param_form_beside_the_metadata_form() -> None:
    from ecosemantic.mcp.server import INSTRUCTIONS

    assert "{{meta:<alias>:<key>}}" in INSTRUCTIONS
    assert "{{param:<alias>:<name>}}" in INSTRUCTIONS


def test_the_instructions_name_the_stage_matrix_ref_forms() -> None:
    from ecosemantic.mcp.server import INSTRUCTIONS

    assert "part:<block>:<method_id>:<stage_key>" in INSTRUCTIONS
    assert "total:<block>:<method_id>" in INSTRUCTIONS


def test_the_instructions_states_that_an_input_category_takes_in_a_positive_amount() -> None:
    from ecosemantic.mcp.server import INSTRUCTIONS

    assert (
        "A category of direction input states what is taken in as a positive amount, so a net "
        "is a difference or the method's own total."
    ) in INSTRUCTIONS


def test_a_sum_with_a_category_counted_against_names_it_and_the_peer() -> None:
    removals = held("score:mix:removals", 10.0).model_copy(
        update={"counted_against": "Biogenic emissions"}
    )
    fossil = held("score:mix:fossil", 5.0)
    values = {removals.key: removals, fossil.key: fossil}
    term = parse_term("sum(score:mix:removals,score:mix:fossil)")
    why = unresolved(term, values)
    assert why is not None
    assert why.cause == "figure_unstated"
    assert why.reason == (
        "sum(score:mix:removals,score:mix:fossil) adds score:mix:removals, which states what "
        "is taken up and which Biogenic emissions counts as negative; take the difference of "
        "the two, or cite Biogenic emissions"
    )
    difference = parse_term("difference(score:mix:removals,score:mix:fossil)")
    assert unresolved(difference, values) is None


def test_a_sum_of_removals_alone_stays_as_it_is() -> None:
    one = held("score:mix:removals_one", 10.0)
    two = held("score:mix:removals_two", 5.0)
    term = parse_term("sum(score:mix:removals_one,score:mix:removals_two)")
    assert unresolved(term, {one.key: one, two.key: two}) is None


def test_unresolved_answers_a_missing_value_its_own_cause_and_reason() -> None:
    term = parse_term("score:mix:gwp")
    missing = MissingValue(
        key="score:mix:gwp", cause="source_unread", reason="mix is system_missing"
    )
    why = unresolved(term, {"score:mix:gwp": missing})
    assert why is not None
    assert (why.cause, why.reason) == ("source_unread", "mix is system_missing")
    with pytest.raises(Invalid) as refused:
        term_value(term, {"score:mix:gwp": missing}, "en")
    assert str(refused.value) == "mix is system_missing"


def test_term_value_answers_a_cited_text_keyed_by_the_term_text() -> None:
    term = parse_term("meta:base:norma")
    value = CitedText(key="meta:base:norma", text="ISO 14067:2018")
    assert term_value(term, {"meta:base:norma": value}, "en") == CitedText(
        key="meta:base:norma", text="ISO 14067:2018"
    )


def test_printed_value_prints_a_text_as_it_stands_in_both_languages() -> None:
    text = CitedText(key="meta:base:norma", text="ISO 14067:2018")
    figure = held("score:mix:gwp", 4.5, "kg")
    assert printed_value(text, 3, "en") == "ISO 14067:2018"
    assert printed_value(text, 3, "es") == "ISO 14067:2018"
    assert printed_value(figure, 3, "en") == rendered(4.5, "kg", 3, "en")
    assert printed_value(figure, 3, "es") == rendered(4.5, "kg", 3, "es")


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
def test_printed_value_prints_a_metadata_number_in_the_report_language(
    value: int | float | str, english: str, spanish: str
) -> None:
    number = value if isinstance(value, (int, float)) else None
    text = value if isinstance(value, str) else json.dumps(value)
    held = CitedText(key="meta:base:value", text=text, number=number)
    assert printed_value(held, 3, "en") == english
    assert printed_value(held, 3, "es") == spanish


def test_term_value_keeps_a_metadata_number_for_printing() -> None:
    term = parse_term("meta:base:grade")
    value = CitedText(key="meta:base:grade", text="1.5", number=1.5)
    resolved = term_value(term, {"meta:base:grade": value}, "es")
    assert resolved == value


def test_a_metadata_number_pinned_under_en_grades_none_when_read_under_es() -> None:
    block = narrative(body="The grade is {{meta:base:grade}}.")
    value = CitedText(key="meta:base:grade", text=json.dumps(1.5), number=1.5)
    written, _ = written_narrative(block, {"meta:base:grade": value}, {}, {})
    assert written.pinned == {"meta:base:grade": "1.5"}
    assert printed_value(value, 3, "es") == "1,5"
    assert grade_staleness(written.pinned, {"meta:base:grade": value}) == "none"


def test_a_meta_term_renders_its_text_in_the_prose() -> None:
    block = narrative(body="The standard is {{meta:base:norma}}.")
    values = {"meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2018")}
    check = verify_narrative(block, values, {}, {})
    assert check.rendered == "The standard is ISO 14067:2018."
    assert check.terms == values


def test_a_missing_value_leaves_the_narrative_undrawn_and_names_its_cause() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.")
    values = {
        "score:mix:gwp": MissingValue(
            key="score:mix:gwp", cause="source_unread", reason="mix is system_missing"
        )
    }
    check = verify_narrative(block, values, {}, {})
    assert check.rendered is None
    assert check.missing == ["score:mix:gwp: mix is system_missing"]
    assert check.causes == ["source_unread"]


def test_a_rank_over_a_cited_text_is_an_error() -> None:
    block = narrative(
        body="The standard is {{meta:base:norma}} and the score is {{score:mix:gwp}}.",
        ranks=[RankClaim(order="ascending", terms=["meta:base:norma", "score:mix:gwp"])],
    )
    values = {
        "meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2018"),
        "score:mix:gwp": held("score:mix:gwp", 4.5),
    }
    check = verify_narrative(block, values, {}, {})
    assert check.claim_errors == ["meta:base:norma is a text, which takes no rank"]


def test_a_sign_over_a_cited_text_is_an_error() -> None:
    block = narrative(
        body="The standard is {{meta:base:norma}}.",
        signs=[SignClaim(term="meta:base:norma", sign="positive")],
    )
    values = {"meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2018")}
    check = verify_narrative(block, values, {}, {})
    assert check.claim_errors == ["meta:base:norma is a text, which takes no sign"]


def test_two_differing_texts_grade_review_and_equal_ones_none() -> None:
    moved = moved_figures(
        {"meta:base:norma": "ISO 14067:2018"},
        {"meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2025")},
    )
    assert moved == [
        MovedFigure(
            key="meta:base:norma",
            pinned="ISO 14067:2018",
            current="ISO 14067:2025",
            unit=None,
            grade="review",
        )
    ]
    assert (
        moved_figures(
            {"meta:base:norma": "ISO 14067:2018"},
            {"meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2018")},
        )
        == []
    )


def test_a_text_where_a_number_stood_or_the_other_way_grades_rewrite() -> None:
    text = CitedText(key="meta:base:norma", text="ISO 14067:2018")
    figure = held("meta:base:norma", 2018.0)
    assert [
        one.grade for one in moved_figures({"meta:base:norma": 2018.0}, {"meta:base:norma": text})
    ] == ["rewrite"]
    assert [
        one.grade
        for one in moved_figures({"meta:base:norma": "ISO 14067:2018"}, {"meta:base:norma": figure})
    ] == ["rewrite"]


def test_bare_numbers_matches_figures_alone_and_no_cited_text() -> None:
    values = {"meta:base:norma": CitedText(key="meta:base:norma", text="2018")}
    assert bare_numbers("2018 was typed.", values) == [
        BareNumberFinding(text="2018", start=0, value=2018.0, matches=[])
    ]


def test_a_ref_to_a_block_the_document_holds_not_cites_no_source() -> None:
    block = narrative(body="{{total:missing}} and {{score:mix_2:gwp}}")
    assert cited_aliases(report_document(), block.body) == ["mix_2"]


def test_written_narrative_pins_the_hashes_it_is_given() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.")
    written, check = written_narrative(block, scores(), {"mix": "a" * 64}, {})
    assert written.pinned_hashes == {"mix": "a" * 64}
    assert check.moved_sources == []


@pytest.mark.parametrize(
    ("body", "fault"),
    [
        ("**bold** text", "line 1, column 1: an asterisk"),
        ("an *italic* word", "line 1, column 4: an asterisk"),
        ("a `code` word", "line 1, column 3: a backtick"),
        ("el _énfasis_ aquí", "line 1, column 4: an underscore at a word's edge"),
        ("see [the page](https://x.example)", "line 1, column 5: a link"),
        ("# Heading", "line 1, column 1: a heading"),
        ("> quoted", "line 1, column 1: a quote"),
        ("- item", "line 1, column 1: a list item"),
        ("+ item", "line 1, column 1: a list item"),
        ("one\ntwo", "line 1, column 4: a single line break"),
        ("one\n\n\ntwo", "line 1, column 4: more than one blank line"),
    ],
)
def test_a_narrative_holding_markdown_is_refused_naming_its_fault(body: str, fault: str) -> None:
    with pytest.raises(Invalid) as refused:
        written_narrative(narrative(body=body), scores(), {}, {})
    assert str(refused.value) == f"{fault}. {PROSE_RULE}"


@pytest.mark.parametrize(
    "body",
    [
        "variante_fisica holds {{score:base:m_x|2}}",
        "a\n\nb",
        "the score is {{score:mix:gwp}} with {{score:mix_2:gwp}}",
        "1 - 2",
    ],
)
def test_plain_prose_holds_no_fault(body: str) -> None:
    assert prose_fault(body) is None


def test_a_side_states_both_what_it_leaves_out_and_what_it_does_with_avoided_products() -> None:
    term = parse_term("sum(score:a:gwp,score:b:gwp)")
    values = {
        "score:a:gwp": PlaceholderValue(
            key="score:a:gwp",
            value=1.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="a",
                    stages_out=["C4"],
                    counted=["A1-A3"],
                    counts_avoided=True,
                    separates_avoided=False,
                )
            ],
        ),
        "score:b:gwp": PlaceholderValue(
            key="score:b:gwp",
            value=2.0,
            unit="kg",
            method_id="gwp",
            family="database, IPCC 2021",
            sides=[
                Side(
                    source="b",
                    stages_out=[],
                    counted=["A1-A3", "C4"],
                    counts_avoided=False,
                    separates_avoided=True,
                )
            ],
        ),
    }
    why = unresolved(term, values)
    assert why is not None
    assert why.reason == (
        f"{term.text} joins two sources that count differently: "
        "a leaves out C4 and counts its avoided products, b reports its avoided products separately"
    )


def test_a_narrative_source_reporting_avoided_products_separately_grades_review() -> None:
    block = narrative(
        body="The score is {{score:mix:gwp}}.",
        pinned={"score:mix:gwp": 10.0},
        pinned_hashes={"mix": "a" * 64},
        pinned_sources={"mix": PinnedSource(avoided_products=False, stages=[])},
    )
    current = {"mix": PinnedSource(avoided_products=True, stages=[])}
    check = verify_narrative(block, scores(10.0), {"mix": "a" * 64}, current)
    assert check.staleness == "review"
    assert check.moved_sources == [
        MovedSource(
            alias="mix",
            pinned_hash="a" * 64,
            current_hash="a" * 64,
            counts_other_stages=True,
        )
    ]
