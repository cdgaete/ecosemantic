from __future__ import annotations

import math
import uuid

import pytest
from pydantic import ValidationError

from ecosemantic.compute.parameter_table import first_sentence, parameter_rows, spread_words
from ecosemantic.compute.reports import table_values
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.model.entities import Case, Parameter, ProductSystem, Uncertainty
from ecosemantic.ports.reports import ParameterTableBlock
from tests.compute.test_reports import source


def system(
    parameters: list[Parameter], cases: list[Case] | None = None, name: str = "Copper"
) -> ProductSystem:
    return ProductSystem(
        id=uuid.uuid4(),
        name=name,
        database=FIXTURE_DATABASE,
        parameters=parameters,
        cases=cases or [],
    )


def block(**fields: object) -> ParameterTableBlock:
    held: dict[str, object] = {"id": "parameters", "alias": "copper"}
    return ParameterTableBlock(**(held | fields))


def test_a_description_stands_for_its_first_sentence_up_to_a_full_stop_or_colon() -> None:
    description = (
        "Consumo neto de ánodo por balance de cobre: el reparto entre las dos líneas "
        "se calcula con la ley del mineral y el contenido de cobre del ánodo, más el "
        "retorno de chatarra del proceso y el ajuste por humedad del concentrado, "
        "según el modelo de Classen et al. 2009 y los datos de la fundición."
    )
    assert first_sentence(description) == "Consumo neto de ánodo por balance de cobre"
    assert first_sentence("Una frase. Otra frase") == "Una frase"


def test_a_full_stop_inside_parentheses_ends_no_sentence() -> None:
    assert first_sentence("(modelo de Classen et al. 2009)") == "(modelo de Classen et al. 2009)"
    assert first_sentence("Dato (modelo de Classen et al. 2009) luego") == (
        "Dato (modelo de Classen et al. 2009) luego"
    )
    assert first_sentence("Dato (sin cerrar. sigue") == "Dato (sin cerrar. sigue"


def test_a_decimal_point_and_a_text_with_no_mark_end_nothing() -> None:
    assert first_sentence("0.5 kg") == "0.5 kg"
    assert first_sentence("  texto sin marca  ") == "texto sin marca"


def test_a_line_break_ends_a_sentence_and_white_space_after_a_mark_ends_it() -> None:
    assert first_sentence("Primera línea.\nSegunda") == "Primera línea"
    assert first_sentence("sin marca\ncon salto") == "sin marca"
    assert first_sentence("Una frase:\tresto") == "Una frase"
    assert "\n" not in first_sentence("texto\ncon salto")


@pytest.mark.parametrize(
    ("uncertainty", "en", "es"),
    [
        (
            Uncertainty(type="lognormal", params={"loc": math.log(4.0), "scale": 0.15}),
            "lognormal, σ ln 0.15",
            "lognormal, σ ln 0,15",
        ),
        (
            Uncertainty(type="normal", params={"loc": 0.5, "scale": 0.02}),
            "normal, σ 0.02",
            "normal, σ 0,02",
        ),
        (
            Uncertainty(type="triangular", params={"minimum": 5.0, "loc": 45.0, "maximum": 85.0}),
            "triangular, 5 to 85",
            "triangular, 5 a 85",
        ),
        (
            Uncertainty(type="uniform", params={"minimum": 3.0, "maximum": 4.0}),
            "uniform, 3 to 4",
            "uniforme, 3 a 4",
        ),
    ],
)
def test_each_distribution_prints_its_spread_in_both_languages(
    uncertainty: Uncertainty, en: str, es: str
) -> None:
    parameter = Parameter(name="a", value=1.0, uncertainty=uncertainty)
    assert spread_words(parameter, "en") == en
    assert spread_words(parameter, "es") == es


def test_a_formula_is_calculated_and_a_fixed_literal_is_fixed() -> None:
    formula = Parameter(name="f", formula="a * 2")
    fixed = Parameter(name="a", value=1.0)
    assert (spread_words(formula, "en"), spread_words(formula, "es")) == (
        "calculated",
        "calculado",
    )
    assert (spread_words(fixed, "en"), spread_words(fixed, "es")) == ("fixed", "fijo")


def test_the_block_label_wins_over_the_description_and_names_each_case_that_sets_it() -> None:
    graded = Parameter(name="ore_grade", value=0.5, unit="%", description="Una frase. Otra")
    other = Parameter(name="power", value=2.0, unit="MJ")
    copper = system(
        [graded, other],
        [Case(name="high", values={"ore_grade": 0.8}), Case(name="low", values={"ore_grade": 0.2})],
    )
    table = parameter_rows(
        block(labels={"ore_grade": "Ley del mineral"}),
        source("copper", name="Copper"),
        copper,
        {"ore_grade": 0.5, "power": 2.0},
        "en",
    )
    assert [column.key for column in table.columns] == ["what", "value", "unit", "spread", "cases"]
    assert [row.key for row in table.rows] == ["ore_grade", "power"]
    assert [row.label for row in table.rows] == ["ore_grade", "power"]
    assert table.rows[0].cells[0] == "Ley del mineral"
    assert table.rows[1].cells[0] == ""
    assert table.rows[0].cells[4] == "high, low"
    assert table.rows[1].cells[4] == ""


def test_only_changed_answers_exactly_the_names_the_cases_set() -> None:
    parameters = [Parameter(name=name, value=1.0) for name in ("a", "b", "c")]
    copper = system(
        parameters, [Case(name="one", values={"b": 2.0}), Case(name="two", values={"c": 3.0})]
    )
    values = {name: 1.0 for name in ("a", "b", "c")}
    table = parameter_rows(block(only="changed"), source("copper"), copper, values, "en")
    assert [row.label for row in table.rows] == ["b", "c"]
    assert [row.cells[4] for row in table.rows] == ["one", "two"]


def test_only_uncertain_keeps_those_with_a_distribution() -> None:
    uncertain = Parameter(
        name="a",
        value=1.0,
        uncertainty=Uncertainty(type="normal", params={"loc": 1.0, "scale": 0.1}),
    )
    fixed = Parameter(name="b", value=2.0)
    table = parameter_rows(
        block(only="uncertain"),
        source("copper"),
        system([uncertain, fixed]),
        {"a": 1.0, "b": 2.0},
        "en",
    )
    assert [row.label for row in table.rows] == ["a"]


def test_a_name_the_system_holds_not_is_missing_and_the_rest_is_drawn() -> None:
    held = Parameter(name="ore_grade", value=0.5)
    table = parameter_rows(
        block(names=["ore_grade", "not_here"]),
        source("copper", name="Copper"),
        system([held]),
        {"ore_grade": 0.5},
        "en",
    )
    assert table.state == "partial"
    assert table.causes == ["parameter_missing"]
    assert table.missing == ["not_here"]
    assert "Copper" in (table.reason or "")
    assert "not_here" in (table.reason or "")
    assert [row.label for row in table.rows] == ["ore_grade"]


def test_a_name_in_labels_alone_that_the_system_holds_not_is_missing() -> None:
    held = Parameter(name="ore_grade", value=0.5)
    table = parameter_rows(
        block(names=["ore_grade"], labels={"ghost": "Fantasma"}),
        source("copper"),
        system([held], name="Copper"),
        {"ore_grade": 0.5},
        "en",
    )
    assert table.state == "partial"
    assert table.causes == ["parameter_missing"]
    assert table.missing == ["ghost"]
    assert [row.label for row in table.rows] == ["ore_grade"]
    assert "ghost" in (table.reason or "")


def test_rows_stand_in_the_order_names_declares_against_the_system_s_order() -> None:
    parameters = [Parameter(name=name, value=1.0) for name in ("a", "b", "c")]
    table = parameter_rows(
        block(names=["c", "a"]),
        source("copper"),
        system(parameters),
        {"a": 1.0, "b": 1.0, "c": 1.0},
        "en",
    )
    assert [row.label for row in table.rows] == ["c", "a"]


def test_only_uncertain_with_none_uncertain_says_which_filter_kept_none() -> None:
    parameter = Parameter(name="fixed", value=1.0)
    table = parameter_rows(
        block(only="uncertain"),
        source("copper"),
        system([parameter], name="Copper"),
        {"fixed": 1.0},
        "en",
    )
    assert (table.state, table.causes, table.rows) == ("unavailable", ["no_rows"], [])
    assert table.reason == "no parameter of Copper carries a distribution"


def test_only_changed_with_no_case_says_which_filter_kept_none() -> None:
    parameter = Parameter(name="fixed", value=1.0)
    table = parameter_rows(
        block(only="changed"),
        source("copper"),
        system([parameter], name="Copper"),
        {"fixed": 1.0},
        "en",
    )
    assert (table.state, table.causes, table.rows) == ("unavailable", ["no_rows"], [])
    assert table.reason == "no case of Copper sets a parameter"


def test_only_uncertain_over_named_parameters_says_so_of_those_names() -> None:
    fixed = Parameter(name="solar_share", value=0.2)
    table = parameter_rows(
        block(names=["solar_share"], only="uncertain"),
        source("copper"),
        system([fixed], name="Copper"),
        {"solar_share": 0.2},
        "en",
    )
    assert (table.state, table.causes, table.rows) == ("unavailable", ["no_rows"], [])
    assert table.reason == ("none of the parameters named (solar_share) carries a distribution")


def test_only_changed_over_named_parameters_says_so_of_those_names() -> None:
    fixed = Parameter(name="solar_share", value=0.2)
    table = parameter_rows(
        block(names=["solar_share"], only="changed"),
        source("copper"),
        system([fixed], name="Copper"),
        {"solar_share": 0.2},
        "en",
    )
    assert (table.state, table.causes, table.rows) == ("unavailable", ["no_rows"], [])
    assert table.reason == ("no case of Copper sets any of the parameters named (solar_share)")


def test_a_table_whose_named_parameters_are_all_missing_says_the_system_holds_none() -> None:
    held = Parameter(name="ore_grade", value=0.5)
    table = parameter_rows(
        block(names=["gone"]),
        source("copper"),
        system([held], name="Copper"),
        {"ore_grade": 0.5},
        "en",
    )
    assert (table.state, table.causes, table.rows) == (
        "unavailable",
        ["parameter_missing", "no_rows"],
        [],
    )
    assert table.reason == "Copper holds no parameter gone"


def test_the_five_heads_are_named_in_each_language() -> None:
    parameter = Parameter(name="a", value=1.0)
    copper = system([parameter])
    english = parameter_rows(block(), source("copper"), copper, {"a": 1.0}, "en")
    spanish = parameter_rows(block(), source("copper"), copper, {"a": 1.0}, "es")
    assert [column.label for column in english.columns] == [
        "What it is",
        "Value",
        "Unit",
        "Spread",
        "Cases",
    ]
    assert [column.label for column in spanish.columns] == [
        "Qué es",
        "Valor",
        "Unidad",
        "Dispersión",
        "Casos",
    ]


def test_a_parameter_table_is_drawn_at_full_width_only() -> None:
    with pytest.raises(ValidationError, match="a parameter table is drawn at full width"):
        block(width="half")


def test_a_formula_row_prints_its_value_its_unit_and_calculated_spread() -> None:
    formula = Parameter(name="double", formula="a * 2", unit="kg", description="Doble de a.")
    table = parameter_rows(
        block(), source("copper"), system([formula]), {"a": 2.0, "double": 4.0}, "en"
    )
    row = table.rows[0]
    assert row.cells == ["Doble de a", 4.0, "kg", "calculated", ""]
    assert row.terms == [None, "param:copper:double", None, None, None]
    assert table_values(block(), table, {}, {"copper": source("copper")})[
        "param:copper:double"
    ].model_dump() == {
        "key": "param:copper:double",
        "value": 4.0,
        "unit": "kg",
        "method_id": None,
        "family": None,
        "count": False,
        "counted_against": None,
        "sides": [],
    }
    assert list(table_values(block(), table, {}, {"copper": source("copper")})) == [
        "param:copper:double"
    ]


def test_a_unit_of_hyphen_prints_as_no_unit() -> None:
    parameter = Parameter(name="count", value=2.0, unit="-")
    table = parameter_rows(block(), source("copper"), system([parameter]), {"count": 2.0}, "en")
    assert table.rows[0].cells[2] is None
    assert table.rows[0].printed[2] == ""


def test_two_names_that_give_one_key_stand_distinct() -> None:
    parameters = [Parameter(name=name, value=1.0) for name in ("a_b", "a__b")]
    table = parameter_rows(
        block(), source("copper"), system(parameters), {"a_b": 1.0, "a__b": 1.0}, "en"
    )
    assert [row.key for row in table.rows] == ["a_b", "a_b_2"]


@pytest.mark.parametrize(
    "fields",
    [
        {"names": []},
        {"names": ["a", "a"]},
        {"labels": {"a": "   "}},
    ],
)
def test_a_parameter_table_refuses_an_empty_or_repeated_names_and_a_blank_label(
    fields: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        block(**fields)
