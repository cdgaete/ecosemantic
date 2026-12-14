from __future__ import annotations

import uuid

import pytest

from ecosemantic.compute.narrative import (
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
    term_value,
    unresolved,
    verify_narrative,
    written_narrative,
)
from ecosemantic.compute.reports import (
    BareNumberFinding,
    MovedFigure,
    MovedSource,
    PlaceholderValue,
    moved_lines,
    rendered,
    significant,
)
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import (
    NamedGroup,
    NarrativeBlock,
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


@pytest.mark.parametrize(
    "ref",
    [
        "score:Mix:gwp",
        "score:mix:gwp-100",
        "score:mix",
        "total:Rollup",
        "part:parts:Coal",
        "share:parts",
        "sum:parts",
        "",
    ],
)
def test_a_ref_no_form_answers_is_refused_naming_the_form_it_takes(ref: str) -> None:
    with pytest.raises(Invalid, match="is no ref; a ref takes the form score:"):
        parse_ref(ref)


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


def test_an_operator_takes_two_refs() -> None:
    with pytest.raises(Invalid, match="takes 3 refs and an operator takes two"):
        parse_term("sum(total:a,total:b,total:c)")
    with pytest.raises(Invalid, match="takes 1 refs and an operator takes two"):
        parse_term("sum(total:a)")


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
    assert significant(1234.5, 3) == "1230"
    assert significant(0.012345, 3) == "0.0123"
    assert significant(1.5e-5, 3) == "1.50e-05"
    assert significant(0.0, 3) == "0"
    assert significant(-7.0, 2) == "-7.0"
    assert significant(1.5e6, 4) == "1.500e+06"


def test_a_figure_is_rendered_with_its_unit() -> None:
    assert rendered(12.34, "%", 3) == "12.3%"
    assert rendered(1.2, "pp", 2) == "1.2 pp"
    assert rendered(2.1, "×", 3) == "2.10×"
    assert rendered(1.234, "kg", 3) == "1.23 kg"


def held(key: str, figure: float, unit: str = "kg", method_id: str = "gwp100") -> PlaceholderValue:
    return PlaceholderValue(key=key, value=figure, unit=unit, method_id=method_id)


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
) -> NarrativeBlock:
    return NarrativeBlock(
        id="prose",
        body=body,
        declared_ranks=ranks or [],
        declared_signs=signs or [],
        pinned=pinned or {},
        pinned_hashes=pinned_hashes or {},
    )


def test_a_sum_of_scores_adds_them_in_their_unit() -> None:
    term = parse_term("sum(score:mix:gwp,score:mix_2:gwp)")
    assert unresolved(term, scores()) is None
    assert term_value(term, scores()) == held(term.text, 5.5)


def test_a_sum_of_shares_is_a_share() -> None:
    term = parse_term("sum(share:mix:coal,share:mix:gas)")
    assert term_value(term, shares()) == held(term.text, 100.0, "%")


def test_a_difference_of_scores_is_in_their_unit() -> None:
    term = parse_term("difference(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(5.0, 2.0)) == held(term.text, 3.0)


def test_a_difference_of_shares_is_in_percentage_points() -> None:
    term = parse_term("difference(share:mix:coal,share:mix:gas)")
    assert term_value(term, shares()) == held(term.text, -20.0, "pp")


def test_a_percent_is_the_second_operand_as_a_share_of_the_first() -> None:
    term = parse_term("percent(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(2.0, 8.0)) == held(term.text, 25.0, "%")


def test_a_change_is_the_second_operand_against_the_first() -> None:
    term = parse_term("change(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(2.0, 3.0)) == held(term.text, 50.0, "%")
    assert term_value(term, scores(-2.0, -3.0)) == held(term.text, -50.0, "%")


def test_a_factor_is_the_ratio_of_the_operands() -> None:
    term = parse_term("factor(score:mix:gwp,score:mix_2:gwp)")
    assert term_value(term, scores(4.0, 2.0)) == held(term.text, 2.0, "×")


@pytest.mark.parametrize(
    ("text", "values", "reason"),
    [
        (
            "score:mix:gwp",
            {},
            "the report holds no value for score:mix:gwp",
        ),
        (
            "sum(score:mix:gwp,score:mix_2:gwp)",
            {
                "score:mix:gwp": held("score:mix:gwp", 1.0),
                "score:mix_2:gwp": held("score:mix_2:gwp", 1.0, method_id="recipe"),
            },
            "sum(score:mix:gwp,score:mix_2:gwp) joins operands of two methods: gwp100, recipe",
        ),
        (
            "sum(share:mix:coal,score:mix:gwp)",
            {**shares(), **scores()},
            "sum(share:mix:coal,score:mix:gwp) takes the sum of a share and a value that is no "
            "share",
        ),
        (
            "difference(score:mix:gwp,share:mix:coal)",
            {**shares(), **scores()},
            "difference(score:mix:gwp,share:mix:coal) takes the difference of a share and a "
            "value that is no share",
        ),
        (
            "percent(share:mix:coal,share:mix:gas)",
            shares(),
            "percent(share:mix:coal,share:mix:gas) takes the percent of a share",
        ),
        (
            "change(share:mix:coal,share:mix:gas)",
            shares(),
            "change(share:mix:coal,share:mix:gas) takes the change of a share",
        ),
        (
            "factor(score:mix:gwp,share:mix:coal)",
            {**shares(), **scores()},
            "factor(score:mix:gwp,share:mix:coal) takes the factor of a share",
        ),
        (
            "percent(score:mix:gwp,score:mix_2:gwp)",
            scores(2.0, 0.0),
            "percent(score:mix:gwp,score:mix_2:gwp) divides by zero",
        ),
        (
            "change(score:mix:gwp,score:mix_2:gwp)",
            scores(0.0, 3.0),
            "change(score:mix:gwp,score:mix_2:gwp) divides by zero",
        ),
        (
            "factor(score:mix:gwp,score:mix_2:gwp)",
            scores(3.0, 0.0),
            "factor(score:mix:gwp,score:mix_2:gwp) divides by zero",
        ),
    ],
)
def test_a_term_that_does_not_resolve_names_why(
    text: str, values: dict[str, PlaceholderValue], reason: str
) -> None:
    term = parse_term(text)
    assert unresolved(term, values) == reason
    with pytest.raises(Invalid) as refused:
        term_value(term, values)
    assert str(refused.value) == reason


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
    check = verify_narrative(block, shares(), {})
    assert check.rendered == "Coal is 40.0% and the difference is -20.0 pp."
    assert check.terms == {
        "share:mix:coal": held("share:mix:coal", 40.0, "%"),
        "difference(share:mix:coal,share:mix:gas)": held(
            "difference(share:mix:coal,share:mix:gas)", -20.0, "pp"
        ),
    }
    assert check.missing == []
    assert check.staleness == "none"
    assert check.open_points == []


def test_a_narrative_with_a_missing_term_renders_not_and_is_broken() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.")
    check = verify_narrative(block, {}, {})
    assert check.rendered is None
    assert check.terms == {}
    assert check.missing == ["score:mix:gwp: the report holds no value for score:mix:gwp"]
    assert check.staleness == "broken"
    assert check.open_points == check.missing


def test_a_typed_number_is_an_open_point_naming_what_it_matches() -> None:
    block = narrative(body="The score is {{score:mix:gwp}} and 12.3 kg was typed.")
    values = {"score:mix:gwp": held("score:mix:gwp", 12.34)}
    check = verify_narrative(block, values, {})
    assert check.open_points == [
        "the number 12.3 at 35 is typed, not cited; it matches score:mix:gwp"
    ]
    assert check.staleness == "none"


def test_a_contradicted_claim_makes_the_narrative_a_rewrite() -> None:
    block = narrative(
        ranks=[RankClaim(order="descending", terms=["score:mix:gwp", "score:mix_2:gwp"])]
    )
    check = verify_narrative(block, scores(1.0, 2.0), {})
    assert check.claim_errors == [
        "the declared descending order of score:mix:gwp, score:mix_2:gwp does not hold: 1.0, 2.0"
    ]
    assert check.staleness == "rewrite"
    assert check.open_points == check.claim_errors


def test_written_narrative_pins_each_term_and_grades_none() -> None:
    block = narrative(body="Coal is {{share:mix:coal}} and the total is {{total:rollup}}.")
    values = {**shares(40.0, 60.0), "total:rollup": held("total:rollup", 120.0)}
    written, check = written_narrative(block, values, {})
    assert written.pinned == {"share:mix:coal": 40.0, "total:rollup": 120.0}
    assert written.body == block.body
    assert check.rendered == "Coal is 40.0% and the total is 120 kg."
    assert check.staleness == "none"


def test_written_narrative_refuses_a_missing_ref() -> None:
    block = narrative(body="Coal is {{share:mix:coal}}.")
    with pytest.raises(Invalid) as refused:
        written_narrative(block, {}, {})
    assert str(refused.value) == "share:mix:coal: the report holds no value for share:mix:coal"


def test_written_narrative_refuses_a_contradicted_claim() -> None:
    block = narrative(signs=[SignClaim(term="score:mix:gwp", sign="positive")])
    with pytest.raises(Invalid) as refused:
        written_narrative(block, scores(-1.0, 2.0), {})
    assert str(refused.value) == "score:mix:gwp is declared positive and is -1.0"


def test_a_typed_number_is_no_refusal_when_writing() -> None:
    block = narrative(body="Coal is {{share:mix:coal}} and 40% of the mix.")
    written, check = written_narrative(block, shares(), {})
    assert written.pinned == {"share:mix:coal": 40.0}
    assert check.bare_numbers[0].matches == ["share:mix:coal"]
    assert check.staleness == "none"


def test_a_figure_moved_by_a_twentieth_is_a_review_naming_both_values() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.", pinned={"score:mix:gwp": 10.0})
    check = verify_narrative(block, scores(10.5), {})
    assert [figure.grade for figure in moved_figures(block.pinned, scores(10.5))] == ["review"]
    assert check.staleness == "review"
    assert check.moved == [
        MovedFigure(key="score:mix:gwp", pinned=10.0, current=10.5, unit="kg", grade="review")
    ]
    assert moved_lines(check) == ["score:mix:gwp 10.0 kg → 10.5 kg"]


def test_a_pinned_figure_the_report_answers_not_is_broken_and_named() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.", pinned={"score:mix:gwp": 10.0})
    check = verify_narrative(block, {}, {})
    assert check.staleness == "broken"
    assert check.moved == [
        MovedFigure(key="score:mix:gwp", pinned=10.0, current=None, unit=None, grade="broken")
    ]
    assert moved_lines(check) == ["score:mix:gwp 10.0 → does not resolve"]


def test_a_figure_that_stayed_is_no_moved_figure() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.", pinned={"score:mix:gwp": 10.0})
    check = verify_narrative(block, scores(10.05), {})
    assert moved_figures(block.pinned, scores(10.05)) == []
    assert check.staleness == "none"
    assert moved_lines(check) == []


def test_a_source_rebased_onto_another_hash_is_named_with_both_hashes() -> None:
    block = narrative(pinned_hashes={"mix": "a" * 64})
    check = verify_narrative(block, scores(), {"mix": "b" * 64})
    assert moved_sources(block.pinned_hashes, {"mix": "b" * 64}) == [
        MovedSource(alias="mix", pinned_hash="a" * 64, current_hash="b" * 64)
    ]
    assert check.moved_sources == [
        MovedSource(alias="mix", pinned_hash="a" * 64, current_hash="b" * 64)
    ]
    assert moved_lines(check) == ["mix aaaaaaaaaaaa → bbbbbbbbbbbb"]


def test_a_source_the_report_holds_not_has_no_current_hash() -> None:
    moved = moved_sources({"mix": "a" * 64, "mix_2": "b" * 64}, {"mix_2": "b" * 64})
    assert moved == [MovedSource(alias="mix", pinned_hash="a" * 64, current_hash=None)]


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
    assert cited_aliases(report_document(), block) == ["mix", "mix_2"]


def test_a_ref_to_a_block_the_document_holds_not_cites_no_source() -> None:
    block = narrative(body="{{total:missing}} and {{score:mix_2:gwp}}")
    assert cited_aliases(report_document(), block) == ["mix_2"]


def test_written_narrative_pins_the_hashes_it_is_given() -> None:
    block = narrative(body="The score is {{score:mix:gwp}}.")
    written, check = written_narrative(block, scores(), {"mix": "a" * 64})
    assert written.pinned_hashes == {"mix": "a" * 64}
    assert check.moved_sources == []
