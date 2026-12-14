"""The looks the core ships: a folder each, holding its Typst template and its fonts with their
licences, every font the file the provenance records."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from ecosemantic.errors import NotFound
from ecosemantic.ports.reports import DEFAULT_LOOK
from ecosemantic.tables.looks import held_looks, look_folder

REPOSITORY = Path(__file__).resolve().parents[2]
TABLES = REPOSITORY / "core" / "ecosemantic" / "tables"
PROVENANCE = REPOSITORY / "PROVENANCE.md"
OFFLINE = ("@preview", "@local", '"/', '"..')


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


def test_the_core_ships_the_three_looks() -> None:
    assert held_looks() == ["declaration", "plain", "technical"]


def test_the_look_a_report_defaults_to_is_one_the_core_ships() -> None:
    assert DEFAULT_LOOK in held_looks()


@pytest.mark.parametrize("name", held_looks())
def test_a_look_folder_is_the_folder_holding_its_template(name: str) -> None:
    assert (look_folder(name) / "look.typ").is_file()


def test_a_look_the_server_does_not_hold_is_a_not_found_naming_the_ones_it_does() -> None:
    with pytest.raises(NotFound) as raised:
        look_folder("sepia")
    assert str(raised.value) == "no look sepia; this server holds declaration, plain, technical"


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


def test_no_template_the_core_ships_reads_outside_its_folder() -> None:
    templates = sorted(TABLES.rglob("*.typ"))
    assert templates
    for template in templates:
        text = template.read_text(encoding="utf-8")
        for token in OFFLINE:
            assert token not in text, (template, token)
