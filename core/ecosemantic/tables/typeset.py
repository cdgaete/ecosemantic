"""A hydrated report typeset as a PDF by Typst, in a look the core ships and under the
organisation's brand.

A compile reads only its working folder: the report's data, the document, the drawing and the
look's template are written there, the look's own fonts are its only fonts, and its package
folders are empty, so nothing is fetched. The template prints the numbers, captions and labels
hydration answers and scales the bars it draws.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import typst
from pydantic import JsonValue

from ecosemantic.compute.reports import HydratedReport
from ecosemantic.ports.brand import LOGO_FILES, Brand, logo_kind
from ecosemantic.tables.looks import look_folder

DATA = "report.json"
DOCUMENT = "report.typ"
TEMPLATE = "look.typ"
DRAWING = "draw.typ"
IMAGES = "images"
FONTS = "fonts"
PACKAGES = "packages"
CACHE = "cache"
TYPESETTING = Path(__file__).resolve().parent / "typesetting"
DOCUMENT_SOURCE = '#import "look.typ": report\n\n#report(json("report.json"))\n'


@dataclass(frozen=True)
class Letterhead:
    """The brand a report is typeset under, and the logo's bytes where the brand names one."""

    brand: Brand
    logo: bytes | None


def typeset_data(hydrated: HydratedReport, letterhead: Letterhead) -> dict[str, JsonValue]:
    """The report and the brand as the one JSON document a look reads, the logo named by the kind
    its first bytes name so the name cannot disagree with the record the brand holds."""
    logo = None if letterhead.logo is None else LOGO_FILES[logo_kind(letterhead.logo)]
    return {
        "report": cast(JsonValue, hydrated.model_dump(mode="json", exclude={"log"})),
        "brand": {
            "name": letterhead.brand.name,
            "primary": letterhead.brand.primary,
            "accent": letterhead.brand.accent,
        },
        "logo": logo,
    }


def typeset_folder(hydrated: HydratedReport, letterhead: Letterhead, folder: Path) -> Path:
    """Write the data, the document, the drawing, the look's template and images, the logo and the
    two empty package folders into a working folder a compile is rooted at."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in (PACKAGES, CACHE):
        (folder / name).mkdir()
    (folder / DATA).write_text(
        json.dumps(typeset_data(hydrated, letterhead), sort_keys=True, ensure_ascii=False),
        encoding="utf-8",
    )
    (folder / DOCUMENT).write_text(DOCUMENT_SOURCE, encoding="utf-8")
    shutil.copyfile(TYPESETTING / DRAWING, folder / DRAWING)
    look = look_folder(hydrated.document.look)
    shutil.copyfile(look / TEMPLATE, folder / TEMPLATE)
    if (look / IMAGES).is_dir():
        shutil.copytree(look / IMAGES, folder / IMAGES)
    if letterhead.logo is not None:
        (folder / LOGO_FILES[logo_kind(letterhead.logo)]).write_bytes(letterhead.logo)
    return folder


def compile_folder(folder: Path, fonts: Path) -> bytes:
    """The PDF a working folder compiles to, read under that folder as its root, with the fonts it
    names as its only fonts and nothing fetched."""
    compiler = typst.Compiler(
        str(folder / DOCUMENT),
        root=str(folder),
        font_paths=typst.Fonts(
            include_system_fonts=False,
            include_embedded_fonts=False,
            font_paths=[str(fonts)],
        ),
        package_path=str(folder / PACKAGES),
        package_cache_path=str(folder / CACHE),
    )
    return cast(bytes, compiler.compile(format="pdf"))


def typeset_report(hydrated: HydratedReport, letterhead: Letterhead) -> bytes:
    """The report as a PDF in the look it names, under the brand, compiled in a fresh working
    folder."""
    with tempfile.TemporaryDirectory() as held:
        folder = typeset_folder(hydrated, letterhead, Path(held))
        return compile_folder(folder, look_folder(hydrated.document.look) / FONTS)
