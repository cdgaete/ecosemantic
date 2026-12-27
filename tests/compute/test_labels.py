from __future__ import annotations

import uuid

import pytest

from ecosemantic.compute.labels import (
    column_labels,
    explained_stages,
    full_label,
    short_hash,
    short_label,
    source_labels,
    stage_label,
)
from ecosemantic.compute.words import STAGE_MODULES
from ecosemantic.model.entities import Method
from ecosemantic.ports.reports import Language, SourceRef

DATABASE = "ecoinvent-3.13-cutoff"
UNIT = "kg CO2-Eq"
BASE = uuid.uuid5(uuid.NAMESPACE_DNS, "base")
OTHER = uuid.uuid5(uuid.NAMESPACE_DNS, "other")
CONTENT_HASH = "9c1d2f" + "0" * 54 + "ab12"


def method(family: str, category: str, indicator: str) -> Method:
    """A method as ecoinvent-3.13-cutoff holds it: its database first, then family, category and
    indicator."""
    return Method.of((DATABASE, family, category, indicator), UNIT, direction=None, caveat=None)


@pytest.mark.parametrize(
    ("family", "category", "indicator", "expected"),
    [
        (
            "IPCC 2021",
            "climate change: fossil",
            "global warming potential (GWP100)",
            "Climate change: fossil, GWP100",
        ),
        (
            "EF v3.1",
            "climate change",
            "global warming potential (GWP100)",
            "Climate change, GWP100",
        ),
        (
            "EF v3.1",
            "water use",
            "user deprivation potential (deprivation-weighted water consumption)",
            "Water use",
        ),
        (
            "EF v3.1",
            "acidification",
            "accumulated exceedance (AE)",
            "Acidification, AE",
        ),
        (
            "EF v3.1",
            "energy resources: non-renewable",
            "abiotic depletion potential (ADP): fossil fuels",
            "Energy resources: non-renewable, ADP",
        ),
        (
            "EF v3.1",
            "material resources: metals/minerals",
            "abiotic depletion potential (ADP): elements (ultimate reserves)",
            "Material resources: metals/minerals, ADP",
        ),
        (
            "EF v3.1",
            "land use",
            "soil quality index",
            "Land use",
        ),
        (
            "EF v3.1",
            "ecotoxicity: freshwater, inorganics",
            "comparative toxic unit for ecosystems (CTUe)",
            "Ecotoxicity: freshwater, inorganics, CTUe",
        ),
        (
            "EF v3.1",
            "eutrophication: freshwater",
            "fraction of nutrients reaching freshwater end compartment (P)",
            "Eutrophication: freshwater, P",
        ),
        (
            "EF v3.1 no LT",
            "climate change no LT",
            "global warming potential (GWP100) no LT",
            "Climate change no LT, GWP100",
        ),
    ],
)
def test_a_short_label_is_the_category_and_the_indicator_s_acronym(
    family: str, category: str, indicator: str, expected: str
) -> None:
    assert short_label(method(family, category, indicator)) == expected


def test_a_full_label_is_the_family_category_and_indicator_of_a_method() -> None:
    held = method("EF v3.1", "acidification", "accumulated exceedance (AE)")
    assert full_label(held) == "EF v3.1 > acidification > accumulated exceedance (AE)"


def test_two_families_of_one_label_are_told_apart() -> None:
    methods = [
        method("IPCC 2021", "climate change: fossil", "global warming potential (GWP100)"),
        method("EF v3.1", "climate change: fossil", "global warming potential (GWP100)"),
        method("EF v3.1", "acidification", "accumulated exceedance (AE)"),
    ]
    assert column_labels(methods) == [
        "Climate change: fossil, GWP100 (IPCC 2021)",
        "Climate change: fossil, GWP100 (EF v3.1)",
        "Acidification, AE",
    ]


def test_two_methods_of_one_family_and_label_are_told_apart_by_their_full_label() -> None:
    methods = [
        method("EF v3.1", "climate change", "global warming potential (GWP100)"),
        method("EF v3.1", "climate change", "global warming potential (GWP100) no LT"),
    ]
    assert column_labels(methods) == [
        "EF v3.1 > climate change > global warming potential (GWP100)",
        "EF v3.1 > climate change > global warming potential (GWP100) no LT",
    ]


def test_a_short_hash_is_its_first_six_characters_and_its_last_four() -> None:
    assert short_hash(CONTENT_HASH) == "9c1d2f…ab12"


def test_sources_of_one_system_are_labelled_by_case() -> None:
    sources = [
        SourceRef(alias="base", product_system_id=BASE, content_hash=CONTENT_HASH),
        SourceRef(
            alias="ppa",
            product_system_id=BASE,
            content_hash=CONTENT_HASH,
            variant="PPA solar 60%",
        ),
        SourceRef(alias="other", product_system_id=OTHER, content_hash=CONTENT_HASH),
    ]
    names = {BASE: "copper cathode", OTHER: "copper anode"}
    assert source_labels(sources, names) == {
        "base": "copper cathode",
        "ppa": "PPA solar 60%",
        "other": "copper anode",
    }
    assert source_labels(sources, {BASE: "copper cathode"})["other"] == "other"


def test_a_source_alone_on_its_system_is_labelled_by_its_system() -> None:
    sources = [SourceRef(alias="ppa", product_system_id=BASE, content_hash=CONTENT_HASH)]
    assert source_labels(sources, {BASE: "copper cathode"}) == {"ppa": "copper cathode"}
    assert source_labels(sources, {}) == {"ppa": "ppa"}


def test_a_source_label_comes_first_then_its_variant_then_its_system_name_then_its_alias() -> None:
    labelled = SourceRef(
        alias="a",
        label="Author label",
        product_system_id=BASE,
        content_hash=CONTENT_HASH,
        variant="Case",
    )
    variant = SourceRef(
        alias="b",
        product_system_id=BASE,
        content_hash=CONTENT_HASH,
        variant="Case",
    )
    system = SourceRef(alias="c", product_system_id=BASE, content_hash=CONTENT_HASH)
    names = {BASE: "copper cathode"}
    assert source_labels([labelled], names) == {"a": "Author label"}
    assert source_labels([variant], names) == {"b": "Case"}
    assert source_labels([system], names) == {"c": "copper cathode"}
    assert source_labels([system], {}) == {"c": "c"}


def test_two_sources_on_one_system_with_no_label_or_variant_are_told_apart_by_alias() -> None:
    sources = [
        SourceRef(alias="base", product_system_id=BASE, content_hash=CONTENT_HASH),
        SourceRef(alias="other", product_system_id=BASE, content_hash=CONTENT_HASH),
    ]
    assert source_labels(sources, {BASE: "copper cathode"}) == {
        "base": "copper cathode (base)",
        "other": "copper cathode (other)",
    }


@pytest.mark.parametrize(
    ("stage", "language", "label"),
    [
        ("A1", "en", "A1 · Raw materials"),
        ("A1", "es", "A1 · Materias primas"),
        ("A4", "en", "A4 · Delivery"),
        ("A1-A3", "en", "A1-A3 · Production"),
        # the dash is the author's own and stays
        ("A1–A3", "es", "A1–A3 · Producción"),
        ("C1-C4", "es", "C1-C4 · Fin de vida"),
    ],
)
def test_a_stage_that_is_a_module_code_is_explained_beside_it(
    stage: str, language: Language, label: str
) -> None:
    assert explained_stages([stage], language) == [label]


@pytest.mark.parametrize("stage", ["Fundición", "a1", "A1 mine", "A1-A2", "Use", "E1"])
def test_a_stage_in_the_author_s_own_words_stands_as_written(stage: str) -> None:
    assert explained_stages([stage], "en") == [stage]


def test_the_letter_d_is_a_module_beside_another_code_alone() -> None:
    assert explained_stages(["A", "B", "C", "D"], "en") == ["A", "B", "C", "D"]
    assert explained_stages(["A1-A3", "D"], "en") == [
        "A1-A3 · Production",
        "D · Benefits and loads beyond the system",
    ]


def test_no_stage_is_said_as_everywhere_else() -> None:
    assert explained_stages([None], "en") == [stage_label(None, "en")]


def test_every_module_has_a_name_in_both_languages() -> None:
    codes = {"A1", "A2", "A3", "A4", "A5", *(f"B{n}" for n in range(1, 8)), "C1", "C2", "C3", "C4"}
    assert set(STAGE_MODULES) == codes | {"D", "A1-A3", "A4-A5", "B1-B7", "C1-C4"}
    assert all(
        set(names) == {"en", "es"} and all(names.values()) for names in STAGE_MODULES.values()
    )
