from __future__ import annotations

from pathlib import Path

from ecosemantic.compute.words import WORDS as REPORT_WORDS
from tests.mcp.test_server import PUBLISHED_METHODS, STANDARDS

REPOSITORY = Path(__file__).resolve().parents[1]

SURFACES = (
    "core/ecosemantic/tables/typesetting/draw.typ",
    "core/ecosemantic/tables/typesetting/looks/declaration/look.typ",
    "core/ecosemantic/tables/typesetting/looks/plain/look.typ",
    "core/ecosemantic/tables/typesetting/looks/technical/look.typ",
    "page/src/editors/reports/blocks.tsx",
    "page/src/editors/reports/Outline.tsx",
    "mcp/ecosemantic/mcp/panels/report.html",
)

OUTSIDE = (
    "outside the total",
    "out of its total",
    "inside the total",
    "stand apart",
    "stands apart",
    "stated apart",
    "fuera del total",
    "fuera de su total",
    "dentro del total",
    "aparte",
)

WORDS = (
    "'Table'",
    "'Figure'",
    '"Table "',
    '"Figure "',
    "[Contents]",
    '"version "',
    "Draft · version",
)


def test_no_surface_spells_a_report_word() -> None:
    for surface in SURFACES:
        text = (REPOSITORY / surface).read_text(encoding="utf-8")
        for word in WORDS:
            assert word not in text, f"{surface} spells {word}"


def banned_standards(text: str) -> list[str]:
    """The standard names a text states, impact methods' published names aside."""
    for method in PUBLISHED_METHODS:
        text = method.sub("", text)
    return [match.group(0) for pattern in STANDARDS for match in pattern.finditer(text)]


def test_no_word_says_a_part_is_outside_the_total_or_names_a_standard() -> None:
    for key, languages in REPORT_WORDS.items():
        for language, phrase in languages.items():
            for banned in OUTSIDE:
                assert banned not in phrase.lower(), f"{key} {language} says {banned}"
            assert banned_standards(phrase) == [], f"{key} {language} names a standard"


def test_no_surface_says_a_part_is_outside_the_total_or_names_a_standard() -> None:
    for surface in SURFACES:
        text = (REPOSITORY / surface).read_text(encoding="utf-8")
        for banned in OUTSIDE:
            assert banned not in text.lower(), f"{surface} says {banned}"
        assert banned_standards(text) == [], f"{surface} names a standard"
