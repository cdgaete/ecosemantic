"""The looks the core ships: a folder each, holding its Typst template and its fonts with their
licences, every font the file the provenance records."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from ecosemantic.compute.words import printed_number
from ecosemantic.errors import NotFound
from ecosemantic.ports.reports import DEFAULT_LOOK
from ecosemantic.tables.looks import held_looks, look_folder
from scripts.release_contents import CORE_LOOK_FILES
from tests.fonts import character_map

REPOSITORY = Path(__file__).resolve().parents[2]
TABLES = REPOSITORY / "core" / "ecosemantic" / "tables"
PROVENANCE = REPOSITORY / "PROVENANCE.md"
OFFLINE = ("@preview", "@local", '"/', '"..')
TEMPLATE = "look.typ"
REPORT = "#let report(data) = {"
BODY_FONT = re.compile(r'set text\(font: "([^"]+)"')
DIGITS = 4
NUMBERS = (1e-10, 2.5e20, 12345.6, -0.5)
SUPERSCRIPT = {
    "\u00b9": "1",
    "\u00b2": "2",
    "\u00b3": "3",
    "\u2070": "0",
    "\u2074": "4",
    "\u2075": "5",
    "\u2076": "6",
    "\u2077": "7",
    "\u2078": "8",
    "\u2079": "9",
    "\u207b": "\u2212",
}


def recorded(destination: str) -> str:
    """The SHA-256 the provenance records for the file a font is copied into."""
    row = re.compile(rf"\| `{re.escape(destination)}`, sha256 `([0-9a-f]{{64}})` \|")
    for line in PROVENANCE.read_text(encoding="utf-8").splitlines():
        found = row.search(line)
        if found is not None:
            return found.group(1)
    raise AssertionError(f"PROVENANCE.md holds no row for {destination}")


def fonts(name: str) -> list[Path]:
    """Every file the look carries under its `fonts` folder."""
    return sorted((look_folder(name) / "fonts").iterdir())


def body_font(name: str) -> Path:
    """The regular file of the family the look sets the report's body text in."""
    source = (look_folder(name) / TEMPLATE).read_text(encoding="utf-8")
    found = BODY_FONT.search(source)
    if found is None:
        raise AssertionError(f"the look {name} sets no body font")
    return look_folder(name) / "fonts" / f"{found.group(1).replace(' ', '')}-Regular.ttf"


def drawn_by_the_rule(name: str) -> dict[str, str]:
    """The characters the look draws as other ones: those `with-exponents` sets as a plain digit
    or a minus, where the look's report draws its body through it, and none where it does not."""
    source = (look_folder(name) / TEMPLATE).read_text(encoding="utf-8")
    if REPORT not in source:
        raise AssertionError(f"the look {name} draws no report")
    return SUPERSCRIPT if "with-exponents(" in source.split(REPORT, 1)[1] else {}


def exponent_as_drawn(name: str, exponent: str) -> str:
    """The exponent after the look's rule for superscript zero and minus."""
    drawn = drawn_by_the_rule(name)
    if "⁰" in exponent or "⁻" in exponent:
        return "".join(drawn.get(character, character) for character in exponent)
    return exponent


def test_the_core_ships_the_six_looks() -> None:
    assert held_looks() == ["briefing", "declaration", "editorial", "plain", "sheet", "technical"]


def test_the_release_checks_every_file_of_each_look() -> None:
    for name in held_looks():
        for file in [look_folder(name) / TEMPLATE, *fonts(name)]:
            assert file.relative_to(REPOSITORY / "core").as_posix() in CORE_LOOK_FILES


def test_the_look_a_report_defaults_to_is_one_the_core_ships() -> None:
    assert DEFAULT_LOOK in held_looks()


@pytest.mark.parametrize("name", held_looks())
def test_a_look_folder_is_the_folder_holding_its_template(name: str) -> None:
    assert (look_folder(name) / "look.typ").is_file()


def test_a_look_the_server_does_not_hold_is_a_not_found_naming_the_ones_it_does() -> None:
    with pytest.raises(NotFound) as raised:
        look_folder("sepia")
    assert str(raised.value) == (
        "no look sepia; this server holds briefing, declaration, editorial, plain, sheet, technical"
    )


@pytest.mark.parametrize("name", held_looks())
def test_a_look_holds_fonts_and_the_licence_of_each_family(name: str) -> None:
    held = fonts(name)
    assert [path.name for path in held if path.suffix == ".ttf"]
    licences = [path for path in held if path.name.endswith("-copyright.txt")]
    assert licences
    for licence in licences:
        assert "open font license" in licence.read_text(encoding="utf-8").lower()


@pytest.mark.parametrize("name", held_looks())
def test_every_font_is_the_file_the_provenance_records(name: str) -> None:
    for font in fonts(name):
        if font.suffix != ".ttf":
            continue
        destination = font.relative_to(REPOSITORY).as_posix()
        assert hashlib.sha256(font.read_bytes()).hexdigest() == recorded(destination)


@pytest.mark.parametrize("name", held_looks())
def test_a_look_draws_every_character_a_number_prints(name: str) -> None:
    held = character_map(body_font(name))
    drawn = drawn_by_the_rule(name)
    for value in NUMBERS:
        for character in printed_number(value, DIGITS, "en"):
            assert ord(drawn.get(character, character)) in held, (value, character)


def test_no_template_the_core_ships_reads_outside_its_folder() -> None:
    templates = sorted(TABLES.rglob("*.typ"))
    assert templates
    for template in templates:
        text = template.read_text(encoding="utf-8")
        for token in OFFLINE:
            assert token not in text, (template, token)
