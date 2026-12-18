"""The typesetter: a hydrated report compiled as a PDF in a shipped look, under a brand, reading
only its working folder and the look's own fonts, and the shape of the brand it prints."""

from __future__ import annotations

import hashlib
import json
import struct
import uuid
import zlib
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import typst
from pydantic import ValidationError

from ecosemantic.compute.presentation import about_of, report_methods, sections_of
from ecosemantic.compute.reports import (
    HydratedBlock,
    HydratedReport,
    HydratedSource,
    comparison_table,
    contribution_table,
    look_state,
    report_check,
    sensitivity_table,
    source_table,
    unavailable_table,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.ports.brand import LOGO_BYTES, Brand, BrandLogo, logo_kind
from ecosemantic.ports.reports import (
    ComparisonBlock,
    ContributionBlock,
    NamedGroup,
    ReportBlock,
    ReportCover,
    ReportDocument,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
)
from ecosemantic.ports.types import TreeNode
from ecosemantic.tables import typeset
from ecosemantic.tables.looks import held_looks, look_folder
from ecosemantic.tables.typeset import Letterhead, typeset_data, typeset_folder, typeset_report
from tests.compute.test_presentation import by_process
from tests.compute.test_reports import (
    FIXTURE_DATABASE,
    GWP,
    category,
    run_of,
    score,
    source,
)

REPOSITORY = Path(__file__).resolve().parents[2]
RECORDED = REPOSITORY / "page" / "tests" / "fixtures" / "report.json"
LETTERHEAD = Letterhead(brand=Brand(name="Kimel Tech SpA"), logo=None)
RUN = uuid.UUID(int=11)
MARKUP = "#set page(width: 1pt) *bold* $x$ <l> @r ]"
INDICATORS = [
    Method.of(
        (FIXTURE_DATABASE.name, "EF v3.1", f"category {index}", f"indicator {index}"),
        "kg CO2-Eq",
        direction=None,
        caveat=None,
    )
    for index in range(8)
]


def recorded() -> HydratedReport:
    """The report the page's fixtures hold, as a server hydrated it."""
    held = json.loads(RECORDED.read_text(encoding="utf-8"))
    return HydratedReport.model_validate(held["value"])


def in_look(hydrated: HydratedReport, look: str) -> HydratedReport:
    """The report printed in the look of this name."""
    document = hydrated.document.model_copy(update={"look": look})
    return hydrated.model_copy(update={"document": document})


def hydrated_of(
    groups: Sequence[NamedGroup],
    blocks: Mapping[str, HydratedBlock],
    sources: Sequence[HydratedSource],
    methods: Mapping[str, Method],
    title: str = "Study",
) -> HydratedReport:
    """A report over these blocks, numbered and captioned as the server numbers and captions it."""
    document = ReportDocument(
        id=uuid.UUID(int=9),
        title=title,
        sources=[
            SourceRef(
                alias=held.alias,
                product_system_id=held.product_system_id,
                content_hash=held.content_hash,
            )
            for held in sources
        ],
        groups=list(groups),
    )
    held = {one.alias: one for one in sources}
    return HydratedReport(
        document=document,
        look=look_state(document.look, held_looks()),
        seq=2,
        log=[],
        sources=list(sources),
        blocks=dict(blocks),
        values={},
        figures=[],
        methods=report_methods(document, methods),
        sections=sections_of(document, blocks, held, methods),
        about=about_of(document, sources, methods),
        check=report_check(document, 2, list(sources), blocks),
    )


def group_of(blocks: Sequence[ReportBlock], title: str = "Findings") -> list[NamedGroup]:
    return [NamedGroup(id="findings", title=title, blocks=list(blocks))]


def of_eight_indicators() -> HydratedReport:
    """A comparison of eight indicators over three sources: more columns than rows."""
    aliases = ["a", "b", "c"]
    sources = [source(alias) for alias in aliases]
    methods = {one.id: one for one in INDICATORS}
    block = ComparisonBlock(id="scores", aliases=aliases, method_ids=[one.id for one in INDICATORS])
    scores = {
        alias: {one.id: score(4.0 + index, one) for index, one in enumerate(INDICATORS)}
        for alias in aliases
    }
    table = comparison_table(block, {one.alias: one for one in sources}, scores, methods)
    return hydrated_of(group_of([block]), {block.id: table}, sources, methods)


def of_a_path() -> HydratedReport:
    """A contribution over paths: a table holding a level column."""
    block = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="path")
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=score(4.0),
        credit_loops=[],
        root=TreeNode(name="widget", location=None, score=4.0, fraction=1.0, level=0),
    )
    table = contribution_table(block, source("base"), result, GWP)
    return hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})


def of_a_spread() -> HydratedReport:
    """A Monte Carlo spread of one row."""
    block = SensitivityBlock(id="spread", alias="base", mode="monte_carlo", run_id=RUN)
    table = sensitivity_table(block, source("base"), run_of([category(GWP, 4.2)], [GWP]))
    return hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})


def of_an_unavailable_study() -> HydratedReport:
    """A study the calculation port does not offer: a reason and no figure."""
    block = SensitivityBlock(id="spread", alias="base", mode="tornado")
    table = unavailable_table(
        block,
        "not_available",
        "a tornado study is a calculation the calculation port does not offer",
    )
    return hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})


def of_two_halves() -> HydratedReport:
    """Two contributions that stand side by side."""
    first = ContributionBlock(id="one", alias="base", method_id=GWP.id, by="process", width="half")
    second = ContributionBlock(id="two", alias="base", method_id=GWP.id, by="process", width="half")
    blocks: dict[str, HydratedBlock] = {
        "one": contribution_table(first, source("base"), by_process([2.0, 2.0]), GWP),
        "two": contribution_table(second, source("base"), by_process([3.0, 1.0]), GWP),
    }
    return hydrated_of(group_of([first, second]), blocks, [source("base")], {GWP.id: GWP})


def with_cover(hydrated: HydratedReport) -> HydratedReport:
    """The report with its four cover fields filled."""
    document = hydrated.document.model_copy(
        update={
            "cover": ReportCover(
                client="Cliente de prueba",
                author="Carlos Gaete-Morales",
                version="3",
                date="Diciembre 2026",
            )
        }
    )
    return hydrated.model_copy(update={"document": document})


def of_a_source_table() -> HydratedReport:
    """A source table of eleven sources and the metadata each of them states."""
    aliases = [f"s{index}" for index in range(1, 12)]
    sources = [
        source(
            alias,
            metadata={
                "region": "CL",
                "year": 2024,
                "tier": "background",
                "owner": "Kimel",
                "note": "read once",
            },
        )
        for alias in aliases
    ]
    block = SourceTableBlock(id="sources")
    return hydrated_of(
        group_of([block]), {block.id: source_table(block, sources)}, sources, {GWP.id: GWP}
    )


def a_contribution_of(rows: int) -> HydratedReport:
    """A report whose only block is a contribution table over this many processes."""
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="table"
    )
    table = contribution_table(block, source("base"), by_process([1.0] * rows), GWP)
    return hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})


BUILT = {
    "a comparison of eight indicators and three sources": of_eight_indicators,
    "a contribution by path": of_a_path,
    "a monte carlo spread of one row": of_a_spread,
    "an unavailable sensitivity": of_an_unavailable_study,
    "a source table of eleven sources and their metadata": of_a_source_table,
    "two half-width contributions": of_two_halves,
}
DRAWN = {
    "a comparison of eight indicators and three sources": ["transposed"],
    "a contribution by path": ["indented"],
    "a monte carlo spread of one row": ["interval"],
    "an unavailable sensitivity": ["reason"],
    "a source table of eleven sources and their metadata": ["stacked"],
    "two half-width contributions": ["bars", "bars"],
}


def bound(folder: Path, hydrated: HydratedReport) -> dict[str, object]:
    """The bounds a compile or a query of this working folder reads it under: the folder as its
    root, the look's own fonts as its only fonts and its two package folders."""
    fonts = look_folder(hydrated.document.look) / "fonts"
    return {
        "root": str(folder),
        "font_paths": typst.Fonts(
            include_system_fonts=False,
            include_embedded_fonts=False,
            font_paths=[str(fonts)],
        ),
        "package_path": str(folder / "packages"),
        "package_cache_path": str(folder / "cache"),
    }


def queried(
    folder: Path, hydrated: HydratedReport, selector: str, field: str | None = None
) -> list:
    """What the working folder answers for a selector, read as its compile reads it."""
    answer = typst.query(
        str(folder / "report.typ"),
        selector,
        field=field,
        format="json",
        **bound(folder, hydrated),
    )
    assert isinstance(answer, str)
    parsed = json.loads(answer)
    assert isinstance(parsed, list)
    return parsed


def text_of(value: object) -> str:
    """Every text a queried element holds, in the order the document draws it."""
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return value["text"]
        return "".join(text_of(inner) for inner in value.values())
    if isinstance(value, list):
        return "".join(text_of(inner) for inner in value)
    return ""


def headings(folder: Path, hydrated: HydratedReport) -> list[str]:
    return [text_of(one) for one in queried(folder, hydrated, "heading", "body")]


def captions(folder: Path, hydrated: HydratedReport) -> list[str]:
    return [text_of(one["body"]) for one in queried(folder, hydrated, "figure", "caption")]


def drawn(folder: Path, hydrated: HydratedReport) -> list[str]:
    return [one["drawn"] for one in queried(folder, hydrated, "<ecosemantic-item>", "value")]


def pages_of(folder: Path, hydrated: HydratedReport) -> int:
    """How many pages the working folder compiles to, one image a page."""
    images = typst.Compiler(str(folder / "report.typ"), **bound(folder, hydrated)).compile(
        format="png", ppi=72
    )
    return len(images) if isinstance(images, list) else 1


def covering(folder: Path, hydrated: HydratedReport) -> list[str]:
    """The text each cover field is drawn as."""
    [held] = queried(folder, hydrated, "<ecosemantic-cover>", "body")
    return [text for text in texts_of(held) if text.strip()]


def texts_of(value: object) -> list[str]:
    """Every text a queried element holds, in the order the document draws it."""
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return [value["text"]]
        found: list[str] = []
        for inner in value.values():
            found += texts_of(inner)
        return found
    if isinstance(value, list):
        found = []
        for inner in value:
            found += texts_of(inner)
        return found
    return []


def png(size: int = 4) -> bytes:
    """A PNG of one red square, built so no binary fixture is carried."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
        )

    rows = b"".join(b"\x00" + b"\xff\x00\x00" * size for _ in range(size))
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.mark.parametrize("look", ["plain", "technical", "declaration"])
def test_each_look_typesets_the_report_with_no_warning(tmp_path: Path, look: str) -> None:
    hydrated = in_look(recorded(), look)
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert pdf.startswith(b"%PDF-")
    assert warnings == []
    assert headings(folder, hydrated) == [
        "Contents",
        *[f"{section.number} {section.title}" for section in hydrated.sections],
    ]


def test_the_typesetter_answers_the_pdf_of_the_report() -> None:
    assert typeset_report(recorded(), LETTERHEAD).startswith(b"%PDF-")


def test_each_numbered_item_is_captioned_by_its_number(tmp_path: Path) -> None:
    sources = [source("base")]
    part = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    blocks: dict[str, HydratedBlock] = {
        "sources": source_table(SourceTableBlock(id="sources"), sources),
        "parts": contribution_table(part, sources[0], by_process([2.0, 2.0]), GWP),
    }
    hydrated = hydrated_of(
        group_of([SourceTableBlock(id="sources"), part]), blocks, sources, {GWP.id: GWP}
    )
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    assert captions(folder, hydrated) == [
        "Table 1.1 Sources",
        "Figure 1.2 Climate change: fossil, GWP100 of base, by process",
    ]


def test_a_recorded_report_captions_each_item_by_its_number(tmp_path: Path) -> None:
    hydrated = recorded()
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    assert captions(folder, hydrated) == [
        f"{'Figure' if item.label == 'figure' else 'Table'} {item.number} {item.caption}"
        for section in hydrated.sections
        for item in section.items
        if item.number is not None
    ]


def test_markup_in_the_report_prints_as_itself(tmp_path: Path) -> None:
    block = SourceTableBlock(id="sources", title=MARKUP)
    held = [source("base")]
    hydrated = hydrated_of(
        group_of([block], title=MARKUP),
        {block.id: source_table(block, held)},
        held,
        {GWP.id: GWP},
        title=MARKUP,
    )
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert headings(folder, hydrated) == ["Contents", f"1 {MARKUP}"]
    assert captions(folder, hydrated) == [f"Table 1.1 {MARKUP}"]


def test_a_report_of_no_group_typesets_its_cover_and_contents(tmp_path: Path) -> None:
    hydrated = hydrated_of([], {}, [source("base")], {GWP.id: GWP})
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert headings(folder, hydrated) == ["Contents"]
    assert captions(folder, hydrated) == []


def test_two_compiles_of_one_version_answer_the_same_bytes() -> None:
    assert typeset_report(recorded(), LETTERHEAD) == typeset_report(recorded(), LETTERHEAD)


def a_look(tmp_path: Path, source: str) -> Path:
    """A look folder of the shape the core ships: this template and the plain look's fonts."""
    look = tmp_path / "sepia"
    (look / "fonts").mkdir(parents=True)
    for font in (look_folder("plain") / "fonts").iterdir():
        (look / "fonts" / font.name).write_bytes(font.read_bytes())
    (look / "look.typ").write_text(source, "utf-8")
    return look


def test_a_compile_reads_nothing_outside_its_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    look = a_look(tmp_path, '#let report(data) = [#read("../outside.txt")]\n')
    (tmp_path / "outside.txt").write_text("read me", encoding="utf-8")
    monkeypatch.setattr(typeset, "look_folder", lambda name: look)
    with pytest.raises(typst.TypstError):
        typeset_report(recorded(), LETTERHEAD)


def test_a_look_that_draws_its_own_image_has_it_in_the_working_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    look = a_look(
        tmp_path,
        '#let report(data) = [#image("images/mark.png", width: 10mm)]\n',
    )
    (look / "images").mkdir()
    (look / "images" / "mark.png").write_bytes(png())
    monkeypatch.setattr(typeset, "look_folder", lambda name: look)
    folder = typeset_folder(recorded(), LETTERHEAD, tmp_path / "work")
    assert (folder / "images" / "mark.png").read_bytes() == png()
    assert typeset.compile_folder(folder, look / "fonts").startswith(b"%PDF-")


@pytest.mark.parametrize("built", list(BUILT))
def test_each_block_is_drawn_as_its_item_says(tmp_path: Path, built: str) -> None:
    hydrated = BUILT[built]()
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    assert drawn(folder, hydrated) == DRAWN[built]


def test_a_long_table_breaks_across_pages(tmp_path: Path) -> None:
    long_report = a_contribution_of(80)
    short_report = a_contribution_of(3)
    long_folder = typeset_folder(long_report, LETTERHEAD, tmp_path / "long")
    short_folder = typeset_folder(short_report, LETTERHEAD, tmp_path / "short")
    pdf, warnings = typst.compile_with_warnings(
        str(long_folder / "report.typ"), **bound(long_folder, long_report)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    # the 80 rows take one page more than the 3 do: the table breaks across pages and the
    # caption and the footnote follow its last row instead of claiming a page of their own
    assert pages_of(long_folder, long_report) == pages_of(short_folder, short_report) + 1


@pytest.mark.parametrize("look", ["plain", "technical", "declaration"])
def test_each_look_draws_the_cover_fields_as_their_values(tmp_path: Path, look: str) -> None:
    hydrated = in_look(with_cover(recorded()), look)
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    assert covering(folder, hydrated) == [
        "Cliente de prueba",
        "Carlos Gaete-Morales",
        "3",
        "Diciembre 2026",
    ]
    assert "text(" not in " ".join(covering(folder, hydrated))


def test_a_compile_leaves_its_package_folders_empty(tmp_path: Path) -> None:
    hydrated = recorded()
    folder = typeset_folder(hydrated, LETTERHEAD, tmp_path / "work")
    typeset.compile_folder(folder, look_folder(hydrated.document.look) / "fonts")
    assert sorted((folder / "packages").iterdir()) == []
    assert sorted((folder / "cache").iterdir()) == []


def test_the_logo_is_drawn_on_the_cover() -> None:
    logo = png()
    brand = Brand(name="Kimel", logo=BrandLogo(kind="png", sha256=hashlib.sha256(logo).hexdigest()))
    letterhead = Letterhead(brand=brand, logo=logo)
    assert typeset_data(recorded(), letterhead)["logo"] == "logo.png"
    assert b"/Subtype/Image" in typeset_report(recorded(), letterhead)


def test_the_data_the_typesetter_writes_names_the_report_and_the_brand() -> None:
    letterhead = Letterhead(
        brand=Brand(name="Kimel", primary="#1d4f4a", accent="#7fd1c7"), logo=None
    )
    data = typeset_data(recorded(), letterhead)
    assert data["brand"] == {"name": "Kimel", "primary": "#1d4f4a", "accent": "#7fd1c7"}
    assert data["logo"] is None
    report = data["report"]
    assert isinstance(report, dict)
    assert set(report) == set(HydratedReport.model_fields) - {"log"}


def test_a_brand_refuses_a_colour_that_is_no_hex_triplet() -> None:
    with pytest.raises(ValidationError):
        Brand(primary="#1d4f4")
    with pytest.raises(ValidationError):
        Brand(accent="navy")


def test_a_logo_is_told_by_its_first_bytes_and_held_to_its_size() -> None:
    assert logo_kind(png()) == "png"
    assert logo_kind(b"\xff\xd8\xff\xe0" + b"\x00" * 8) == "jpeg"
    with pytest.raises(Invalid) as raised:
        logo_kind(b"GIF89a\x00\x00")
    assert repr(b"GIF89a\x00\x00") in str(raised.value)
    with pytest.raises(Invalid) as long:
        logo_kind(png() + b"\x00" * (LOGO_BYTES - len(png()) + 1))
    assert str(LOGO_BYTES) in str(long.value)
