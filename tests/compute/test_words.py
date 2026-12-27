from __future__ import annotations

import inspect
import string
from typing import get_args

import pytest

from ecosemantic.compute import words
from ecosemantic.compute.words import (
    WORDS,
    WordKey,
    printed_amount,
    printed_change,
    printed_distribution_share,
    printed_literal,
    printed_number,
    printed_share,
    printed_signed,
    printed_tick,
    rendered,
    report_words,
    said,
)
from ecosemantic.ports.reports import Language


def fields_of(template: str) -> set[str]:
    return {field for _, field, _, _ in string.Formatter().parse(template) if field is not None}


def test_every_word_holds_both_languages() -> None:
    assert set(WORDS) == set(get_args(WordKey))
    for key in WORDS:
        assert set(WORDS[key]) == {"en", "es"}
        assert all(WORDS[key][language] for language in ("en", "es"))


def test_both_languages_of_a_sentence_take_the_same_fields() -> None:
    for key in WORDS:
        assert fields_of(WORDS[key]["en"]) == fields_of(WORDS[key]["es"])


def test_said_reads_a_word_in_the_language_named() -> None:
    assert said("table", "es") == "Tabla"
    assert said("draft_version", "en") == "Draft · version"


def test_the_no_stages_line_states_the_fact_with_no_instruction_and_no_markup() -> None:
    assert said("gap_no_stages", "en") == "No process of the model states a life-cycle stage."
    assert said("gap_no_stages", "es") == (
        "Ningún proceso del modelo declara una etapa del ciclo de vida."
    )


@pytest.mark.parametrize(
    ("value", "digits", "language", "printed"),
    [
        (4.9712, 3, "es", "4,97"),
        (4.9712, 3, "en", "4.97"),
        (0.006734, 3, "es", "0,00673"),
        (12345.0, 5, "es", "12\u202f345"),
        (1234.0, 4, "en", "1234"),
        (123456.0, 3, "en", "123\u202f000"),
        (6.64e-07, 3, "es", "6,64\u202f×\u202f10⁻⁷"),
        (6.64e-07, 3, "en", "6.64\u202f×\u202f10⁻⁷"),
        (2.06e6, 3, "es", "2,06\u202f×\u202f10⁶"),
        (0.0, 3, "es", "0"),
        (-0.5, 3, "es", "\u22120,500"),
    ],
)
def test_printed_number_follows_the_language_and_digits(
    value: float, digits: int, language: Language, printed: str
) -> None:
    assert printed_number(value, digits, language) == printed


PRINTERS = {
    "printed_number": lambda language: printed_number(-12.5, 3, language),
    "printed_tick": lambda language: printed_tick(-0.5, 0.5, 1.0, language),
    "printed_signed": lambda language: printed_signed(-2.5, 3, language),
    "printed_change": lambda language: printed_change(-1.0, 1.0, "kg", 3, language),
    "printed_amount": lambda language: printed_amount(-2.5, language),
    "printed_literal": lambda language: printed_literal(-2.5, language),
    "rendered": lambda language: rendered(-2.5, "kg", 3, language),
    "printed_share": lambda language: printed_share(-0.25, language),
    "printed_distribution_share": lambda language: printed_distribution_share(-0.25, language),
}


def test_every_public_printer_prints_a_negative_value_with_a_minus_sign_and_no_hyphen() -> None:
    public = {
        name
        for name, member in vars(words).items()
        if inspect.isfunction(member)
        and member.__module__ == words.__name__
        and not name.startswith("_")
        and name not in ("said", "report_words")
    }
    assert set(PRINTERS) == public
    for language in ("en", "es"):
        for name, printer in PRINTERS.items():
            printed = printer(language)
            assert "\u2212" in printed, name
            assert "-" not in printed, name


def test_printed_number_prints_a_negative_exponent_with_a_superscript_minus() -> None:
    assert printed_number(-1.5e-5, 3, "en") == "\u22121.50\u202f×\u202f10\u207b\u2075"


@pytest.mark.parametrize(
    ("value", "language", "printed"),
    [
        (1.0, "en", "1"),
        (1.0, "es", "1"),
        (2.5, "en", "2.5"),
        (2.5, "es", "2,5"),
        (0.125, "es", "0,125"),
        (0.125, "en", "0.125"),
        (6.64e-07, "en", "6.64\u202f×\u202f10⁻⁷"),
        (6.64e-07, "es", "6,64\u202f×\u202f10⁻⁷"),
    ],
)
def test_printed_amount_drops_trailing_fraction_zeros(
    value: float, language: Language, printed: str
) -> None:
    assert printed_amount(value, language) == printed


@pytest.mark.parametrize(
    ("value", "unit", "digits", "language", "printed"),
    [
        (38.2, "%", 3, "es", "38,2\u202f%"),
        (38.2, "%", 3, "en", "38.2\u202f%"),
        (4.97, "kg CO2-Eq", 3, "en", "4.97 kg CO2-Eq"),
        (1.5, "pp", 2, "es", "1,5 pp"),
        (2.0, "×", 2, "en", "2.0×"),
        (0.87, "-", 3, "es", "0,870"),
        (0.87, "", 3, "es", "0,870"),
        (0.87, "-", 3, "en", "0.870"),
        (0.87, "", 3, "en", "0.870"),
    ],
)
def test_rendered_joins_the_unit_its_way(
    value: float, unit: str, digits: int, language: Language, printed: str
) -> None:
    assert rendered(value, unit, digits, language) == printed


def test_report_words_holds_every_word_in_the_language() -> None:
    words = report_words("es")
    assert (
        words.table,
        words.figure,
        words.contents,
        words.version,
        words.draft_version,
        words.continued,
    ) == (
        "Tabla",
        "Figura",
        "Contenido",
        "versión",
        "Borrador · versión",
        "continuación",
    )


def test_run_other_boundary_names_reported_separately_with_both_choices_as_json() -> None:
    run = '{"avoided_products": false, "stages": []}'
    source = '{"avoided_products": false, "stages": ["materials"]}'
    for language in ("en", "es"):
        text = said(
            "reason_run_other_boundary",
            language,
            run="r",
            run_choice=run,
            source_choice=source,
        )
        assert "reported_separately=" in text
        assert run in text and source in text
        assert " apart" not in text
