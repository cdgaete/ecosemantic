from __future__ import annotations

import pytest

from ecosemantic.compute.reports import (
    CitedText,
    MissingValue,
    MovedSource,
    PlaceholderValue,
)
from ecosemantic.compute.titles import TitleRead, cites, pins_of, title_of
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import PinnedSource, TitlePins

TITLE = "Electricidad y extracción suman el {{sum(share:c:power,share:c:mine)|3}}"


def held(key: str, value: float, unit: str = "%") -> PlaceholderValue:
    return PlaceholderValue(
        key=key, value=value, unit=unit, method_id="gwp100", family="database, method"
    )


def shares(power: float = 40.0, mine: float = 28.5) -> dict[str, PlaceholderValue]:
    return {
        "share:c:power": held("share:c:power", power),
        "share:c:mine": held("share:c:mine", mine),
    }


def test_a_title_citing_a_sum_prints_it_in_the_languages_notation() -> None:
    spanish = title_of(TITLE, shares(), None, {}, {}, "es")
    english = title_of(TITLE, shares(), None, {}, {}, "en")
    assert spanish.printed == "Electricidad y extracción suman el 68,5\u202f%"
    assert english.printed == "Electricidad y extracción suman el 68.5\u202f%"
    assert spanish.staleness == "none"


def test_a_title_prints_each_figure_with_the_digits_its_term_names() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 4.158, "kg")}
    read = title_of("A {{score:mix:gwp|2}} B {{score:mix:gwp|5}}", values, None, {}, {}, "en")
    assert read.printed == "A 4.2 kg B 4.1580 kg"


def test_a_title_figure_moved_five_percent_grades_review_and_fifty_rewrite() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 105.0, "kg")}
    closer = title_of(
        "Total {{score:mix:gwp}}",
        values,
        TitlePins(figures={"score:mix:gwp": 100.0}, hashes={}),
        {},
        {},
        "en",
    )
    assert closer.staleness == "review"
    assert [figure.grade for figure in closer.moved] == ["review"]
    values = {"score:mix:gwp": held("score:mix:gwp", 150.0, "kg")}
    farther = title_of(
        "Total {{score:mix:gwp}}",
        values,
        TitlePins(figures={"score:mix:gwp": 100.0}, hashes={}),
        {},
        {},
        "en",
    )
    assert farther.staleness == "rewrite"


def test_a_source_rebased_under_a_still_title_answers_moved_sources() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 105.0, "kg")}
    read = title_of(
        "Total {{score:mix:gwp}}",
        values,
        TitlePins(figures={"score:mix:gwp": 105.0}, hashes={"mix": "a" * 64}),
        {"mix": "b" * 64},
        {},
        "en",
    )
    assert read.staleness == "none"
    assert read.moved == []
    assert read.moved_sources == [
        MovedSource(alias="mix", pinned_hash="a" * 64, current_hash="b" * 64)
    ]


def test_a_title_whose_source_counts_other_stages_grades_review() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 10.01, "kg")}
    pins = TitlePins(
        figures={"score:mix:gwp": 10.0},
        hashes={"mix": "a" * 64},
        sources={"mix": PinnedSource()},
    )
    current = {"mix": PinnedSource(stages=["C1"])}
    read = title_of("Total {{score:mix:gwp}}", values, pins, {"mix": "a" * 64}, current, "en")
    assert read.moved == []
    assert read.staleness == "review"
    assert read.moved_sources == [
        MovedSource(
            alias="mix",
            pinned_hash="a" * 64,
            current_hash="a" * 64,
            counts_other_stages=True,
        )
    ]
    back = title_of("Total {{score:mix:gwp}}", values, pins, {"mix": "a" * 64}, pins.sources, "en")
    assert back.staleness == "none"
    assert back.moved_sources == []


def test_a_title_source_counting_the_same_stages_in_another_order_grades_nothing() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 10.01, "kg")}
    pins = TitlePins(
        figures={"score:mix:gwp": 10.0},
        hashes={"mix": "a" * 64},
        sources={"mix": PinnedSource(stages=["C1", "D"])},
    )
    current = {"mix": PinnedSource(stages=["D", "C1"])}
    read = title_of("Total {{score:mix:gwp}}", values, pins, {"mix": "a" * 64}, current, "en")
    assert read.staleness == "none"
    assert read.moved_sources == []


def test_a_title_pin_without_sources_grades_as_it_did() -> None:
    values = {"score:mix:gwp": held("score:mix:gwp", 10.01, "kg")}
    pins = TitlePins(figures={"score:mix:gwp": 10.0}, hashes={"mix": "a" * 64})
    current = {"mix": PinnedSource(stages=["C1"])}
    read = title_of("Total {{score:mix:gwp}}", values, pins, {"mix": "a" * 64}, current, "en")
    assert read.staleness == "none"
    assert read.moved_sources == []


def test_a_title_citing_nothing_is_itself_and_no_finding() -> None:
    read = title_of("Resultados 2024", {}, None, {}, {}, "es")
    assert read == TitleRead(
        printed="Resultados 2024", missing=[], causes=[], staleness="none", moved=[]
    )
    assert cites("Resultados 2024") is False


def test_an_unknown_term_is_named_and_leaves_the_title_unprinted() -> None:
    title = "Suman {{total:uno}} y {{total:dos}}"
    read = title_of(title, {}, None, {}, {}, "es")
    assert read.printed is None
    assert read.staleness == "broken"
    assert read.causes == ["figure_missing"]
    assert read.missing == [
        "total:uno: the report holds no value for total:uno",
        "total:dos: the report holds no value for total:dos",
    ]
    with pytest.raises(Invalid) as refused:
        pins_of(title, {}, {}, {}, "en")
    assert str(refused.value) == (
        "total:uno: the report holds no value for total:uno; "
        "total:dos: the report holds no value for total:dos"
    )


def test_a_title_with_an_unclosed_placeholder_is_refused() -> None:
    with pytest.raises(Invalid, match="closed with no"):
        title_of("Total {{score:mix:gwp", {}, None, {}, {}, "en")


def test_a_title_prints_a_cited_text_in_both_languages() -> None:
    values = {"meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2018")}
    for language in ("en", "es"):
        read = title_of("Norma {{meta:base:norma}}", values, None, {}, {}, language)
        assert read.printed == "Norma ISO 14067:2018"
        assert read.staleness == "none"


def test_pins_of_pins_a_cited_text_as_a_text() -> None:
    values = {"meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2018")}
    pins = pins_of("Norma {{meta:base:norma}}", values, {"base": "a" * 64}, {}, "en")
    assert pins.figures == {"meta:base:norma": "ISO 14067:2018"}
    assert isinstance(pins.figures["meta:base:norma"], str)


def test_a_title_whose_text_changed_grades_review() -> None:
    values = {"meta:base:norma": CitedText(key="meta:base:norma", text="ISO 14067:2025")}
    pins = TitlePins(figures={"meta:base:norma": "ISO 14067:2018"}, hashes={})
    read = title_of("Norma {{meta:base:norma}}", values, pins, {}, {}, "en")
    assert read.staleness == "review"
    assert [(figure.grade, figure.unit) for figure in read.moved] == [("review", None)]
    assert read.printed == "Norma ISO 14067:2025"


def test_a_missing_metadata_value_leaves_the_title_unprinted_with_its_reason() -> None:
    values = {
        "meta:base:norma": MissingValue(
            key="meta:base:norma", cause="metadata_missing", reason="base holds no norma"
        )
    }
    read = title_of("Norma {{meta:base:norma}}", values, None, {}, {}, "en")
    assert read.printed is None
    assert read.missing == ["meta:base:norma: base holds no norma"]
    assert read.causes == ["metadata_missing"]
