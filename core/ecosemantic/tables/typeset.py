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
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import typst
from pydantic import JsonValue

from ecosemantic.compute.reports import HydratedReport
from ecosemantic.compute.words import said
from ecosemantic.errors import Invalid
from ecosemantic.ports.brand import LOGO_FILES, Brand, logo_kind
from ecosemantic.ports.images import IMAGE_SUFFIXES, ImageKind, image_file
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
IMAGE_PREFIX = "image-"
DOCUMENT_SOURCE = '#import "look.typ": report\n\n#report(json("report.json"))\n'
IMAGE_SOURCE = '#image("{name}", width: 10mm)\n'
LABEL_RATIO = 5.0
DARK_INK = "#14171f"


@dataclass(frozen=True)
class Letterhead:
    """The brand a report is typeset under, and the logo's bytes where the brand names one."""

    brand: Brand
    logo: bytes | None


def _luminance(colour: str) -> float:
    def linear(channel: int) -> float:
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = map(linear, bytes.fromhex(colour.removeprefix("#")))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(one: str, other: str) -> float:
    """The contrast ratio between two colours."""
    first, second = _luminance(one), _luminance(other)
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


def readable_on(colour: str, paper: str, ratio: float) -> str:
    """The first one-percent shade of the colour meeting the contrast ratio on this paper."""
    channels = bytes.fromhex(colour.removeprefix("#"))
    for percent in range(100, -1, -1):
        shade = "#" + bytes(round(c * percent / 100) for c in channels).hex()
        if _contrast(shade, paper) >= ratio:
            return shade
    raise ValueError(f"darkening {colour} on {paper} cannot reach a contrast ratio of {ratio}")


def ink_on(colour: str) -> str:
    """The dark ink or white, whichever stands at the higher contrast on this colour, and black
    where neither reaches 4.5."""
    dark = _contrast(DARK_INK, colour)
    white = _contrast("#ffffff", colour)
    if max(dark, white) < 4.5:
        return "#000000"
    return DARK_INK if dark >= white else "#ffffff"


def _tint(colour: str) -> str:
    """The colour at a tenth over white, channel by channel."""
    channels = bytes.fromhex(colour.removeprefix("#"))
    return "#" + bytes(round(channel * 0.1 + 255 * 0.9) for channel in channels).hex()


def typeset_data(hydrated: HydratedReport, letterhead: Letterhead) -> dict[str, JsonValue]:
    """The report and the brand as the one JSON document a look reads, the logo named by the kind
    its first bytes name so the name cannot disagree with the record the brand holds, the label at
    4.5 on the paper where no primary is stated and at LABEL_RATIO where one is, label_on_tint at
    LABEL_RATIO, the tint a tenth of the primary over white, and the ink that reads on it."""
    logo = None if letterhead.logo is None else LOGO_FILES[logo_kind(letterhead.logo)]
    language = hydrated.document.language
    settings = hydrated.look.settings
    primary = letterhead.brand.primary if settings.primary is None else settings.primary
    accent = letterhead.brand.accent if settings.accent is None else settings.accent
    tint = _tint(primary)
    return {
        "report": cast(JsonValue, hydrated.model_dump(mode="json", exclude={"log"})),
        "cover_labels": {
            "client": said("client", language),
            "author": said("author", language),
            "version": said("version", language),
            "date": said("date", language),
        },
        "brand": {
            "name": letterhead.brand.name,
            "primary": primary,
            "label": readable_on(
                primary, "#fdfcf7", 4.5 if settings.primary is None else LABEL_RATIO
            ),
            "label_on_tint": readable_on(primary, "#fdfcf7", LABEL_RATIO),
            "accent": accent,
            "tint": tint,
            "on_tint": readable_on(primary, tint, LABEL_RATIO),
            "on_primary": ink_on(primary),
            "on_accent": ink_on(accent),
        },
        "logo": logo,
    }


def typeset_folder(
    hydrated: HydratedReport,
    letterhead: Letterhead,
    images: Mapping[str, bytes],
    folder: Path,
) -> Path:
    """Write the data, the document, the drawing, the look's template and images, the bytes of
    each image the report holds, the logo and the two empty package folders into a working folder a
    compile is rooted at."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in (PACKAGES, CACHE):
        (folder / name).mkdir()
    (folder / DATA).write_text(
        json.dumps(typeset_data(hydrated, letterhead), sort_keys=True, ensure_ascii=False),
        encoding="utf-8",
    )
    (folder / DOCUMENT).write_text(DOCUMENT_SOURCE, encoding="utf-8")
    shutil.copyfile(TYPESETTING / DRAWING, folder / DRAWING)
    look = look_folder(hydrated.look.name)
    shutil.copyfile(look / TEMPLATE, folder / TEMPLATE)
    if (look / IMAGES).is_dir():
        shutil.copytree(look / IMAGES, folder / IMAGES)
    if letterhead.logo is not None:
        (folder / LOGO_FILES[logo_kind(letterhead.logo)]).write_bytes(letterhead.logo)
    for block_id, content in images.items():
        held = hydrated.document.images[block_id]
        (folder / f"{IMAGE_PREFIX}{image_file(held.kind, held.sha256)}").write_bytes(content)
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


def image_decodes(content: bytes, kind: ImageKind) -> None:
    """Compile a document of this one image in a temporary folder, Invalid naming the decoder's
    words for an image Typst will not read."""
    with tempfile.TemporaryDirectory() as held:
        folder = Path(held)
        name = f"image.{IMAGE_SUFFIXES[kind]}"
        (folder / name).write_bytes(content)
        (folder / DOCUMENT).write_text(IMAGE_SOURCE.format(name=name), encoding="utf-8")
        try:
            compile_folder(folder, look_folder("plain") / FONTS)
        except typst.TypstError as refusal:
            raise Invalid(f"the image does not decode: {refusal}") from refusal


def typeset_report(
    hydrated: HydratedReport, letterhead: Letterhead, images: Mapping[str, bytes]
) -> bytes:
    """The report as a PDF in the look it names, under the brand and with the images it holds,
    compiled in a fresh working folder."""
    with tempfile.TemporaryDirectory() as held:
        folder = typeset_folder(hydrated, letterhead, images, Path(held))
        return compile_folder(folder, look_folder(hydrated.look.name) / FONTS)
