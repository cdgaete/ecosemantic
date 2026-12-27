"""The typesetter: a hydrated report compiled as a PDF in a shipped look, under a brand, reading
only its working folder and the look's own fonts, and the shape of the brand it prints."""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import string
import struct
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ElementTree
import zlib
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import numpy as np
import pytest
import typst
from pydantic import ValidationError

from ecosemantic.compute.charts import BarsChart, Ring
from ecosemantic.compute.headline import headline_of
from ecosemantic.compute.narrative import verify_narrative
from ecosemantic.compute.parameter_table import parameter_rows, spread_words
from ecosemantic.compute.presentation import (
    GAP_LINES,
    about_of,
    body_parts,
    charted,
    draft_of,
    opening_of,
    prose_runs,
    report_methods,
    sections_of,
    whole_of,
)
from ecosemantic.compute.reports import (
    CitedText,
    Draft,
    DraftLine,
    HydratedBlock,
    HydratedImage,
    HydratedNarrative,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    NarrativeCheck,
    PrintedFact,
    RunDraws,
    SourceBoundary,
    TextPart,
    TextRun,
    comparison_table,
    evaluate_gate,
    graph_of,
    look_state,
    report_check,
    sensitivity_table,
    source_table,
    unavailable_table,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stage_graph import StageGraph, stage_graph
from ecosemantic.compute.stage_inputs import stage_inputs_table as _stage_inputs_table
from ecosemantic.compute.stage_layout import DRAWING_WIDTH, label_lines, stage_layout
from ecosemantic.compute.stage_matrix import matrix_table as _matrix_table
from ecosemantic.compute.stages import StagePart, StageSplit, taken_away
from ecosemantic.compute.titles import title_of
from ecosemantic.compute.words import printed_number, report_words, said
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Case, Method, Parameter, ProductSystem, Uncertainty
from ecosemantic.model.refs import DemandItem, ForegroundRef
from ecosemantic.ports.brand import LOGO_BYTES, Brand, BrandLogo, logo_kind
from ecosemantic.ports.images import ImageKind, ReportImage, report_image
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    BlockWidth,
    CaseBand,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NamedGroup,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportBlock,
    ReportCover,
    ReportDocument,
    ResultFact,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
    StageOrder,
    TakenTemplate,
)
from ecosemantic.ports.types import MonteCarloCategory, MonteCarloSummary, Score, TreeNode
from ecosemantic.tables import typeset
from ecosemantic.tables.looks import held_looks, look_folder
from ecosemantic.tables.typeset import Letterhead, typeset_data, typeset_folder, typeset_report
from tests.compute.test_presentation import by_process, prose
from tests.compute.test_reports import (
    FIXTURE_DATABASE,
    GWP,
    _legacy_split,
    attribution_table,
    category,
    contribution_table,
    hotspot,
    no_cut,
    rollup_table,
    run_of,
    score,
    source,
    stage_input,
    stage_part,
    staged,
    titles_of,
)
from tests.compute.test_stage_graph import avoided_entry, copper
from tests.compute.test_stage_graph import staged as copper_split
from tests.compute.test_stage_layout import (
    STRESS,
    STRESS_ARROWS,
    a_graph,
    chain_arrows,
    chained,
    stress_graph,
)
from tests.ports.test_images import JPEG, turned
from tests.ports.test_images import png as sized
from tests.tables.drawn_shapes import Shape, _joined, _matrix, drawn_shapes
from tests.tables.test_looks import exponent_as_drawn
from tests.tables.test_report_export import citing_hydrated


def split_separate(parts: Sequence[StagePart], total: float, apart: Sequence[str]) -> StageSplit:
    held = {part.stage: part for part in parts if part.stage is not None}
    separate = [held[name] for name in apart if name in held]
    names = {part.stage for part in separate}
    counted = [part for part in parts if part.stage not in names]
    return StageSplit(
        counted=counted,
        separate=separate,
        total=total if not separate else sum(part.score for part in counted),
        avoided=[],
        counted_avoided=[],
    )


def stage_inputs_table(block, source, result, method, language):
    split = (
        result
        if isinstance(result, StageSplit)
        else StageSplit(
            counted=list(result.stages or []),
            separate=[],
            total=result.total.value,
            avoided=[],
            counted_avoided=[],
        )
    )
    return _stage_inputs_table(block, source, split, method, language)


def matrix_table(block, source, splits, methods, language):
    converted = {
        method_id: value if isinstance(value, StageSplit) else _legacy_split(value, source)
        for method_id, value in splits.items()
    }
    return _matrix_table(block, source, converted, methods, language)


REPOSITORY = Path(__file__).resolve().parents[2]
RECORDED = REPOSITORY / "page" / "tests" / "fixtures" / "report.json"
LETTERHEAD = Letterhead(brand=Brand(name="Kimel Tech SpA"), logo=None)
RUN = uuid.UUID(int=11)
REASON = "a tornado study is a calculation the calculation port does not offer"
OPEN_POINT = "the number 2024 at 3 is typed, not cited"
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
WIDE_INDICATORS = [
    Method.of(
        (FIXTURE_DATABASE.name, "EF v3.1", f"category {index}", f"indicator {index}"),
        "kg CO2-Eq",
        direction=None,
        caveat=None,
    )
    for index in range(12)
]


def recorded() -> HydratedReport:
    """The report the page's fixtures hold, as a server hydrated it."""
    held = json.loads(RECORDED.read_text(encoding="utf-8"))
    return HydratedReport.model_validate(held["value"])


def recorded_images() -> dict[str, bytes]:
    """The bytes of each image the recorded report holds, built at the size it records."""
    return {
        block_id: sized(record.width, record.height)
        for block_id, record in recorded().document.images.items()
    }


def with_document(hydrated: HydratedReport, document: ReportDocument) -> HydratedReport:
    """The report reading this document in the look it draws."""
    return hydrated.model_copy(
        update={"document": document, "look": look_state(document, held_looks())}
    )


def with_settings(hydrated: HydratedReport, look: str, settings: LookSettings) -> HydratedReport:
    """The report reading a document in this look with these settings stated."""
    document = hydrated.document.model_copy(update={"look": look, "settings": settings})
    return with_document(hydrated, document)


def in_look(hydrated: HydratedReport, look: str) -> HydratedReport:
    """The report printed in the look of this name."""
    document = hydrated.document.model_copy(update={"look": look})
    return with_document(hydrated, document)


def gas_glyphs(look: str) -> bool:
    """Whether the look sets the gases as their glyphs."""
    return look in ("briefing", "editorial", "sheet")


def hydrated_of(
    groups: Sequence[NamedGroup],
    blocks: Mapping[str, HydratedBlock],
    sources: Sequence[HydratedSource],
    methods: Mapping[str, Method],
    title: str = "Study",
    language: Language = "en",
    images: Mapping[str, ReportImage] | None = None,
    draws: Mapping[str, RunDraws] | None = None,
    boundaries: Sequence[SourceBoundary] = (),
    settings: LookSettings | None = None,
) -> HydratedReport:
    """A report over these blocks, numbered and captioned as the server numbers and captions it."""
    document = ReportDocument(
        id=uuid.UUID(int=9),
        title=title,
        language=language,
        sources=[
            SourceRef(
                alias=held.alias,
                product_system_id=held.product_system_id,
                content_hash=held.content_hash,
            )
            for held in sources
        ],
        groups=list(groups),
        images={} if images is None else dict(images),
        settings=LookSettings() if settings is None else settings,
    )
    held = {one.alias: one for one in sources}
    report_blocks = {block.id: block for group in groups for block in group.blocks}
    blocks = {
        block_id: (
            charted(
                report_blocks[block_id],
                held_block,
                held,
                language,
                None if draws is None else draws.get(block_id),
            )
            if isinstance(held_block, HydratedTable) and block_id in report_blocks
            else held_block
        )
        for block_id, held_block in blocks.items()
    }
    sections = sections_of(document, blocks, held, methods, language, titles_of(document))
    opening = opening_of(document, blocks, held, methods, language, titles_of(document))
    items = {item.id: item for section in whole_of(opening, sections) for item in section.items}
    check = report_check(document, 2, list(sources), blocks, {}, list(boundaries), items=items)
    return HydratedReport(
        document=document,
        words=report_words(language),
        look=look_state(document, held_looks()),
        seq=2,
        log=[],
        sources=list(sources),
        blocks=dict(blocks),
        values={},
        figures=[],
        methods=report_methods(document, methods),
        sections=sections,
        opening=opening,
        about=about_of(document, sources, methods, language),
        check=check,
        draft=draft_of(whole_of(opening, sections), blocks, check, language),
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
    table = comparison_table(block, {one.alias: one for one in sources}, scores, methods, "en")
    return hydrated_of(group_of([block]), {block.id: table}, sources, methods)


def of_a_wide_table() -> HydratedReport:
    """A comparison of eleven sources under twelve indicators: eleven drawn value columns."""
    aliases = [f"s{index}" for index in range(11)]
    sources = [source(alias) for alias in aliases]
    methods = {one.id: one for one in WIDE_INDICATORS}
    block = ComparisonBlock(
        id="scores", aliases=aliases, method_ids=[one.id for one in WIDE_INDICATORS]
    )
    scores = {
        alias: {one.id: score(4.0 + index, one) for index, one in enumerate(WIDE_INDICATORS)}
        for alias in aliases
    }
    table = comparison_table(block, {one.alias: one for one in sources}, scores, methods, "en")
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
    table = contribution_table(block, source("base"), result, GWP, "en")
    return hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})


def of_a_spread() -> HydratedReport:
    """A Monte Carlo spread of one row."""
    block = SensitivityBlock(id="spread", alias="base", mode="monte_carlo", run_id=RUN)
    table = sensitivity_table(block, source("base"), run_of([category(GWP, 4.2)], [GWP]), "en")
    return hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})


def of_an_unavailable_study(language: Language = "en") -> HydratedReport:
    """A study the calculation port does not offer: a reason and no figure."""
    block = SensitivityBlock(id="spread", alias="base", mode="tornado")
    table = unavailable_table(block, "not_available", ["outside_the_engine"], REASON)
    return hydrated_of(
        group_of([block]),
        {block.id: table},
        [source("base")],
        {GWP.id: GWP},
        language=language,
    )


def of_two_halves() -> HydratedReport:
    """Two contributions that stand side by side."""
    first = ContributionBlock(id="one", alias="base", method_id=GWP.id, by="process", width="half")
    second = ContributionBlock(id="two", alias="base", method_id=GWP.id, by="process", width="half")
    blocks: dict[str, HydratedBlock] = {
        "one": contribution_table(first, source("base"), by_process([2.0, 2.0]), GWP, "en"),
        "two": contribution_table(second, source("base"), by_process([3.0, 1.0]), GWP, "en"),
    }
    return hydrated_of(group_of([first, second]), blocks, [source("base")], {GWP.id: GWP})


def of_an_exponent(place: str) -> HydratedReport:
    """A report printing 2,852 × 10⁻⁵ in the one place `place` names: a table cell, a figure
    caption or a prose paragraph, each drawn through `report(data)`."""
    printed = printed_number(2.852e-5, 4, "es")
    if place == "a prose paragraph":
        block = NarrativeBlock(id="read", body=printed)
        narrative = HydratedNarrative(
            kind="narrative",
            id="read",
            title="",
            prompt="",
            check=NarrativeCheck(
                rendered=None,
                terms={},
                missing=[],
                causes=[],
                bare_numbers=[],
                claim_errors=[],
                staleness="none",
                moved=[],
                moved_sources=[],
                open_points=[],
            ),
            runs=[TextRun(text=printed)],
            parts=[TextPart(text=printed)],
            moved=[],
        )
        return hydrated_of(
            group_of([block]), {block.id: narrative}, [source("base")], {GWP.id: GWP}, language="es"
        )
    title = printed if place == "a figure caption" else ""
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", digits=4, title=title
    )
    parts = [2.852e-5] if place == "a table cell" else [4.0]
    table = contribution_table(block, source("base"), by_process(parts), GWP, "es")
    return hydrated_of(
        group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP}, language="es"
    )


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


def with_draft(hydrated: HydratedReport, lines: Sequence[str]) -> HydratedReport:
    """The report opening with a notice listing these lines."""
    draft = Draft(
        heading="Draft · incomplete",
        lines=[
            DraftLine(section_id="findings", block_id=f"line{index}", text=line)
            for index, line in enumerate(lines)
        ],
        groups=[],
        next="review",
    )
    return hydrated.model_copy(update={"draft": draft})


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
        group_of([block]), {block.id: source_table(block, sources, "en")}, sources, {GWP.id: GWP}
    )


def a_contribution_of(rows: int) -> HydratedReport:
    """A report whose only block is a contribution table over this many processes."""
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="table"
    )
    table = contribution_table(block, source("base"), by_process([1.0] * rows), GWP, "en")
    return hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})


def gapped_narrative() -> HydratedNarrative:
    """A narrative holding a term the report answers no figure for, and a point it leaves open."""
    return HydratedNarrative(
        kind="narrative",
        id="read",
        title="",
        prompt="",
        check=NarrativeCheck(
            rendered=None,
            terms={},
            missing=["score:base:m_0000000000: the values hold no such figure"],
            causes=["figure_missing"],
            bare_numbers=[],
            claim_errors=[],
            staleness="none",
            moved=[],
            moved_sources=[],
            open_points=[OPEN_POINT],
        ),
        parts=[TextPart(text="It scores.")],
        moved=[],
    )


def of_two_gaps() -> HydratedReport:
    """A study the port does not offer and a narrative that draws no prose, in one section."""
    study = SensitivityBlock(id="spread", alias="base", mode="tornado")
    narrative = NarrativeBlock(id="read", body="It scores.")
    blocks: dict[str, HydratedBlock] = {
        "spread": unavailable_table(study, "not_available", ["outside_the_engine"], REASON),
        "read": gapped_narrative(),
    }
    return hydrated_of(group_of([study, narrative]), blocks, [source("base")], {GWP.id: GWP})


def of_a_prompt(language: Language = "en") -> HydratedReport:
    """A report whose one narrative holds a prompt in place of its body."""
    prompt = "Write the findings about the mix."
    block = NarrativeBlock(id="read", prompt=prompt)
    check = verify_narrative(block, {}, {}, {})
    narrative = HydratedNarrative(
        kind="narrative",
        id="read",
        title="",
        prompt=prompt,
        check=check,
        runs=prose_runs(block, {}, {}, {}, {"base": source("base")}, {GWP.id: GWP}, {}, language),
        parts=[],
        moved=[],
    )
    return hydrated_of(
        group_of([block]),
        {"read": narrative},
        [source("base")],
        {GWP.id: GWP},
        language=language,
    )


def of_a_failing_gate(title: str = "Compliance") -> HydratedReport:
    """A source table that draws, and a gate failing on metadata its source does not carry."""
    held = [source("base", role="background")]
    block = SourceTableBlock(id="sources")
    gate = GateBlock(
        id="checks",
        title=title,
        checks=["required_metadata"],
        required_metadata={"background": ["owner"]},
    )
    blocks: dict[str, HydratedBlock] = {
        "sources": source_table(block, held, "en"),
        "checks": evaluate_gate(gate, held, [], [], "en", {}),
    }
    return hydrated_of(group_of([block, gate]), blocks, held, {GWP.id: GWP})


def a_long_draft() -> HydratedReport:
    """A draft of eighty rows and a study the port does not offer, running past one page."""
    parts = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    study = SensitivityBlock(id="spread", alias="base", mode="tornado")
    blocks: dict[str, HydratedBlock] = {
        "parts": contribution_table(parts, source("base"), by_process([1.0] * 80), GWP, "en"),
        "spread": unavailable_table(study, "not_available", ["outside_the_engine"], REASON),
    }
    return hydrated_of(group_of([parts, study]), blocks, [source("base")], {GWP.id: GWP})


def of_a_partial_table() -> HydratedReport:
    """A roll-up that sums one of its two sources, the other one unread."""
    block = RollupBlock(id="roll", aliases=["a", "b"], method_id=GWP.id, by="source")
    sources = [source("a", state="system_missing"), source("b")]
    read = {"b": staged(4.0, [stage_part("use", 4.0, 4.0)])}
    table = rollup_table(block, {one.alias: one for one in sources}, read, GWP, "en")
    return hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})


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
    "an unavailable sensitivity": ["gap"],
    "a source table of eleven sources and their metadata": ["table"],
    "two half-width contributions": ["bars", "bars"],
}


def bound(folder: Path, hydrated: HydratedReport) -> dict[str, object]:
    """The bounds a compile or a query of this working folder reads it under: the folder as its
    root, the look's own fonts as its only fonts and its two package folders."""
    fonts = look_folder(hydrated.look.name) / "fonts"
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
    return len(page_images(folder, hydrated))


def page_images(folder: Path, hydrated: HydratedReport) -> list[bytes]:
    """Each page the working folder compiles to, as a PNG at 72 pixels an inch."""
    images = typst.Compiler(str(folder / "report.typ"), **bound(folder, hydrated)).compile(
        format="png", ppi=72
    )
    return images if isinstance(images, list) else [images]


def document_text(folder: Path, hydrated: HydratedReport) -> str:
    """Every text the document draws, read from its HTML export: typst locates no text element,
    and a par reaches only content the markup wraps, not the body of an item's block."""
    html = typst.Compiler(str(folder / "report.typ"), **bound(folder, hydrated)).compile(
        format="html"
    )
    assert isinstance(html, bytes)
    return html.decode("utf-8")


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


def figure_text(folder: Path, hydrated: HydratedReport) -> str:
    """Every text the figures of the working folder draw, read from their bodies."""
    return " ".join(
        text for body in queried(folder, hydrated, "figure", "body") for text in texts_of(body)
    )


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
    folder = typeset_folder(hydrated, LETTERHEAD, recorded_images(), tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert pdf.startswith(b"%PDF-")
    assert warnings == []
    assert headings(folder, hydrated) == [
        "Contents",
        *[f"{section.number} {section.title}" for section in hydrated.sections],
    ]


@pytest.mark.parametrize("look", ["plain", "technical", "declaration"])
def test_each_look_sets_the_report_s_language(tmp_path: Path, look: str) -> None:
    hydrated = in_look(of_a_spanish_report(), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    look_source = (folder / "look.typ").read_text(encoding="utf-8")
    assert "lang: data.report.document.language" in look_source
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert [text_of(one) for one in queried(folder, hydrated, "outline", "title")] == ["Contenido"]
    versions = [text_of(one) for one in queried(folder, hydrated, "<ecosemantic-version>")]
    assert versions and all(text.startswith("versión ") for text in versions)

    english = in_look(recorded(), look)
    english_folder = typeset_folder(english, LETTERHEAD, recorded_images(), tmp_path / "english")
    assert [text_of(one) for one in queried(english_folder, english, "outline", "title")] == [
        "Contents"
    ]
    english_versions = [
        text_of(one) for one in queried(english_folder, english, "<ecosemantic-version>")
    ]
    assert english_versions and all(text.startswith("version ") for text in english_versions)

    draft = in_look(of_an_unavailable_study("es"), look)
    draft_folder = typeset_folder(draft, LETTERHEAD, {}, tmp_path / "draft")
    draft_versions = [text_of(one) for one in queried(draft_folder, draft, "<ecosemantic-version>")]
    assert draft_versions and all(text.startswith("Borrador · versión ") for text in draft_versions)


@pytest.mark.parametrize("look", ["plain", "technical", "declaration"])
def test_each_look_typesets_a_wide_table_with_no_warning(tmp_path: Path, look: str) -> None:
    hydrated = in_look(of_a_wide_table(), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")


def test_a_wide_table_takes_a_landscape_page_and_keeps_its_footer(tmp_path: Path) -> None:
    hydrated = of_a_wide_table()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    images = page_images(folder, hydrated)
    sizes = [struct.unpack(">II", image[16:24]) for image in images]
    assert sum(1 for width, height in sizes if width > height) == 1
    versions = queried(folder, hydrated, "<ecosemantic-version>")
    assert len(versions) == len(images)
    assert all(text_of(version).startswith("version ") for version in versions)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("place", ["a figure caption", "a prose paragraph", "a table cell"])
def test_an_exponent_is_drawn_whole_in_every_look(tmp_path: Path, look: str, place: str) -> None:
    hydrated = in_look(of_an_exponent(place), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    mantissa, break_, exponent = printed_number(2.852e-5, 4, "es").partition("\u202f×\u202f10")
    assert (mantissa, break_, exponent) == ("2,852", "\u202f×\u202f10", "⁻⁵")
    text = document_text(folder, hydrated)
    assert mantissa + break_ in text
    assert exponent_as_drawn(look, exponent) in text


def test_tables_are_set_unjustified_with_unhyphenated_headings(tmp_path: Path) -> None:
    hydrated = of_eight_indicators()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    source = (folder / "draw.typ").read_text(encoding="utf-8")
    for name in ("#let table-of", "#let transposed-of", "#let source-table-grid", "#let listed-of"):
        assert name in source
        body = source.split(name, 1)[1].split("\n#let ", 1)[0]
        assert "set par(justify: false)" in body
        assert "hyphenate: false" in body


def of_a_source_table_and_a_bar_chart() -> HydratedReport:
    """A source table with a listed metadata value and a bar chart."""
    sources = [source("base", metadata={"declared_unit": "x" * 41})]
    table = SourceTableBlock(id="sources")
    part = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    blocks: dict[str, HydratedBlock] = {
        "sources": source_table(table, sources, "es"),
        "parts": contribution_table(part, sources[0], by_process([2.0, 2.0]), GWP, "es"),
    }
    return hydrated_of(group_of([table, part]), blocks, sources, {GWP.id: GWP}, language="es")


def test_source_table_lead_listed_sources_and_chart_labels_are_set_left_unjustified(
    tmp_path: Path,
) -> None:
    hydrated = of_a_source_table_and_a_bar_chart()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    source = (folder / "draw.typ").read_text(encoding="utf-8")
    for name in ("#let lead-of", "#let listed-of", "#let bars-of", "#let interval-of"):
        assert name in source
        body = source.split(name, 1)[1].split("\n#let ", 1)[0]
        assert "justify: false" in body and "justify: true" not in body
        assert "hyphenate: false" in body and "hyphenate: true" not in body
    lead = source.split("#let lead-of", 1)[1].split("\n#let ", 1)[0]
    assert "set align(left)" in lead
    listed = source.split("#let listed-of", 1)[1].split("\n#let ", 1)[0]
    assert "set align(left)" in listed


def test_a_chart_is_drawn_with_its_caption_in_an_unbreakable_block(tmp_path: Path) -> None:
    hydrated = of_two_halves()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    source = (folder / "draw.typ").read_text(encoding="utf-8")
    body = source.split("#let draw-item", 1)[1].split("\n#let ", 1)[0]
    assert "block(breakable: false" in body
    assert "item.chart != none" in body


def test_the_typesetter_answers_the_pdf_of_the_report() -> None:
    held = recorded()
    assert typeset_report(held, LETTERHEAD, recorded_images()).startswith(b"%PDF-")


def test_each_numbered_item_is_captioned_by_its_number(tmp_path: Path) -> None:
    sources = [source("base")]
    part = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    blocks: dict[str, HydratedBlock] = {
        "sources": source_table(SourceTableBlock(id="sources"), sources, "en"),
        "parts": contribution_table(part, sources[0], by_process([2.0, 2.0]), GWP, "en"),
    }
    hydrated = hydrated_of(
        group_of([SourceTableBlock(id="sources"), part]), blocks, sources, {GWP.id: GWP}
    )
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    assert captions(folder, hydrated) == [
        "Table 1.1 Sources",
        "Figure 1.2 Climate change: fossil, GWP100 of base, by process",
    ]


def of_a_spanish_report() -> HydratedReport:
    sources = [source("base")]
    part = ContributionBlock(id="parts", alias="base", method_id=GWP.id, by="process")
    blocks: dict[str, HydratedBlock] = {
        "sources": source_table(SourceTableBlock(id="sources"), sources, "es"),
        "parts": contribution_table(part, sources[0], by_process([2.0, 2.0]), GWP, "es"),
    }
    return hydrated_of(
        group_of([SourceTableBlock(id="sources"), part]),
        blocks,
        sources,
        {GWP.id: GWP},
        language="es",
    )


def test_a_spanish_report_is_captioned_in_spanish(tmp_path: Path) -> None:
    hydrated = of_a_spanish_report()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    items = hydrated.sections[0].items
    assert captions(folder, hydrated) == [
        f"Tabla {items[0].number} {items[0].caption}",
        f"Figura {items[1].number} {items[1].caption}",
    ]
    assert items[0].caption == "Fuentes"


def test_a_recorded_report_captions_each_item_by_its_number(tmp_path: Path) -> None:
    hydrated = recorded()
    folder = typeset_folder(hydrated, LETTERHEAD, recorded_images(), tmp_path / "work")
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
        {block.id: source_table(block, held, "en")},
        held,
        {GWP.id: GWP},
        title=MARKUP,
    )
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert headings(folder, hydrated) == ["Contents", f"1 {MARKUP}"]
    assert captions(folder, hydrated) == [f"Table 1.1 {MARKUP}"]


def test_a_report_of_no_group_typesets_its_cover_and_contents(tmp_path: Path) -> None:
    hydrated = hydrated_of([], {}, [source("base")], {GWP.id: GWP})
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert headings(folder, hydrated) == ["Contents"]
    assert captions(folder, hydrated) == []


DECLARED = "un kilogramo de cátodo de cobre Grado A en la puerta de la refinería"


def of_a_headline(language: Language = "es") -> HydratedReport:
    """A report whose one section holds a headline result with its per line and its facts."""
    headline = KeyResultBlock(
        id="result",
        title="Resultado",
        alias="base",
        method_id=GWP.id,
        per="declared_unit",
        facts=[
            ResultFact(label="Límite del sistema", key="system_boundary"),
            ResultFact(label="Año", key="year"),
        ],
    )
    held = source(
        "base",
        variant="Base case",
        label="Caso base: red SEN 2024",
        metadata={
            "declared_unit": DECLARED,
            "system_boundary": "de la cuna a la puerta",
            "year": 2024,
        },
    )
    answered = headline_of(
        headline,
        held,
        [DemandItem(ref=ForegroundRef(code="refining"), amount=1.0)],
        Score(value=4.466684873780768, unit=GWP.unit, method_id=GWP.id),
        GWP,
        language,
        split_separate(
            staged(
                4.466684873780768, [stage_part("A", 4.466684873780768, 4.466684873780768)]
            ).stages
            or [],
            4.466684873780768,
            [],
        ),
    )
    return hydrated_of(
        group_of([headline]),
        {headline.id: answered},
        [held],
        {GWP.id: GWP},
        language=language,
    )


@pytest.mark.parametrize("look", held_looks())
def test_each_look_draws_a_headline_in_one_column(tmp_path: Path, look: str) -> None:
    hydrated = in_look(of_a_headline(), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert drawn(folder, hydrated) == ["headline"]
    text = document_text(folder, hydrated)
    for held in (
        "4,467",
        "kg CO₂-Eq" if gas_glyphs(look) else "kg CO2-Eq",
        f"por {DECLARED}",
        "Caso base: red SEN 2024",
        "IPCC 2021: Climate change: fossil, GWP100",
        "Límite del sistema",
        "de la cuna a la puerta",
        "Año",
        "2024",
    ):
        assert held in text


def test_two_compiles_of_one_version_answer_the_same_bytes() -> None:
    held = recorded()
    images = recorded_images()
    assert typeset_report(held, LETTERHEAD, images) == typeset_report(held, LETTERHEAD, images)


def of_a_headline_with_a_stage_reported_separately(language: Language = "en") -> HydratedReport:
    """A report whose one section holds a headline naming a stage reported separately."""
    headline = KeyResultBlock(
        id="result",
        title="Result",
        alias="base",
        method_id=GWP.id,
        digits=3,
        per="declared_unit",
    )
    held = source("base", metadata={"declared_unit": DECLARED}, apart=["D"])
    split = staged(
        2.0,
        [stage_part("A", 3.0, 2.0), stage_part("B", 1.0, 2.0), stage_part("D", -2.0, 2.0)],
    )
    answered = headline_of(
        headline,
        held,
        [DemandItem(ref=ForegroundRef(code="refining"), amount=1.0)],
        Score(value=2.0, unit=GWP.unit, method_id=GWP.id),
        GWP,
        language,
        split_separate(split.stages or [], split.total.value, ["D"]),
    )
    return hydrated_of(
        group_of([headline]),
        {headline.id: answered},
        [held],
        {GWP.id: GWP},
        language=language,
    )


@pytest.mark.parametrize("look", held_looks())
def test_each_look_prints_the_line_of_a_headline_with_a_stage_reported_separately(
    tmp_path: Path, look: str
) -> None:
    hydrated = in_look(of_a_headline_with_a_stage_reported_separately(), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    answered = hydrated.blocks["result"]
    assert answered.form == "headline"
    text = document_text(folder, hydrated)
    apart = (
        answered.separate if not gas_glyphs(look) else answered.separate.replace("CO2", "CO\u2082")
    )
    assert apart in text
    assert text.index(answered.per) < text.index(apart)


def of_a_headline_with_a_credit(apart: list[str]) -> HydratedReport:
    """A report whose one section holds a headline of a score with a credit below zero."""
    headline = KeyResultBlock(
        id="result",
        title="Result",
        alias="base",
        method_id=GWP.id,
        digits=3,
        per="declared_unit",
    )
    held = source("base", metadata={"declared_unit": DECLARED}, apart=apart)
    split = staged(
        -2.0,
        [
            stage_part("A", 3.0, -2.0),
            stage_part("B", 1.0, -2.0),
            stage_part("D", -2.0, -2.0),
            stage_part("E", -4.0, -2.0),
        ],
    )
    answered = headline_of(
        headline,
        held,
        [DemandItem(ref=ForegroundRef(code="refining"), amount=1.0)],
        Score(value=-2.0, unit=GWP.unit, method_id=GWP.id),
        GWP,
        "en",
        split_separate(split.stages or [], split.total.value, apart),
    )
    stage_split = split_separate(split.stages, split.total.value, apart)
    boundary = SourceBoundary(
        alias="base",
        counted=[part.stage for part in stage_split.counted if part.stage is not None],
        stages_out=list(apart),
        decided=True,
        counts_avoided=False,
        separates_avoided=False,
        taken={GWP.id: taken_away(stage_split)},
        unmarked=[],
        counted_avoided=[],
    )
    return hydrated_of(
        group_of([headline]),
        {headline.id: answered},
        [held],
        {GWP.id: GWP},
        language="en",
        boundaries=[boundary],
    )


@pytest.mark.parametrize("look", held_looks())
def test_each_look_prints_a_headline_s_credit_directly_under_its_separate_line(
    tmp_path: Path, look: str
) -> None:
    hydrated = in_look(of_a_headline_with_a_credit(["D"]), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    answered = hydrated.blocks["result"]
    assert answered.form == "headline"
    text = document_text(folder, hydrated)
    apart = (
        answered.separate if not gas_glyphs(look) else answered.separate.replace("CO2", "CO\u2082")
    )
    taken = answered.taken if not gas_glyphs(look) else answered.taken.replace("CO2", "CO\u2082")
    assert apart and taken
    assert text.index(answered.per) < text.index(apart) < text.index(taken)


@pytest.mark.parametrize("look", held_looks())
def test_each_look_prints_a_headline_s_credit_in_the_separate_line_s_place(
    tmp_path: Path, look: str
) -> None:
    hydrated = in_look(of_a_headline_with_a_credit([]), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    answered = hydrated.blocks["result"]
    assert answered.form == "headline"
    assert answered.separate == "" and answered.taken
    text = document_text(folder, hydrated)
    taken = answered.taken if not gas_glyphs(look) else answered.taken.replace("CO2", "CO\u2082")
    assert text.index(answered.per) < text.index(taken)


THREE_LINES = "Concentración Electrorrefinería Formación"

GRAPH_DOCUMENT = """#set page(width: 511pt, margin: 0pt)
#import "draw.typ": *
{style_import}
#let data = json("data.json")
#let block = json("block.json")
#call
#context [
  #metadata((
    marks: query(metadata)
      .filter(item => type(item.value) == dictionary and "graph_part" in item.value)
      .map(item => (
        value: item.value,
        x: item.location().position().x.pt(),
        y: item.location().position().y.pt(),
      )),
  )) <positions>
]
"""


STAGE_FILL = "#efefef"


def graph_marks(folder: Path, hydrated: HydratedReport, room: str | None) -> tuple[list[dict], int]:
    """What the drawn graph of this working folder marks, with the page position of each mark, and
    how many boxes the page fills with the stage fill."""
    block = hydrated.blocks["model"]
    (folder / "data.json").write_text(
        json.dumps({"brand": typeset_data(hydrated, LETTERHEAD)["brand"]}), encoding="utf-8"
    )
    (folder / "block.json").write_text(json.dumps(block.model_dump(mode="json")), encoding="utf-8")
    call = (
        "graph-of(data, block, black)"
        if room is None
        else f"graph-of(data, block, black, room: {room})"
    )
    (folder / "graph.typ").write_text(GRAPH_DOCUMENT.replace("#call", f"#{call}"), encoding="utf-8")
    answer = typst.query(
        str(folder / "graph.typ"),
        "<positions>",
        field="value",
        format="json",
        **bound(folder, hydrated),
    )
    assert isinstance(answer, str)
    [held] = json.loads(answer)
    svg = typst.Compiler(str(folder / "graph.typ"), **bound(folder, hydrated)).compile(format="svg")
    assert isinstance(svg, bytes)
    return held["marks"], svg.decode("utf-8").count(f'fill="{STAGE_FILL}"')


def of_a_three_line_label() -> HydratedReport:
    """The copper model with one stage named across three lines."""
    graph = graph_of_result(copper(), copper_split(), 1.0, "es")
    assert graph is not None
    named = [
        node.model_copy(update={"label": THREE_LINES}) if node.key == "water" else node
        for node in graph.nodes
    ]
    return graph_report(graph.model_copy(update={"nodes": named}))


@pytest.mark.parametrize("room", [None, "60pt"])
def test_a_three_line_box_stands_its_figure_below_its_lines(
    tmp_path: Path, room: str | None
) -> None:
    report = of_a_three_line_label()
    held = report.blocks["model"]
    assert held.form == "graph" and held.graph is not None and held.layout is not None
    drawing = held.layout.roomy if room is None else held.layout.close
    assert drawing is not None
    water = next(stage for stage in drawing.stages if stage.key == "water")
    assert len(water.lines) == 3
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks, filled = graph_marks(folder, report, room)
    assert filled == len(held.graph.nodes)
    origin = next(mark for mark in marks if mark["value"]["graph_part"] == "origin")
    lines = next(
        mark
        for mark in marks
        if mark["value"].get("graph_stage") == "water" and mark["value"]["graph_part"] == "lines"
    )
    figure = next(
        mark
        for mark in marks
        if mark["value"].get("graph_stage") == "water" and mark["value"]["graph_part"] == "figure"
    )
    top = origin["y"] + water.y
    bottom = top + water.height
    assert top <= lines["y"] <= top + water.height
    assert figure["y"] >= lines["y"] + 3 * 8.5
    assert figure["y"] + 10.5 <= bottom


def graph_of_result(system, result, quantity, language, apart=None):
    """The graph of this staged result with these stages reported separately."""
    assert result.stages is not None
    split = split_separate(result.stages, result.total.value, apart or [])
    return stage_graph(system, {}, split, result.total.unit, quantity, language)


def graph_report(
    graph: StageGraph,
    language: Language = "es",
    split: StageSplit | None = None,
    quantity: float = 1.0,
    apart: list[str] | None = None,
) -> HydratedReport:
    """A report whose one section holds this graph as a model_graph block."""
    block = ModelGraphBlock(id="model", title="El modelo", alias="base", method_id=GWP.id)
    held_split = (
        StageSplit(counted=[], separate=[], total=graph.total, avoided=[], counted_avoided=[])
        if split is None
        else split
    )
    held = source("base", quantity=1.0, apart=apart or [])
    answered = graph_of(block, graph, held_split, quantity, language)
    return hydrated_of(
        group_of([block]), {block.id: answered}, [held], {GWP.id: GWP}, language=language
    )


def of_a_drawn_graph() -> HydratedReport:
    """The copper model as its seven stages and ten arrows, drawn roomy or closed up."""
    graph = graph_of_result(copper(), copper_split(), 1.0, "es")
    assert graph is not None and stage_layout(graph).form == "drawn"
    return graph_report(graph)


def of_a_separate_graph() -> HydratedReport:
    """The copper model with its water stage reported separately."""
    result = copper_split()
    assert result.stages is not None
    split = split_separate(result.stages, result.total.value, ["water"])
    graph = stage_graph(copper(), {}, split, result.total.unit, 1.0, "es")
    assert graph is not None
    return graph_report(graph, split=split, apart=["water"])


@pytest.mark.parametrize("look", held_looks())
def test_each_look_states_the_words_of_a_node_separate(tmp_path: Path, look: str) -> None:
    hydrated = in_look(of_a_separate_graph(), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    held = hydrated.blocks["model"]
    assert held.form == "graph" and held.graph is not None
    node = next(node for node in held.graph.nodes if node.key == "water")
    text = figure_text(folder, hydrated)
    assert node.label in text
    assert node.printed in text
    assert held.note in text


def test_a_stage_reported_separately_is_dashed_in_the_drawn_graph(tmp_path: Path) -> None:
    hydrated = of_a_separate_graph()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    block = hydrated.blocks["model"]
    (folder / "data.json").write_text(
        json.dumps({"brand": typeset_data(hydrated, LETTERHEAD)["brand"]}), encoding="utf-8"
    )
    (folder / "block.json").write_text(json.dumps(block.model_dump(mode="json")), encoding="utf-8")
    (folder / "graph.typ").write_text(
        GRAPH_DOCUMENT.replace("#call", "#graph-of(data, block, black)"), encoding="utf-8"
    )
    svg = typst.Compiler(str(folder / "graph.typ"), **bound(folder, hydrated)).compile(format="svg")
    assert isinstance(svg, bytes)
    dashed = [shape for shape in drawn_shapes(svg.decode("utf-8")) if shape.dashed]
    assert len(dashed) == 1
    assert dashed[0].corners == 4
    assert dashed[0].fill == STAGE_FILL


def test_graph_of_takes_its_ink_from_its_caller(tmp_path: Path) -> None:
    hydrated = of_a_separate_graph()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    block = hydrated.blocks["model"]
    (folder / "data.json").write_text(
        json.dumps({"brand": typeset_data(hydrated, LETTERHEAD)["brand"]}), encoding="utf-8"
    )
    (folder / "block.json").write_text(json.dumps(block.model_dump(mode="json")), encoding="utf-8")
    (folder / "graph.typ").write_text(
        GRAPH_DOCUMENT.replace("#call", "#graph-of(data, block)"), encoding="utf-8"
    )
    with pytest.raises(typst.TypstError):
        typst.Compiler(str(folder / "graph.typ"), **bound(folder, hydrated)).compile(format="svg")


EDITORIAL_GRAPH = """#import "look.typ": model
#set page(width: WIDTHpt, height: 500pt, margin: 0pt)
#set text(font: "Lato", size: 10.5pt, hyphenate: false)
#set par(spacing: 0pt)
#let data = json("report.json")
#let held = data.report.blocks.model
#show regex(".+"): it => context {
  let pos = here().position()
  let baseline = pos.y + measure(it).height
  metadata((
    value: it.text, size: text.size.pt(), x: pos.x.pt(), width: measure(it).width.pt(),
    top: (baseline - measure(text(top-edge: "bounds", it)).height).pt(),
    bottom: (baseline + measure(text(top-edge: "baseline", bottom-edge: "bounds", it)).height).pt(),
  ))
  it
}
#model(data, held, held.layout.ROOM, UNITpt)
#context {
  let origin = query(metadata).find(it => "graph_part" in it.value)
  metadata(origin.location().position().y.pt())
}
"""


def editorial_box_sizes(
    folder: Path, graph: StageGraph, room: str, width: float, unit: float
) -> tuple[float, float]:
    """The common sizes of the labels and figures, checked against the bounds of every box."""
    report = in_look(graph_report(graph), "editorial")
    typeset_folder(report, LETTERHEAD, {}, folder)
    source = EDITORIAL_GRAPH.replace("WIDTH", str(width)).replace("UNIT", str(unit))
    (folder / "report.typ").write_text(source.replace("ROOM", room), encoding="utf-8")
    marks = queried(folder, report, "metadata", "value")
    origin = marks.pop()
    layout = stage_layout(graph)
    drawing = layout.roomy if room == "roomy" else layout.close
    assert drawing is not None
    labels = set()
    figures = set()
    for stage in drawing.stages:
        if stage.band:
            continue
        start = marks.index({"graph_stage": stage.key, "graph_part": "lines"}) + 1
        lines = marks[start : start + len(stage.lines)]
        assert [line["value"] for line in lines] == stage.lines
        at = marks.index({"graph_stage": stage.key, "graph_part": "figure"})
        figure = marks[at + 1]
        assert figure["value"] == next(
            node.printed for node in graph.nodes if node.key == stage.key
        )
        bottom = origin + stage.y * unit
        for line in [*lines, figure]:
            assert stage.x * width < line["x"]
            assert line["x"] + line["width"] < (stage.x + stage.width) * width
            assert bottom < line["top"], (stage.key, line)
            bottom = line["bottom"]
        assert bottom < origin + (stage.y + stage.height) * unit
        labels.update(line["size"] for line in lines)
        figures.add(figure["size"])
    assert len(labels) == len(figures) == 1, (labels, figures)
    return labels.pop(), figures.pop()


@pytest.mark.parametrize("room", ["roomy", "close"])
def test_editorial_fits_six_columns_at_one_pair_of_sizes(tmp_path: Path, room: str) -> None:
    keys = chained("s", 6)
    names = {
        keys[0]: "WWWWWWWi WWWWWWWl XXXXXXXXXXX",
        keys[1]: "1234567890123 Recycling",
        keys[2]: "Processing",
    }
    printed = {keys[0]: "1234567890", keys[1]: "-12345.6789"}
    graph = a_graph(keys, chain_arrows(keys), keys[-1], names, printed)
    assert label_lines("WWWWWWWi", LABEL_ROOM[-1], 8.5) == ["WWWWWWWi"]
    assert label_lines("WWWWWWWi", LABEL_ROOM[-1], 8.6) is None
    layout = stage_layout(graph)
    assert layout.roomy is not None and len(layout.roomy.stages[0].lines) == 3
    label, figure = editorial_box_sizes(tmp_path, graph, room, DRAWING_WIDTH, 1.0)
    assert 8.8 <= label < 8.9
    assert 11.5 <= figure < 11.6


def test_editorial_leaves_room_below_descenders_in_a_close_row(tmp_path: Path) -> None:
    keys = chained("s", 6)
    graph = a_graph(keys, chain_arrows(keys), keys[-1], {keys[2]: "Processing Recycling"})
    label, figure = editorial_box_sizes(tmp_path, graph, "close", DRAWING_WIDTH, 1.0)
    assert 8.5 <= label <= 10
    assert 10.5 <= figure <= 14


@pytest.mark.parametrize(("room", "unit"), [("roomy", 1.14), ("close", 1.175)])
def test_editorial_keeps_copper_at_full_graph_sizes(tmp_path: Path, room: str, unit: float) -> None:
    graph = graph_of_result(copper(), copper_split(), 1.0, "es")
    assert graph is not None
    labels = {
        "electricity": "Suministro eléctrico",
        "water": "Suministro de agua",
        "mine": "Extracción minera",
        "concentration": "Concentración",
        "transport": "Transporte de concentrado",
        "smelting": "Fundición",
        "refining": "Electrorrefinación",
    }
    nodes = [node.model_copy(update={"label": labels[node.key]}) for node in graph.nodes]
    graph = graph.model_copy(update={"nodes": nodes})
    width = 210 / 25.4 * 72 - 70
    assert editorial_box_sizes(tmp_path, graph, room, width, unit) == (10, 14)


def of_a_listed_graph() -> HydratedReport:
    """A chain of twenty-one stages, which the core answers as the list."""
    keys = chained("s", 21)
    graph = a_graph(keys, chain_arrows(keys), keys[-1])
    assert stage_layout(graph).form == "listed"
    return graph_report(graph, "en")


def of_a_table_with_no_total() -> HydratedReport:
    """A bar chart whose table states no total."""
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="both"
    )
    table = contribution_table(block, source("base"), by_process([2.0, 2.0]), GWP, "en").model_copy(
        update={"total": None}
    )
    return hydrated_of(
        group_of([block]), {"parts": table}, [source("base")], {GWP.id: GWP}, language="en"
    )


def test_a_listed_graph_prints_the_listed_figure(tmp_path: Path) -> None:
    report = of_a_listed_graph()
    held = report.blocks["model"]
    assert held.form == "graph" and held.graph is not None
    node = held.graph.nodes[0].model_copy(update={"printed": "1", "listed": "1 kg"})
    graph = held.graph.model_copy(update={"nodes": [node, *held.graph.nodes[1:]]})
    held = held.model_copy(update={"graph": graph})
    report = report.model_copy(update={"blocks": {**report.blocks, "model": held}})
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert "1 kg" in figure_text(folder, report)


def test_a_table_with_no_total_prints_no_total_in_its_footnote_or_chart(tmp_path: Path) -> None:
    report = of_a_table_with_no_total()
    held = report.blocks["parts"]
    assert isinstance(held, HydratedTable)
    assert held.total is None
    assert held.drawn and held.drawn[0].form == "bars" and held.drawn[0].total == ""
    item = report.sections[0].items[0]
    assert item.footnote is not None and "Total" not in item.footnote
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert "Total" not in figure_text(folder, report)


@pytest.mark.parametrize("look", held_looks())
def test_each_look_draws_a_model_graph_and_lists_one_that_gives_way(
    tmp_path: Path, look: str
) -> None:
    drawn_report = in_look(of_a_drawn_graph(), look)
    drawn_folder = typeset_folder(drawn_report, LETTERHEAD, {}, tmp_path / "drawn")
    pdf, warnings = typst.compile_with_warnings(
        str(drawn_folder / "report.typ"), **bound(drawn_folder, drawn_report)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert drawn(drawn_folder, drawn_report) == ["graph"]
    held = drawn_report.blocks["model"]
    assert held.form == "graph" and held.graph is not None
    text = figure_text(drawn_folder, drawn_report)
    assert held.counts in text and held.note in text
    for node in held.graph.nodes:
        assert node.label in text
        assert node.printed in text

    listed_report = in_look(of_a_listed_graph(), look)
    listed_folder = typeset_folder(listed_report, LETTERHEAD, {}, tmp_path / "listed")
    pdf, warnings = typst.compile_with_warnings(
        str(listed_folder / "report.typ"), **bound(listed_folder, listed_report)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert drawn(listed_folder, listed_report) == ["graph"]
    listed = listed_report.blocks["model"]
    assert listed.form == "graph" and listed.graph is not None
    listed_text = figure_text(listed_folder, listed_report)
    for word in ("Stage", "Amount [kg]", "Supplies", listed.note):
        assert word in listed_text
    for node in listed.graph.nodes:
        assert node.label in listed_text
    assert listed.supplies[listed.graph.nodes[0].key] in listed_text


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
        typeset_report(recorded(), LETTERHEAD, recorded_images())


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
    folder = typeset_folder(recorded(), LETTERHEAD, recorded_images(), tmp_path / "work")
    assert (folder / "images" / "mark.png").read_bytes() == png()
    assert typeset.compile_folder(folder, look / "fonts").startswith(b"%PDF-")


@pytest.mark.parametrize("built", list(BUILT))
def test_each_block_is_drawn_as_its_item_says(tmp_path: Path, built: str) -> None:
    hydrated = BUILT[built]()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    assert drawn(folder, hydrated) == DRAWN[built]


def test_a_source_table_typesets_as_one_table_with_its_lead(tmp_path: Path) -> None:
    shared = uuid.uuid5(uuid.NAMESPACE_DNS, "shared")
    system = "Cátodo de cobre — Chile"
    sources = [
        source(
            alias,
            label=label,
            product_system_id=shared,
            name=system,
            unit="kilogram",
            metadata={"long_note": "x" * 41},
        )
        for alias, label in (("a", "Caso base"), ("b", "PPA solar 60%"))
    ]
    block = SourceTableBlock(id="sources")
    hydrated = hydrated_of(
        group_of([block]),
        {block.id: source_table(block, sources, "en")},
        sources,
        {GWP.id: GWP},
    )
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    assert drawn(folder, hydrated) == ["table"]
    html = document_text(folder, hydrated)
    assert "The 2 sources read " in html
    assert system in html
    assert "1 kilogram" in html
    assert sources[0].content_hash in html
    assert "All are read and current." in html
    assert "long note" in html and "x" * 41 in html


def test_a_long_table_breaks_across_pages(tmp_path: Path) -> None:
    long_report = a_contribution_of(80)
    short_report = a_contribution_of(3)
    long_folder = typeset_folder(long_report, LETTERHEAD, {}, tmp_path / "long")
    short_folder = typeset_folder(short_report, LETTERHEAD, {}, tmp_path / "short")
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
    folder = typeset_folder(hydrated, LETTERHEAD, recorded_images(), tmp_path / "work")
    assert covering(folder, hydrated) == [
        "Cliente de prueba",
        "Carlos Gaete-Morales",
        "3",
        "Diciembre 2026",
    ]
    assert "text(" not in " ".join(covering(folder, hydrated))


@pytest.mark.parametrize("look", ["plain", "technical", "declaration"])
def test_a_report_that_does_not_pass_opens_with_the_box_listing_what_is_missing(
    tmp_path: Path, look: str
) -> None:
    hydrated = in_look(of_an_unavailable_study(), look)
    assert hydrated.check.passed is False
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    [box] = queried(folder, hydrated, "<ecosemantic-draft>", "body")
    assert texts_of(box)[0] == "Draft · incomplete"
    [section] = hydrated.sections
    [item] = section.items
    assert (
        f"{section.number} {section.title} — {item.caption}: {GAP_LINES['outside_the_engine']}"
        in " ".join(texts_of(box))
    )


def test_a_report_whose_gate_alone_fails_is_headed_a_check_fails(tmp_path: Path) -> None:
    hydrated = of_a_failing_gate()
    assert hydrated.check.passed is False and hydrated.check.incomplete == []
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    [box] = queried(folder, hydrated, "<ecosemantic-draft>", "body")
    assert texts_of(box)[0] == "Draft · a check fails"
    assert "1 Findings — Compliance: a check this report runs fails" in " ".join(texts_of(box))
    unnamed = of_a_failing_gate(title="")
    held = typeset_folder(unnamed, LETTERHEAD, {}, tmp_path / "unnamed")
    [by_id] = queried(held, unnamed, "<ecosemantic-draft>", "body")
    assert "1 Findings — checks: a check this report runs fails" in " ".join(texts_of(by_id))


def test_every_page_of_a_draft_carries_the_mark(tmp_path: Path) -> None:
    hydrated = a_long_draft()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pages = pages_of(folder, hydrated)
    assert pages > 1
    assert len(queried(folder, hydrated, "<ecosemantic-draft-mark>")) == pages


def test_a_report_that_passes_or_holds_no_group_carries_no_draft(tmp_path: Path) -> None:
    passing = recorded()
    empty = hydrated_of([], {}, [source("base")], {GWP.id: GWP})
    assert passing.check.passed is True and empty.check.passed is True
    for name, hydrated, images in (
        ("passing", passing, recorded_images()),
        ("empty", empty, {}),
    ):
        folder = typeset_folder(hydrated, LETTERHEAD, images, tmp_path / name)
        assert queried(folder, hydrated, "<ecosemantic-draft>") == []
        assert queried(folder, hydrated, "<ecosemantic-draft-mark>") == []
    draft = of_an_unavailable_study()
    draft_folder = typeset_folder(draft, LETTERHEAD, {}, tmp_path / "draft")
    assert len(queried(draft_folder, draft, "<ecosemantic-draft>")) == 1
    assert len(queried(draft_folder, draft, "<ecosemantic-draft-mark>")) == pages_of(
        draft_folder, draft
    )


DRAFT_SIX = (
    "Alpha first line",
    "Bravo second line",
    "Charlie " + "filler " * 40 + "tail",
    "Delta fourth line",
    "Echo fifth line",
    "Foxtrot sixth line",
)


@pytest.mark.parametrize("look", held_looks())
def test_each_look_sets_a_draft_notice_s_lines_apart_and_its_broken_line_together(
    tmp_path: Path, look: str
) -> None:
    report = in_look(with_draft(with_cover(of_an_unavailable_study()), DRAFT_SIX), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    left, _top, right, _bottom = PAGE_MARGINS[look]
    box = max(
        (
            shape
            for shape in report_svg_shapes(folder, report)[1]
            if abs(shape.left - left) <= 0.5 and abs(shape.right - (A4_WIDTH - right)) <= 0.5
        ),
        key=lambda shape: shape.bottom - shape.top,
    )
    marks = placed_words(folder, report)
    page_one = [mark for mark in marks if mark["page"] == 1]
    heading = next(mark for mark in page_one if mark["word"] == "incomplete")
    alpha = next(mark for mark in page_one if mark["word"] == "Alpha")
    bravo = next(mark for mark in page_one if mark["word"] == "Bravo")
    entry_gap = bravo["y"] - alpha["y"]
    assert entry_gap >= 1.4 * BODY_SIZES[look]
    assert alpha["y"] - heading["y"] == pytest.approx(entry_gap, abs=0.05)
    broken = [mark for mark in page_one if mark["word"] in ("Charlie", "filler", "tail")]
    baselines = sorted({mark["y"] for mark in broken})
    assert len(baselines) > 1
    leading_gap = baselines[1] - baselines[0]
    assert leading_gap < entry_gap
    assert entry_gap - leading_gap == pytest.approx(0.2 * BODY_SIZES[look], abs=0.05)
    foxtrot = next(mark for mark in page_one if mark["word"] == "Foxtrot")
    assert box.bottom - foxtrot["y"] == pytest.approx(6.0, abs=0.05)
    notice_words = set(" ".join(DRAFT_SIX).split()) | {"Draft", "incomplete"}
    notice = [mark for mark in page_one if mark["word"] in notice_words]
    assert {mark["word"] for mark in notice} == notice_words
    for index, first in enumerate(notice):
        for second in notice[index + 1 :]:
            overlap_x = min(first["x"] + first["width"], second["x"] + second["width"]) - max(
                first["x"], second["x"]
            )
            overlap_y = min(first["y"], second["y"]) - max(
                first["y"] - first["height"], second["y"] - second["height"]
            )
            assert overlap_x <= 0.05 or overlap_y <= 0.05, (look, first, second)


DRAFT_THIRTY_FOUR = tuple(f"Notice line {index} carries its word" for index in range(1, 35))


def test_a_draft_notice_s_entries_keep_their_spacing_under_block_spacing(tmp_path: Path) -> None:
    report = in_look(with_draft(with_cover(of_an_unavailable_study()), DRAFT_SIX), "plain")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    (folder / "report.typ").write_text(
        '#import "draw.typ": *\n'
        '#set page(paper: "a4")\n'
        '#set text(font: "Lato", size: 10pt)\n'
        '#let data = json("report.json")\n'
        "#[\n"
        "  #set block(spacing: 30pt)\n"
        "  #draft-box(data)\n"
        "]\n"
        "#[\n"
        "  #set block(spacing: 0pt)\n"
        "  #draft-box(data)\n"
        "]\n",
        encoding="utf-8",
    )
    marks = placed_words(folder, report)
    alphas = sorted((mark for mark in marks if mark["word"] == "Alpha"), key=lambda m: m["y"])
    bravos = sorted((mark for mark in marks if mark["word"] == "Bravo"), key=lambda m: m["y"])
    assert len(alphas) == len(bravos) == 2
    gaps = [bravo["y"] - alpha["y"] for alpha, bravo in zip(alphas, bravos, strict=True)]
    assert gaps[0] == pytest.approx(gaps[1], abs=0.05)


@pytest.mark.parametrize("look", held_looks())
def test_a_draft_of_thirty_four_entries_keeps_every_word_of_page_one_whole(
    tmp_path: Path, look: str
) -> None:
    report = in_look(with_draft(with_cover(recorded()), DRAFT_THIRTY_FOUR), look)
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    marks = [mark for mark in placed_words(folder, report, "[0-9A-Za-z]+") if mark["page"] == 1]
    assert marks
    for mark in marks:
        assert mark["x"] >= -0.05, (look, mark)
        assert mark["x"] + mark["width"] <= A4_WIDTH + 0.05, (look, mark)
        assert mark["y"] - mark["height"] >= -0.05, (look, mark)
        assert mark["y"] <= A4_HEIGHT + 0.05, (look, mark)
    for index, first in enumerate(marks):
        for second in marks[index + 1 :]:
            overlap_x = min(first["x"] + first["width"], second["x"] + second["width"]) - max(
                first["x"], second["x"]
            )
            overlap_y = min(first["y"], second["y"]) - max(
                first["y"] - first["height"], second["y"] - second["height"]
            )
            assert overlap_x <= 0.05 or overlap_y <= 0.05, (look, first, second)


@pytest.mark.parametrize("look", held_looks())
def test_a_report_that_passes_draws_no_draft_notice_in_each_look(tmp_path: Path, look: str) -> None:
    report = in_look(recorded(), look)
    assert report.draft is None
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    assert queried(folder, report, "<ecosemantic-draft>") == []


def test_the_pdf_draws_the_gap_and_none_of_the_engine_s_lines(tmp_path: Path) -> None:
    hydrated = of_two_gaps()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    assert drawn(folder, hydrated) == ["gap", "prose"]
    text = document_text(folder, hydrated)
    assert REASON not in text
    assert OPEN_POINT not in text
    assert GAP_LINES["outside_the_engine"] in text
    assert GAP_LINES["figure_missing"] in text


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("look", held_looks())
def test_the_pdf_of_a_prompt_prints_the_reader_line_twice_and_never_the_prompt(
    tmp_path: Path, look: str, language: Language
) -> None:
    hydrated = in_look(of_a_prompt(language), look)
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / f"{look}-{language}")
    text = document_text(folder, hydrated)
    line = (
        "This text is not written yet." if language == "en" else "Este texto aún no está escrito."
    )
    assert text.count(line) == 2
    assert "Write the findings about the mix." not in text


def test_a_partial_block_draws_its_table_and_its_gap_under_it(tmp_path: Path) -> None:
    hydrated = of_a_partial_table()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    assert drawn(folder, hydrated) == ["table"]
    text = document_text(folder, hydrated)
    assert "<td>b</td>" in text
    gap = text.index(GAP_LINES["source_unread"], text.index("<td>b</td>"))
    assert gap < text.index("Total 4.00 kg CO2-Eq")


def test_a_monte_carlo_chart_heads_its_numbers_states_its_unit_and_keeps_its_draws(
    tmp_path: Path,
) -> None:
    run = run_of([category(GWP, 4.2)], [GWP])
    assert run.result is not None
    [held] = run.result.categories
    summary = held.summary.model_copy(update={"n": 31415})
    changed = run.model_copy(
        update={
            "result": run.result.model_copy(
                update={"categories": [held.model_copy(update={"summary": summary})]}
            )
        }
    )
    block = SensitivityBlock(id="spread", alias="base", mode="monte_carlo", run_id=changed.id)
    table = sensitivity_table(block, source("base"), changed, "en")
    hydrated = hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    chart = hydrated.blocks["spread"].drawn[0]
    texts = cell_texts(folder, hydrated, "spread", "interval-heads(block.drawn.at(0))")
    for index in range(len(chart.rows)):
        texts += cell_texts(
            folder,
            hydrated,
            "spread",
            f"interval-figures(block.drawn.at(0).rows.at({index}))",
        )
    for held_text in (
        "median",
        "2.5th percentile",
        "97.5th percentile",
        "kg CO2-Eq",
        "draws",
        "31415",
    ):
        assert held_text in texts
    for row in chart.rows:
        for printed in row.printed:
            assert printed in texts


CHART_DOCUMENT = """#set page(width: {width}pt, margin: 0pt)
#import "draw.typ": *
{style_import}
#let data = json("data.json")
#let block = json("block.json")
#call
#context [
  #metadata((
    marks: query(metadata)
      .filter(item => type(item.value) == dictionary and "chart_part" in item.value)
      .map(item => (
        value: item.value,
        x: item.location().position().x.pt(),
        y: item.location().position().y.pt(),
      )),
  )) <positions>
]
"""


def write_chart(
    folder: Path, hydrated: HydratedReport, block_id: str, call: str, width: float = 511
) -> Path:
    """Write a document drawing one chart over the working folder's data."""
    block = hydrated.blocks[block_id]
    (folder / "data.json").write_text(
        json.dumps(typeset_data(hydrated, LETTERHEAD)), encoding="utf-8"
    )
    (folder / "block.json").write_text(json.dumps(block.model_dump(mode="json")), encoding="utf-8")
    style_import = '#import "look.typ": chart-style' if hydrated.look.name == "editorial" else ""
    document = (
        CHART_DOCUMENT.replace("{width}", str(width))
        .replace("{style_import}", style_import)
        .replace("#call", f"#{call}")
    )
    path = folder / "chart.typ"
    path.write_text(document, encoding="utf-8")
    return path


def chart_marks(
    folder: Path, hydrated: HydratedReport, block_id: str, call: str, width: float = 511
) -> list[dict]:
    """What each mark of a chart is, with the page position it is drawn at."""
    path = write_chart(folder, hydrated, block_id, call, width)
    answer = typst.query(
        str(path),
        "<positions>",
        field="value",
        format="json",
        **bound(folder, hydrated),
    )
    assert isinstance(answer, str)
    [held] = json.loads(answer)
    return held["marks"]


def chart_svg(
    folder: Path, hydrated: HydratedReport, block_id: str, call: str, width: float = 511
) -> str:
    """The chart drawn as SVG, in the working folder."""
    path = write_chart(folder, hydrated, block_id, call, width)
    svg = typst.Compiler(str(path), **bound(folder, hydrated)).compile(format="svg")
    assert isinstance(svg, bytes)
    return svg.decode("utf-8")


def chart_svg_and_words(
    folder: Path, hydrated: HydratedReport, block_id: str, call: str, width: float = 511
) -> tuple[str, list[dict]]:
    """The chart drawn as SVG and every word's box on its page."""
    path = write_chart(folder, hydrated, block_id, call, width)
    rule = (
        '#show regex("[^ ]+"): it => box({\n'
        "  it\n"
        "  context {\n"
        "    let pos = here().position()\n"
        "    metadata((word: it.text, x: pos.x.pt(), width: measure(it).width.pt(), "
        "      top: (pos.y - measure(it).height).pt(), bottom: pos.y.pt()))\n"
        "  }\n"
        "})\n"
    )
    path.write_text(rule + path.read_text(encoding="utf-8"), encoding="utf-8")
    answer = typst.query(
        str(path), "metadata", field="value", format="json", **bound(folder, hydrated)
    )
    assert isinstance(answer, str)
    words = [entry for entry in json.loads(answer) if isinstance(entry, dict) and "word" in entry]
    svg = typst.Compiler(str(path), **bound(folder, hydrated)).compile(format="svg")
    assert isinstance(svg, bytes)
    return svg.decode("utf-8"), words


CELL_DOCUMENT = """#set page(width: {width}pt, margin: 0pt)
#import "draw.typ": *
#let data = json("data.json")
#let block = json("block.json")
#context [#metadata({call}) <cells>]
"""


def cell_texts(
    folder: Path, hydrated: HydratedReport, block_id: str, call: str, width: float = 511
) -> list[str]:
    """Every text in the cells a cells-building expression returns."""
    block = hydrated.blocks[block_id]
    (folder / "data.json").write_text(
        json.dumps(typeset_data(hydrated, LETTERHEAD)), encoding="utf-8"
    )
    (folder / "block.json").write_text(json.dumps(block.model_dump(mode="json")), encoding="utf-8")
    path = folder / "cells.typ"
    path.write_text(
        CELL_DOCUMENT.replace("{width}", str(width)).replace("{call}", call), encoding="utf-8"
    )
    answer = typst.query(
        str(path), "<cells>", field="value", format="json", **bound(folder, hydrated)
    )
    assert isinstance(answer, str)
    return texts_of(json.loads(answer))


def of_a_credit_chart() -> HydratedReport:
    """One contribution whose stages of 3, 1 and -2 hold a credit."""
    sources = [source("mix")]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    table = contribution_table(
        block,
        sources[0],
        staged(
            2.0,
            [
                stage_part("mining", 3.0, 2.0),
                stage_part("use", 1.0, 2.0),
                stage_part("end", -2.0, 2.0),
            ],
        ),
        GWP,
        "en",
    )
    return hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})


def of_a_separate_chart() -> HydratedReport:
    """One contribution whose stages of 3 and 1 count two stages reported separately, one a
    credit."""
    sources = [source("mix", apart=["D", "E"])]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    total = 4.0
    table = contribution_table(
        block,
        sources[0],
        staged(
            total,
            [
                stage_part("mining", 3.0, total),
                stage_part("use", 1.0, total),
                stage_part("D", -2.0, total),
                stage_part("E", 0.5, total),
            ],
        ),
        GWP,
        "en",
    )
    return hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})


def of_a_narrow_separate_chart() -> HydratedReport:
    """A half-width contribution with zero near the left edge and two stages reported separately."""
    sources = [source("mix", apart=["D", "E"])]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage", width="half")
    total = 6.0
    table = contribution_table(
        block,
        sources[0],
        staged(
            total,
            [
                stage_part("A", 5.0, total),
                stage_part("B", 1.0, total),
                stage_part("D", -0.05, total),
                stage_part("E", 0.5, total),
            ],
        ),
        GWP,
        "en",
    )
    return hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})


def of_a_long_separate_figure() -> HydratedReport:
    """A contribution whose separate stage prints a figure longer than every counted one."""
    sources = [source("mix", apart=["D"])]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage", digits=3)
    total = 4.0
    table = contribution_table(
        block,
        sources[0],
        staged(
            total,
            [
                stage_part("A", 3.0, total),
                stage_part("B", 1.0, total),
                stage_part("D", -0.000123, total),
            ],
        ),
        GWP,
        "es",
    )
    return hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})


@pytest.mark.parametrize("width", [511.0, 247.0])
def test_the_figures_column_fits_the_longest_counted_and_separate_figure(
    tmp_path: Path, width: float
) -> None:
    report = of_a_long_separate_figure()
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    apart = panel.separate[0]
    assert apart.printed == "\u22121,23\u202f×\u202f10\u207b\u2074"
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)", width)
    _, words = chart_svg_and_words(folder, report, "parts", "bars-of(data, block, false)", width)
    word = next(word for word in words if word["word"] == apart.printed)
    figure_start = next(
        mark["x"]
        for mark in marks
        if mark["value"].get("chart_key") == apart.key
        and mark["value"].get("chart_part") == "figure_start"
    )
    figure_end = next(
        mark["x"]
        for mark in marks
        if mark["value"].get("chart_key") == apart.key
        and mark["value"].get("chart_part") == "figure_end"
    )
    assert word["x"] >= figure_start
    assert word["x"] + word["width"] <= figure_end
    assert word["x"] >= 0
    assert word["x"] + word["width"] <= width
    if width == 511.0:
        plot_right = max(
            mark["x"] for mark in marks if mark["value"].get("chart_part") == "plot_right"
        )
        assert word["x"] >= plot_right


def separate_breaking_report(width: str) -> HydratedReport:
    """A contribution of eighty counted stages and two separate, breaking across pages."""
    counted = {f"Stage {index:02d}": 1.0 + index * 0.1 for index in range(80)}
    total = sum(counted.values())
    held = source("mix", apart=["D", "E"])
    block = ContributionBlock(
        id="parts",
        title="Stages",
        alias="mix",
        method_id=GWP.id,
        by="stage",
        width=width,
    )
    table = contribution_table(
        block,
        held,
        staged(
            total,
            [
                *(stage_part(name, value, total) for name, value in counted.items()),
                stage_part("D", -5.0, total),
                stage_part("E", 2.0, total),
            ],
        ),
        GWP,
        "en",
    )
    return hydrated_of(group_of([block]), {block.id: table}, [held], {GWP.id: GWP})


@pytest.mark.parametrize("look", held_looks())
def test_a_credit_bar_lies_left_of_zero_and_is_hatched_in_each_look(
    tmp_path: Path, look: str
) -> None:
    report = in_look(of_a_credit_chart(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)")
    lefts = {round(mark["x"], 3) for mark in marks if mark["value"]["chart_part"] == "plot_left"}
    rights = {round(mark["x"], 3) for mark in marks if mark["value"]["chart_part"] == "plot_right"}
    assert len(lefts) == len(rights) == 1
    left, right = next(iter(lefts)), next(iter(rights))
    zeros = [mark for mark in marks if mark["value"]["chart_part"] == "zero"]
    assert len(zeros) == len(panel.bars)
    for zero in zeros:
        assert zero["x"] == pytest.approx(left + panel.scale.zero * (right - left), abs=0.05)
    [credit_bar] = [
        mark
        for mark in marks
        if mark["value"]["chart_part"] == "bar" and mark["value"]["chart_credit"]
    ]
    credit = next(bar for bar in panel.bars if bar.credit)
    assert credit_bar["x"] == pytest.approx(
        left + min(credit.start, credit.end) * (right - left), abs=0.05
    )
    assert credit_bar["x"] < zeros[0]["x"]
    source = (folder / "draw.typ").read_text(encoding="utf-8")
    assert "#let size-of" not in source
    texts: list[str] = []
    for index in range(len(panel.bars)):
        texts += cell_texts(
            folder,
            report,
            "parts",
            "bar-row-cells(data, block.drawn.at(0).panels.at(0), 0, "
            f"block.drawn.at(0).panels.at(0).bars.at({index}), "
            "chart-style(data), 10pt, false, 120pt, 2pt)",
        )
    texts += cell_texts(
        folder,
        report,
        "parts",
        "bar-total-cells(data, block.drawn.at(0).total, false, chart-style(data), false)",
    )
    for bar in panel.bars:
        assert bar.label in texts and bar.printed in texts
    assert report.words.total in texts and chart.total in texts
    assert not any("%" in one for one in texts)


def of_a_positive_chart() -> HydratedReport:
    """One contribution whose stages are all positive."""
    sources = [source("mix")]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage")
    table = contribution_table(
        block,
        sources[0],
        staged(4.0, [stage_part("mining", 3.0, 4.0), stage_part("use", 1.0, 4.0)]),
        GWP,
        "en",
    )
    return hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})


LONG_SUPPLIER = "Steel low-alloy from electric arc furnace in Northern Europe, grade S3"


def of_a_stage_inputs_chart() -> HydratedReport:
    """One stage's suppliers and direct emissions, a supplier named seventy characters long."""
    sources = [source("mix")]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process", stage="use")
    result = staged(
        5.0,
        [
            stage_part(
                "use",
                5.0,
                5.0,
                direct=1.0,
                inputs=(stage_input(LONG_SUPPLIER, 4.0, 5.0),),
            )
        ],
    )
    table = stage_inputs_table(block, sources[0], result, GWP, "en")
    return hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})


def test_a_stage_inputs_chart_draws_its_bars_total_and_caption_in_one_look(
    tmp_path: Path,
) -> None:
    assert len(LONG_SUPPLIER) == 70
    report = in_look(of_a_stage_inputs_chart(), "plain")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)")
    bars = [mark for mark in marks if mark["value"]["chart_part"] == "bar"]
    assert len(bars) == len(panel.bars) == 2
    assert any(LONG_SUPPLIER in bar.label for bar in panel.bars)
    texts: list[str] = []
    for index in range(len(panel.bars)):
        texts += cell_texts(
            folder,
            report,
            "parts",
            "bar-row-cells(data, block.drawn.at(0).panels.at(0), 0, "
            f"block.drawn.at(0).panels.at(0).bars.at({index}), "
            "chart-style(data), 10pt, false, 120pt, 2pt)",
        )
    texts += cell_texts(
        folder,
        report,
        "parts",
        "bar-total-cells(data, block.drawn.at(0).total, false, chart-style(data), false)",
    )
    assert any(LONG_SUPPLIER in text for text in texts)
    for bar in panel.bars:
        assert bar.printed in texts
    assert report.words.total in texts and chart.total in texts
    [item] = report.sections[0].items
    assert captions(folder, report) == [f"Figure {item.number} {item.caption}"]
    assert item.caption == "Climate change: fossil, GWP100 of mix, what use takes in"


def test_a_credit_bar_is_drawn_hatched_and_a_plain_bar_is_not(tmp_path: Path) -> None:
    credit = in_look(of_a_credit_chart(), "plain")
    credit_folder = typeset_folder(credit, LETTERHEAD, {}, tmp_path / "credit")
    assert "<pattern" in chart_svg(credit_folder, credit, "parts", "bars-of(data, block, false)")
    plain = in_look(of_a_positive_chart(), "plain")
    plain_folder = typeset_folder(plain, LETTERHEAD, {}, tmp_path / "plain")
    assert "<pattern" not in chart_svg(plain_folder, plain, "parts", "bars-of(data, block, false)")


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_each_look_draws_stages_reported_separately_below_the_total_dashed_and_hatched(
    tmp_path: Path, look: str, width: float
) -> None:
    report = in_look(of_a_separate_chart(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    svg = chart_svg(folder, report, "parts", "bars-of(data, block, false)", width)
    shapes = drawn_shapes(svg)
    dashed = [shape for shape in shapes if shape.dashed]
    assert len(panel.separate) == 2
    assert len(dashed) == len(panel.separate)
    assert all(shape.corners >= 4 for shape in dashed)
    assert "<pattern" in svg
    [rule] = [
        shape
        for shape in shapes
        if shape.bottom - shape.top < 0.1
        and shape.right - shape.left == pytest.approx(width, abs=1)
    ]
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)", width)
    apart_keys = {bar.key for bar in panel.separate}
    apart_bars = [
        mark
        for mark in marks
        if mark["value"].get("chart_key") in apart_keys and mark["value"].get("chart_part") == "bar"
    ]
    assert len(apart_bars) == len(panel.separate)
    assert all(mark["y"] > rule.bottom for mark in apart_bars)
    bar_centres = {
        mark["value"]["chart_key"]: mark["y"]
        for mark in marks
        if mark["value"].get("chart_part") == "bar"
    }
    assert set(bar_centres) == {bar.key for bar in [*panel.bars, *panel.separate]}
    pieces = sorted(
        (
            shape
            for shape in shapes
            if shape.fill == "none"
            and abs(shape.right - shape.left) < 0.1
            and shape.bottom - shape.top > 1
        ),
        key=lambda shape: shape.top,
    )
    assert pieces
    bars = [
        shape
        for shape in shapes
        if 4 < shape.bottom - shape.top < 6 and shape.fill not in ("none", "#ffffff")
    ]
    assert bars
    assert pieces[0].top <= min(shape.top for shape in bars) + 0.5
    assert max(piece.bottom for piece in pieces) >= max(shape.bottom for shape in bars) - 0.5
    for centre in bar_centres.values():
        assert any(piece.top <= centre <= piece.bottom for piece in pieces)
    if width == 511.0:
        assert any(
            piece.top <= rule.top + 0.1
            and piece.bottom >= max(bar_centres[key] for key in apart_keys) - 0.1
            for piece in pieces
        )
        lowest = pieces[0].bottom
        for piece in pieces[1:]:
            assert piece.top <= lowest + 0.1
            lowest = max(lowest, piece.bottom)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_each_look_draws_a_positive_separate_stage_pale_and_dashed_in_bar_colour(
    tmp_path: Path, look: str, width: float
) -> None:
    report = in_look(of_a_separate_chart(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    svg = chart_svg(folder, report, "parts", "bars-of(data, block, false)", width)
    shapes = drawn_shapes(svg)
    dashed = sorted((shape for shape in shapes if shape.dashed), key=lambda shape: shape.left)
    assert len(dashed) == len(panel.separate) == 2
    bar_heights = [
        shape for shape in shapes if 4 < shape.bottom - shape.top < 6 and shape.fill != "none"
    ]
    widest = max(shape.right - shape.left for shape in bar_heights)

    def fill_of(outline: Shape) -> Shape:
        held = [
            shape
            for shape in bar_heights
            if abs(shape.left - outline.left) < 0.1
            and abs(shape.right - outline.right) < 0.1
            and abs(shape.top - outline.top) < 0.1
            and abs(shape.bottom - outline.bottom) < 0.1
        ]
        assert len(held) == 1
        return held[0]

    negative, positive = dashed
    negative_fill = fill_of(negative)
    positive_fill = fill_of(positive)
    assert negative_fill.fill.startswith("url(")
    assert "<pattern" in svg
    assert positive_fill.fill == STAGE_FILL
    assert positive_fill.fill != negative.stroke
    assert negative.stroke == positive.stroke
    counted = [
        shape
        for shape in bar_heights
        if shape is not negative_fill
        and shape is not positive_fill
        and shape.right - shape.left < widest - 1
    ]
    assert len(counted) == len(panel.bars)
    assert {shape.fill for shape in counted} == {positive.stroke}


@pytest.mark.parametrize("look", held_looks())
def test_the_narrow_pdf_keeps_the_zero_tick_off_text_and_separate_rows_aligned(
    tmp_path: Path, look: str
) -> None:
    report = in_look(of_a_narrow_separate_chart(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    assert panel.scale.zero is not None and panel.scale.zero < 0.02
    svg, words = chart_svg_and_words(folder, report, "parts", "bars-of(data, block, false)", 247.0)
    lines = [
        shape
        for shape in drawn_shapes(svg)
        if shape.fill == "none"
        and abs(shape.right - shape.left) < 0.1
        and shape.bottom - shape.top > 1
    ]
    assert lines
    for word in words:
        left, top = word["x"], word["top"]
        right, bottom = left + word["width"], word["bottom"]
        for line in lines:
            crosses = (
                line.left < right and line.right > left and line.top < bottom and line.bottom > top
            )
            assert not crosses, (look, word, line)
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)", 247.0)
    by_key: dict[str, dict[str, float]] = {}
    for mark in marks:
        key = mark["value"].get("chart_key")
        part = mark["value"].get("chart_part")
        if key is not None and part in ("row_top", "row_bot", "bar"):
            by_key.setdefault(key, {})[part] = mark["y"]

    def label_to_bar(key: str) -> float:
        return by_key[key]["bar"] - by_key[key]["row_bot"]

    counted_keys = [bar.key for bar in panel.bars]
    apart_keys = [bar.key for bar in panel.separate]
    counted_distance = label_to_bar(counted_keys[0])
    assert all(
        label_to_bar(key) == pytest.approx(counted_distance, abs=0.1) for key in counted_keys
    )
    apart_distance = label_to_bar(apart_keys[0])
    assert apart_distance == pytest.approx(counted_distance, abs=0.1)
    assert by_key[apart_keys[1]]["row_top"] - by_key[apart_keys[0]]["bar"] > apart_distance + 1


@pytest.mark.parametrize("look", held_looks())
def test_each_look_spaces_the_separate_rows_of_a_narrow_chart_like_the_counted_ones(
    tmp_path: Path, look: str
) -> None:
    report = in_look(of_a_narrow_separate_chart(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    _, words = chart_svg_and_words(folder, report, "parts", "bars-of(data, block, false)", 247.0)
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)", 247.0)
    by_key: dict[str, dict[str, float]] = {}
    for mark in marks:
        key = mark["value"].get("chart_key")
        part = mark["value"].get("chart_part")
        if key is not None and part in ("bar", "row_top", "zero_end"):
            by_key.setdefault(key, {})[part] = mark["y"]
    counted = [bar.key for bar in panel.bars]
    apart = [bar.key for bar in panel.separate]
    counted_step = by_key[counted[1]]["bar"] - by_key[counted[0]]["bar"]
    apart_step = by_key[apart[1]]["bar"] - by_key[apart[0]]["bar"]
    assert apart_step == pytest.approx(counted_step, abs=0.5)
    total_bottom = next(word for word in words if word["word"] == "Total")["bottom"]
    first_apart_top = next(
        word for word in words if word["word"] == panel.separate[0].label.split()[0]
    )["top"]
    counted_label_top = next(word for word in words if word["word"] == panel.bars[1].label)["top"]
    counted_space = counted_label_top - by_key[counted[0]]["zero_end"]
    assert first_apart_top - total_bottom >= counted_space - 0.1


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_a_breaking_chart_keeps_the_total_and_the_bars_apart_on_one_page(
    tmp_path: Path, look: str, width: float
) -> None:
    report = in_look(separate_breaking_report("full" if width == 511.0 else "half"), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    if look == "briefing":
        assert chart.ring is not None
        compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
            format="svg"
        )
        pages = compiled if isinstance(compiled, list) else [compiled]
        ring_pages = [
            index
            for index, page in enumerate(pages, start=1)
            if ring_slice_paths(page.decode("utf-8"))
        ]
        assert len(ring_pages) == 1
        styles = text_styles(folder, report)
        apart_pages = {
            int(one["page"])
            for one in styles
            if one["text"] in {bar.label for bar in panel.separate}
        }
        assert len(apart_pages) == 1
        counted_pages = {
            int(one["page"]) for one in styles if one["text"] in {bar.label for bar in panel.bars}
        }
        assert len(counted_pages) > 1
        assert min(counted_pages) == ring_pages[0]
        total_pages = {int(one["page"]) for one in styles if one["text"] == chart.total}
        assert total_pages == apart_pages
        return
    marks = report_chart_marks(folder, report)
    apart_keys = {bar.key for bar in panel.separate}
    apart_pages = {mark["page"] for mark in marks if mark["value"].get("chart_key") in apart_keys}
    assert len(apart_pages) == 1
    counted_pages = {
        mark["page"]
        for mark in marks
        if "chart_key" in mark["value"] and mark["value"]["chart_key"] not in apart_keys
    }
    assert len(counted_pages) > 1
    lines = printed_lines(folder, report)
    total_pages = {page for text, page, _size in lines if text == chart.total}
    assert total_pages == apart_pages


def test_a_bar_a_thousandth_of_the_largest_is_at_least_half_a_point_wide(tmp_path: Path) -> None:
    sources = [source("mix")]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    total = 1001.0
    table = contribution_table(
        block,
        sources[0],
        ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=score(total),
            credit_loops=[],
            processes=[
                hotspot(ForegroundRef(code="large"), 1000.0, 1000.0 / total, name="large"),
                hotspot(ForegroundRef(code="tiny"), 1.0, 1.0 / total, name="tiny"),
            ],
            cut=no_cut(),
        ),
        GWP,
        "en",
    )
    report = hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)")
    start = next(
        mark
        for mark in marks
        if mark["value"]["chart_part"] == "bar" and mark["value"]["chart_key"] == "tiny"
    )
    end = next(
        mark
        for mark in marks
        if mark["value"]["chart_part"] == "bar_end" and mark["value"]["chart_key"] == "tiny"
    )
    assert end["x"] - start["x"] >= 0.45


def test_a_panel_with_a_three_line_label_draws_the_zero_line_on_each_row(
    tmp_path: Path,
) -> None:
    long_label = (
        "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho"
    )
    sources = [source("mix")]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    table = contribution_table(
        block,
        sources[0],
        ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=score(3.0),
            credit_loops=[],
            processes=[
                hotspot(ForegroundRef(code="long"), 3.0, 1.0, name=long_label),
                hotspot(ForegroundRef(code="use"), 1.0, 1.0 / 3.0, name="use"),
                hotspot(ForegroundRef(code="end"), -1.0, -1.0 / 3.0, name="end"),
            ],
            cut=no_cut(),
        ),
        GWP,
        "en",
    )
    long_report = in_look(
        hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP}), "plain"
    )
    long_folder = typeset_folder(long_report, LETTERHEAD, {}, tmp_path / "long")
    long_marks = chart_marks(long_folder, long_report, "parts", "bars-of(data, block, false)")
    [long_panel] = long_report.blocks["parts"].drawn[0].panels
    long_zeros = {
        (mark["value"]["chart_key"], mark["value"]["chart_part"]): mark
        for mark in long_marks
        if mark["value"].get("chart_part") in ("zero", "zero_end")
    }
    assert len(long_zeros) == 2 * len(long_panel.bars)
    for first, second in zip(long_panel.bars, long_panel.bars[1:], strict=False):
        end = long_zeros[(first.key, "zero_end")]
        start = long_zeros[(second.key, "zero")]
        assert end["y"] == pytest.approx(start["y"], abs=0.1)
    long_span = max(
        long_zeros[(bar.key, "zero_end")]["y"] - long_zeros[(bar.key, "zero")]["y"]
        for bar in long_panel.bars
    )
    short_report = in_look(of_a_credit_chart(), "plain")
    short_folder = typeset_folder(short_report, LETTERHEAD, {}, tmp_path / "short")
    short_marks = chart_marks(short_folder, short_report, "parts", "bars-of(data, block, false)")
    [short_panel] = short_report.blocks["parts"].drawn[0].panels
    short_zeros = {
        (mark["value"]["chart_key"], mark["value"]["chart_part"]): mark
        for mark in short_marks
        if mark["value"].get("chart_part") in ("zero", "zero_end")
    }
    short_span = max(
        short_zeros[(bar.key, "zero_end")]["y"] - short_zeros[(bar.key, "zero")]["y"]
        for bar in short_panel.bars
    )
    assert long_span > short_span + 10


def narrow_category() -> MonteCarloCategory:
    return MonteCarloCategory(
        method_id=GWP.id,
        summary=MonteCarloSummary(
            n=6,
            mean=2.5e-8,
            median=2.5e-8,
            median_ci95=(1e-8, 4e-8),
            percentiles=(1e-8, 4e-8),
            rel_se=0.01,
        ),
    )


def test_tick_labels_of_a_narrow_scale_do_not_touch(tmp_path: Path) -> None:
    run = run_of([narrow_category()], [GWP])
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=run.id)
    table = sensitivity_table(block, source("mix"), run, "en")
    report = in_look(
        hydrated_of(group_of([block]), {block.id: table}, [source("mix")], {GWP.id: GWP}),
        "plain",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    width = 160 / 25.4 * 72
    marks = chart_marks(folder, report, "spread", "interval-of(data, block, false)", width)
    ticks = sorted(
        (mark for mark in marks if mark["value"]["chart_part"] == "tick"),
        key=lambda mark: mark["x"],
    )
    assert len(ticks) >= 2
    for left, right in zip(ticks, ticks[1:], strict=False):
        assert left["x"] + left["value"]["chart_width"] < right["x"]


@pytest.mark.parametrize("width", [511.0, 247.0])
def test_bars_print_figures_and_shares_beside_the_plot_and_over_it_at_half_width(
    tmp_path: Path, width: float
) -> None:
    sources = [source("mix")]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="stage", digits=4)
    total = 0.5 + 2.852e-5
    table = contribution_table(
        block,
        sources[0],
        staged(
            total,
            [stage_part("tiny", 2.852e-5, total), stage_part("large", 0.5, total)],
        ),
        GWP,
        "en",
    )
    report = hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)", width)
    chart = report.blocks["parts"].drawn[0]
    assert any(bar.printed == "2.852\u202f×\u202f10⁻⁵" for bar in chart.panels[0].bars)
    texts: list[str] = []
    for index in range(len(chart.panels[0].bars)):
        texts += cell_texts(
            folder,
            report,
            "parts",
            "bar-row-cells(data, block.drawn.at(0).panels.at(0), 0, "
            f"block.drawn.at(0).panels.at(0).bars.at({index}), "
            "chart-style(data), 10pt, true, 120pt, 2pt)",
            width,
        )
    for bar in chart.panels[0].bars:
        assert bar.share in texts
    for bar in chart.panels[0].bars:
        [right] = [
            mark["x"]
            for mark in marks
            if mark["value"]["chart_part"] == "plot_right" and mark["value"]["chart_key"] == bar.key
        ]
        [figure_start] = [
            mark["x"]
            for mark in marks
            if mark["value"]["chart_part"] == "figure_start"
            and mark["value"]["chart_key"] == bar.key
        ]
        [figure_end] = [
            mark["x"]
            for mark in marks
            if mark["value"]["chart_part"] == "figure_end" and mark["value"]["chart_key"] == bar.key
        ]
        [share_start] = [
            mark["x"]
            for mark in marks
            if mark["value"]["chart_part"] == "share_start"
            and mark["value"]["chart_key"] == bar.key
        ]
        assert figure_start > right if width == 511.0 else figure_start < right
        assert share_start > figure_end


def test_an_interval_at_half_width_stacks_the_plot_across_the_block(tmp_path: Path) -> None:
    run = run_of([narrow_category()], [GWP])
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=run.id)
    table = sensitivity_table(block, source("mix"), run, "en")
    report = in_look(
        hydrated_of(group_of([block]), {block.id: table}, [source("mix")], {GWP.id: GWP}),
        "plain",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "spread", "interval-of(data, block, false)", 247)
    [left] = [mark["x"] for mark in marks if mark["value"]["chart_part"] == "interval_plot_left"]
    [right] = [mark["x"] for mark in marks if mark["value"]["chart_part"] == "interval_plot_right"]
    assert right - left == pytest.approx(247.0, abs=0.5)
    ticks = sorted(
        (mark for mark in marks if mark["value"]["chart_part"] == "tick"),
        key=lambda mark: mark["x"],
    )
    assert len(ticks) >= 2
    for first, second in zip(ticks, ticks[1:], strict=False):
        assert first["x"] + first["value"]["chart_width"] < second["x"]


def test_a_one_line_label_is_centered_on_its_bar(tmp_path: Path) -> None:
    report = in_look(of_a_credit_chart(), "plain")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "parts", "bars-of(data, block, false)")
    for bar in report.blocks["parts"].drawn[0].panels[0].bars:
        [top] = [
            mark
            for mark in marks
            if mark["value"]["chart_part"] == "row_top" and mark["value"]["chart_key"] == bar.key
        ]
        [bottom] = [
            mark
            for mark in marks
            if mark["value"]["chart_part"] == "row_bot" and mark["value"]["chart_key"] == bar.key
        ]
        [held] = [
            mark
            for mark in marks
            if mark["value"]["chart_part"] == "bar" and mark["value"]["chart_key"] == bar.key
        ]
        label_middle = (top["y"] + bottom["y"]) / 2
        bar_middle = held["y"]
        assert abs(label_middle - bar_middle) < 1


def three_line_credit_report() -> HydratedReport:
    long_label = (
        "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho"
    )
    sources = [source("mix")]
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    table = contribution_table(
        block,
        sources[0],
        ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=score(3.0),
            credit_loops=[],
            processes=[
                hotspot(ForegroundRef(code="long"), 3.0, 1.0, name=long_label),
                hotspot(ForegroundRef(code="use"), 1.0, 1.0 / 3.0, name="use"),
                hotspot(ForegroundRef(code="end"), -1.0, -1.0 / 3.0, name="end"),
            ],
            cut=no_cut(),
        ),
        GWP,
        "en",
    )
    return in_look(
        hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP}), "plain"
    )


@pytest.mark.parametrize(("width", "breaks"), [(511.0, "false"), (511.0, "true"), (247.0, "false")])
def test_the_total_s_rule_stands_close_under_the_last_bar(
    tmp_path: Path, width: float, breaks: str
) -> None:
    report = in_look(of_a_credit_chart(), "plain")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    call = f"bars-of(data, block, {breaks})"
    shapes = drawn_shapes(chart_svg(folder, report, "parts", call, width))
    [rule] = [
        shape
        for shape in shapes
        if shape.bottom - shape.top < 0.1
        and shape.right - shape.left == pytest.approx(width, abs=1)
    ]
    last = max(
        shape.bottom
        for shape in shapes
        if shape.fill == "none" and shape.right - shape.left < 0.1 and shape.bottom < rule.top
    )
    assert 0 < rule.top - last < 6


def test_credit_chart_zero_line_pieces_meet_as_drawn(tmp_path: Path) -> None:
    report = in_look(of_a_credit_chart(), "plain")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = drawn_shapes(chart_svg(folder, report, "parts", "bars-of(data, block, false)"))
    pieces = sorted(
        (
            shape
            for shape in shapes
            if shape.fill == "none"
            and abs(shape.right - shape.left) < 0.1
            and shape.bottom - shape.top > 1
        ),
        key=lambda shape: shape.top,
    )
    bars = [
        shape
        for shape in shapes
        if shape.fill not in ("none", "#d7d7d7")
        and 4 < shape.bottom - shape.top < 6
        and shape.right - shape.left > 5
    ]
    assert len(pieces) == 3 and bars
    for first, second in zip(pieces, pieces[1:], strict=False):
        assert second.top == pytest.approx(first.bottom, abs=0.1)
    assert pieces[0].top <= min(shape.top for shape in bars)
    assert pieces[-1].bottom >= max(shape.bottom for shape in bars)


def test_a_bar_beside_a_three_line_name_is_drawn_at_its_row_middle(tmp_path: Path) -> None:
    report = three_line_credit_report()
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = drawn_shapes(chart_svg(folder, report, "parts", "bars-of(data, block, false)"))
    pieces = [
        shape
        for shape in shapes
        if shape.fill == "none"
        and abs(shape.right - shape.left) < 0.1
        and shape.bottom - shape.top > 1
    ]
    [tall] = [max(pieces, key=lambda shape: shape.bottom - shape.top)]
    bars = [
        shape
        for shape in shapes
        if shape.fill not in ("none", "#d7d7d7")
        and 4 < shape.bottom - shape.top < 6
        and shape.right - shape.left > 5
        and shape.top >= tall.top
        and shape.bottom <= tall.bottom
    ]
    assert len(bars) == 1
    [bar] = bars
    assert bar.middle[1] == pytest.approx(tall.middle[1], abs=0.5)


@pytest.mark.parametrize("width", [511.0, 247.0])
def test_the_cells_are_the_ones_drawn_at_both_widths(tmp_path: Path, width: float) -> None:
    credit = in_look(of_a_credit_chart(), "plain")
    credit_folder = typeset_folder(credit, LETTERHEAD, {}, tmp_path / "bars")
    credit_marks = chart_marks(credit_folder, credit, "parts", "bars-of(data, block, false)", width)
    bars = credit.blocks["parts"].drawn[0].panels[0].bars
    assert {
        mark["value"]["chart_key"]
        for mark in credit_marks
        if mark["value"]["chart_part"] == "figure_start"
    } == {bar.key for bar in bars}
    run = run_of([narrow_category()], [GWP])
    block = SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=run.id)
    table = sensitivity_table(block, source("mix"), run, "en")
    interval_report = in_look(
        hydrated_of(group_of([block]), {block.id: table}, [source("mix")], {GWP.id: GWP}),
        "plain",
    )
    interval_folder = typeset_folder(interval_report, LETTERHEAD, {}, tmp_path / "interval")
    marks = chart_marks(
        interval_folder, interval_report, "spread", "interval-of(data, block, false)", width
    )
    rows = interval_report.blocks["spread"].drawn[0].rows
    assert {
        mark["value"]["chart_key"]
        for mark in marks
        if mark["value"]["chart_part"] == "figure_start"
    } == {row.key for row in rows}


COPPER_STAGES = {
    "Suministro eléctrico": 1.648,
    "Extracción minera": 1.511,
    "Electrorrefinación": 0.204,
    "Transporte de concentrado": 0.024,
    "Desmantelamiento": 0.01,
    "Fundición": -0.032,
}


def two_half_bars(look: str) -> HydratedReport:
    """Two bar charts of the same stages side by side, one of their stages a credit."""
    blocks = [
        ContributionBlock(
            id=block_id, title="Etapas", alias="mix", method_id=GWP.id, by="stage", width="half"
        )
        for block_id in ("left", "right")
    ]
    total = sum(COPPER_STAGES.values())
    split = staged(total, [stage_part(name, one, total) for name, one in COPPER_STAGES.items()])
    held = source("mix")
    tables = {block.id: contribution_table(block, held, split, GWP, "es") for block in blocks}
    report = hydrated_of(group_of(blocks), tables, [held], {GWP.id: GWP}, language="es")
    return in_look(report, look)


@pytest.mark.parametrize("look", held_looks())
def test_a_stage_s_name_prints_whole_beside_and_over_its_bar(tmp_path: Path, look: str) -> None:
    half = two_half_bars(look)
    lines = [
        text
        for text, _, _ in printed_lines(
            typeset_folder(half, LETTERHEAD, {}, tmp_path / "half"), half
        )
    ]
    assert not any("\u200b" in line for line in lines)
    for name in COPPER_STAGES:
        assert lines.count(name) == 2


@pytest.mark.parametrize("look", held_looks())
def test_half_width_bars_stand_under_their_names_across_the_block(
    tmp_path: Path, look: str
) -> None:
    report = two_half_bars(look)
    marks = report_chart_marks(typeset_folder(report, LETTERHEAD, {}, tmp_path / "work"), report)
    bars = report.blocks["left"].drawn[0].panels[0].bars
    columns = sorted({round(m["x"]) for m in marks if m["value"]["chart_part"] == "row_top"})
    assert len(columns) == 2
    held = [mark for mark in marks if mark["x"] < columns[1] - 1]
    at = {(m["value"]["chart_part"], m["value"].get("chart_key")): m for m in held}
    for bar in bars:
        left, right = at[("plot_left", bar.key)], at[("plot_right", bar.key)]
        assert left["x"] == pytest.approx(columns[0], abs=1)
        assert right["x"] == pytest.approx(at[("figure_end", bar.key)]["x"], abs=1)
        assert left["y"] > at[("figure_end", bar.key)]["y"] + 5
        assert at[("zero", bar.key)]["y"] > at[("figure_end", bar.key)]["y"] + 3
    for above, below in zip(bars, bars[1:], strict=False):
        assert at[("row_top", below.key)]["y"] > at[("zero_end", above.key)]["y"]


def test_a_word_wider_than_its_space_breaks_and_one_that_fits_does_not(tmp_path: Path) -> None:
    report = in_look(of_a_credit_chart(), "plain")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    call = '([#whole-words("Electrorrefinación de ánodos", text.with(size: 8.5pt), {})],)'
    [wide] = cell_texts(folder, report, "parts", call.format("120pt"))
    [narrow] = cell_texts(folder, report, "parts", call.format("40pt"))
    assert wide == "Electrorrefinación de ánodos"
    assert narrow == "\u200b".join("Electrorrefinación") + " de ánodos"


def test_a_pdf_table_leaves_out_an_unprinted_share_column(tmp_path: Path) -> None:
    sources = [source("mix")]
    block = ContributionBlock(
        id="parts", alias="mix", method_id=GWP.id, by="stage", show_as="table"
    )
    table = contribution_table(
        block,
        sources[0],
        staged(2.0, [stage_part("mining", 3.0, 2.0), stage_part("end", -1.0, 2.0)]),
        GWP,
        "en",
    )
    assert table.unprinted == ["share"]
    hydrated = hydrated_of(group_of([block]), {block.id: table}, sources, {GWP.id: GWP})
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    text = document_text(folder, hydrated)
    assert said("share_own", "en") not in text
    assert "150.00" not in text


def test_an_interval_chart_draws_its_places_ticks_and_heads(tmp_path: Path) -> None:
    run = run_of([category(GWP, 4.2)], [GWP])
    block = SensitivityBlock(id="spread", alias="base", mode="monte_carlo", run_id=run.id)
    table = sensitivity_table(block, source("base"), run, "en")
    hydrated = hydrated_of(group_of([block]), {block.id: table}, [source("base")], {GWP.id: GWP})
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    chart = hydrated.blocks["spread"].drawn[0]
    marks = chart_marks(folder, hydrated, "spread", "interval-of(data, block, false)")
    [low] = [mark for mark in marks if mark["value"]["chart_part"] == "interval_low"]
    [mid] = [mark for mark in marks if mark["value"]["chart_part"] == "interval_mid"]
    [high] = [mark for mark in marks if mark["value"]["chart_part"] == "interval_high"]
    assert low["x"] < mid["x"] < high["x"]
    ticks = [mark["value"]["chart_tick"] for mark in marks if mark["value"]["chart_part"] == "tick"]
    assert chart.scale.ticks[-1].printed in ticks


def test_the_pdf_prints_a_table_s_notes(tmp_path: Path) -> None:
    hydrated = of_a_path()
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    text = document_text(folder, hydrated)
    assert (
        "Each row counts everything upstream of it, so it includes the rows beneath it; "
        "adding rows counts emissions twice." in text
    )


def test_a_compile_leaves_its_package_folders_empty(tmp_path: Path) -> None:
    hydrated = recorded()
    folder = typeset_folder(hydrated, LETTERHEAD, recorded_images(), tmp_path / "work")
    typeset.compile_folder(folder, look_folder(hydrated.look.name) / "fonts")
    assert sorted((folder / "packages").iterdir()) == []
    assert sorted((folder / "cache").iterdir()) == []


def test_the_logo_is_drawn_on_the_cover() -> None:
    logo = png()
    brand = Brand(name="Kimel", logo=BrandLogo(kind="png", sha256=hashlib.sha256(logo).hexdigest()))
    letterhead = Letterhead(brand=brand, logo=logo)
    assert typeset_data(recorded(), letterhead)["logo"] == "logo.png"
    assert b"/Subtype/Image" in typeset_report(recorded(), letterhead, recorded_images())


def test_the_data_the_typesetter_writes_names_the_report_and_the_brand() -> None:
    letterhead = Letterhead(
        brand=Brand(name="Kimel", primary="#1d4f4a", accent="#7fd1c7"), logo=None
    )
    data = typeset_data(recorded(), letterhead)
    assert data["brand"] == {
        "name": "Kimel",
        "primary": "#1d4f4a",
        "accent": "#7fd1c7",
        "label": "#1d4f4a",
        "label_on_tint": "#1d4f4a",
        "tint": "#e8eded",
        "on_tint": "#1d4f4a",
        "on_primary": "#ffffff",
        "on_accent": "#14171f",
    }
    assert data["logo"] is None
    report = data["report"]
    assert isinstance(report, dict)
    assert set(report) == set(HydratedReport.model_fields) - {"log"}


def test_typeset_data_takes_a_primary_colour_from_the_report_settings() -> None:
    letterhead = Letterhead(
        brand=Brand(name="Kimel", primary="#1d4f4a", accent="#7fd1c7"), logo=None
    )
    base = recorded()
    document = base.document.model_copy(update={"settings": LookSettings(primary="#5b3fa0")})
    brand = typeset_data(with_document(base, document), letterhead)["brand"]
    assert isinstance(brand, dict)
    assert brand["primary"] == "#5b3fa0"
    assert brand["accent"] == "#7fd1c7"
    assert brand["label"] == typeset.readable_on("#5b3fa0", "#fdfcf7", typeset.LABEL_RATIO)


def test_typeset_data_takes_an_accent_colour_from_the_report_settings() -> None:
    letterhead = Letterhead(
        brand=Brand(name="Kimel", primary="#1d4f4a", accent="#7fd1c7"), logo=None
    )
    base = recorded()
    document = base.document.model_copy(update={"settings": LookSettings(accent="#5b3fa0")})
    brand = typeset_data(with_document(base, document), letterhead)["brand"]
    assert isinstance(brand, dict)
    assert brand["primary"] == "#1d4f4a"
    assert brand["accent"] == "#5b3fa0"
    assert brand["label"] == typeset.readable_on("#1d4f4a", "#fdfcf7", typeset.LABEL_RATIO)


def test_typeset_data_takes_both_colours_from_the_brand_when_the_report_states_none() -> None:
    letterhead = Letterhead(
        brand=Brand(name="Kimel", primary="#1d4f4a", accent="#7fd1c7"), logo=None
    )
    base = recorded()
    document = base.document.model_copy(update={"settings": LookSettings()})
    brand = typeset_data(with_document(base, document), letterhead)["brand"]
    assert isinstance(brand, dict)
    assert brand["primary"] == "#1d4f4a"
    assert brand["accent"] == "#7fd1c7"


def test_typeset_data_keeps_the_report_settings_over_its_template_settings() -> None:
    letterhead = Letterhead(
        brand=Brand(name="Kimel", primary="#1d4f4a", accent="#7fd1c7"), logo=None
    )
    base = recorded()
    template = TakenTemplate(
        id=uuid.UUID(int=5),
        revision=1,
        name="Firm report",
        look="editorial",
        settings=LookSettings(primary="#1d4f4a"),
    )
    document = base.document.model_copy(
        update={"template": template, "settings": LookSettings(primary="#5b3fa0")}
    )
    brand = typeset_data(with_document(base, document), letterhead)["brand"]
    assert isinstance(brand, dict)
    assert brand["primary"] == "#5b3fa0"


def test_a_report_with_no_look_of_its_own_is_typeset_in_its_template_s() -> None:
    base = recorded()
    template = TakenTemplate(
        id=uuid.UUID(int=6),
        revision=1,
        name="Firm report",
        look="technical",
        settings=LookSettings(),
    )
    document = base.document.model_copy(update={"look": None, "template": template})
    templated = with_document(base, document)
    images = recorded_images()
    technical = typeset.typeset_report(in_look(base, "technical"), LETTERHEAD, images)
    plain = typeset.typeset_report(in_look(base, "plain"), LETTERHEAD, images)
    assert typeset.typeset_report(templated, LETTERHEAD, images) == technical
    assert typeset.typeset_report(templated, LETTERHEAD, images) != plain


def test_the_label_reads_on_editorial_paper() -> None:
    def luminance(colour: str) -> float:
        rgb = np.array(list(bytes.fromhex(colour[1:]))) / 255
        linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        return float(linear @ [0.2126, 0.7152, 0.0722])

    paper = "#fdfcf7"
    label = "#807340"
    assert (luminance(paper) + 0.05) / (luminance(label) + 0.05) >= 4.5
    assert typeset.readable_on("#3a5680", paper, 4.5) == "#3a5680"
    pale = Letterhead(brand=Brand(primary="#ffe680"), logo=None)
    brand = typeset_data(recorded(), pale)["brand"]
    assert isinstance(brand, dict) and brand["label"] == label and brand["primary"] == "#ffe680"


def test_the_label_darkens_to_4_5_with_no_stated_primary_and_5_0_when_stated() -> None:
    letterhead = Letterhead(brand=Brand(primary="#1976d2"), logo=None)
    unstated = typeset_data(recorded(), letterhead)["brand"]
    assert isinstance(unstated, dict)
    assert unstated["label"] == "#1975d0"
    assert unstated["label_on_tint"] == "#176ec3"
    base = recorded()
    document = base.document.model_copy(update={"settings": LookSettings(primary="#1976d2")})
    stated = typeset_data(with_document(base, document), letterhead)["brand"]
    assert isinstance(stated, dict)
    assert stated["label"] == "#176ec3"
    assert stated["label_on_tint"] == "#176ec3"


@pytest.mark.parametrize("look", held_looks())
def test_the_whole_opening_uses_the_readable_label(tmp_path: Path, look: str) -> None:
    pale = Letterhead(brand=Brand(primary="#ffe680"), logo=None)
    report = in_look(copper_opening("en", False), look)
    folder = typeset_folder(report, pale, {}, tmp_path)
    svg = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(format="svg")
    first = svg[0] if isinstance(svg, list) else svg
    label = "#786c3c" if look in ("briefing", "sheet") else "#807340"
    if look in ("briefing", "sheet"):
        fills = text_fills([first.decode("utf-8")])
        assert label.lower() in fills
        assert pale.brand.primary.lower() not in fills
    else:
        assert label.encode() in first and pale.brand.primary.encode() not in first


@pytest.mark.parametrize("look", ["briefing", "sheet"])
def test_the_new_looks_draw_their_labels_in_the_label_on_tint(tmp_path: Path, look: str) -> None:
    letterhead = Letterhead(brand=Brand(primary="#1976d2"), logo=None)
    report = in_look(recorded(), look)
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    svg = "".join(svg_pages(folder, report)).lower()
    assert "#176ec3" in svg
    assert ("#1975d0" in svg) is False


@pytest.mark.parametrize("look", ["plain", "technical", "declaration"])
def test_the_three_older_looks_draw_the_brand_primary_after_a_darkened_cover(
    tmp_path: Path, look: str
) -> None:
    pale = Letterhead(brand=Brand(primary="#ffe680"), logo=None)

    def fills_of(report: HydratedReport, images: dict[str, bytes], name: str) -> tuple[str, str]:
        folder = typeset_folder(report, pale, images, tmp_path / name)
        styles = text_styles(folder, report)
        title = max(
            (one for one in styles if one["text"] == report.document.title),
            key=lambda one: float(one["size"]),
        )
        number = report.sections[0].number
        heading_text = f"{number} {report.sections[0].title}"
        heading = max(
            (one for one in styles if one["text"] == heading_text),
            key=lambda one: float(one["size"]),
        )
        return fill_hex(title["fill"]), fill_hex(heading["fill"])

    coverless = spacing_report(look, LookSettings())
    opening = with_settings(recorded(), look, LookSettings())
    stated_coverless = spacing_report(look, LookSettings(primary="#ffe680"))
    stated_opening = with_settings(recorded(), look, LookSettings(primary="#ffe680"))
    assert fills_of(coverless, {}, "coverless") == ("#ffe680", "#ffe680")
    assert fills_of(opening, recorded_images(), "opening") == ("#807340", "#ffe680")
    assert fills_of(stated_coverless, {}, "stated_coverless") == ("#786c3c", "#786c3c")
    assert fills_of(stated_opening, recorded_images(), "stated_opening") == (
        "#786c3c",
        "#786c3c",
    )


@pytest.mark.parametrize(
    ("look", "shade", "box_fill"),
    [
        ("plain", "#ffe680", "#fffdf5"),
        ("technical", "#ffe680", "#fffdf5"),
        ("declaration", "#ffe680", "#fffdf5"),
        ("editorial", "#807340", "#f5f4f0"),
        ("briefing", "#786c3c", "#f4f3ef"),
        ("sheet", "#786c3c", "#f4f3ef"),
    ],
)
def test_the_draft_box_draws_its_heading_in_the_primary_the_look_sets(
    tmp_path: Path, look: str, shade: str, box_fill: str
) -> None:
    pale = Letterhead(brand=Brand(primary="#ffe680"), logo=None)
    report = in_look(of_an_unavailable_study(), look)
    assert report.draft is not None
    folder = typeset_folder(report, pale, {}, tmp_path / "draft")
    styles = text_styles(folder, report)
    heading = next(one for one in styles if one["text"] == report.draft.heading)
    assert fill_hex(heading["fill"]) == shade
    pages = svg_pages(folder, report)
    paper = "#fdfcf7" if look == "editorial" else "#ffffff"
    top = 0.0 if look == "briefing" else PAGE_MARGINS[look][1]
    assert draft_box_fill([pages[0]], paper, PAGE_MARGINS[look][0], top) == box_fill
    shapes = report_svg_shapes(folder, report)[1]
    assert any(
        shape.fill.lower() == shade and shape.right - shape.left == pytest.approx(1.2, abs=0.05)
        for shape in shapes
    )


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


def picture_of(
    content: bytes, *, title: str = "The product", credit: str = "Carlos"
) -> HydratedReport:
    """A report of one group holding a product image block whose image the report holds."""
    block = ProductImageBlock(id="shot", title=title, alt="a red square", credit=credit)
    image = report_image(content)
    answered = HydratedImage(
        kind="product_image",
        id="shot",
        title=title,
        alt="a red square",
        credit=credit,
        image=image,
        awaiting=False,
    )
    return hydrated_of(group_of([block]), {"shot": answered}, [], {}, images={"shot": image})


def awaiting_picture() -> HydratedReport:
    """A report of one group holding a product image block whose image no one uploaded."""
    block = ProductImageBlock(id="shot", title="The product", alt="a red square")
    answered = HydratedImage(
        kind="product_image",
        id="shot",
        title="The product",
        alt="a red square",
        credit="",
        image=None,
        awaiting=True,
    )
    return hydrated_of(group_of([block]), {"shot": answered}, [], {})


COPPER_TITLE = "Huella de carbono del cátodo de cobre — Chile (BAFU 2026)"
COPPER_DESCRIPTION = (
    "Huella de carbono de un kilogramo de cátodo de cobre Grado A producido en Chile "
    "por la ruta pirometalúrgica, de la cuna a la puerta, informada conforme a ISO 14067:2018."
)


def copper_opening(language: Language, photo: bool) -> HydratedReport:
    result = of_a_headline(language)
    picture = picture_of(png(), title="", credit="") if photo else awaiting_picture()
    result_split = copper_split()
    graph = graph_of_result(copper(), result_split, 1.0, language)
    assert result_split.stages is not None
    split = split_separate(result_split.stages, result_split.total.value, [])
    assert graph is not None
    model = ModelGraphBlock(id="model", title="Modelo por etapas", alias="base", method_id=GWP.id)
    headline = result.document.groups[0].blocks[0].model_copy(update={"title": ""})
    group = NamedGroup(
        id="opening",
        title="Apertura",
        place="opening",
        blocks=[headline, picture.document.groups[0].blocks[0], model],
    )
    report = hydrated_of(
        [group],
        {
            "result": result.blocks["result"].model_copy(update={"title": ""}),
            **picture.blocks,
            "model": graph_of(model, graph, split, 1.0, language),
        },
        result.sources,
        {GWP.id: GWP},
        title=COPPER_TITLE,
        language=language,
        images=picture.document.images,
    )
    document = report.document.model_copy(update={"description": COPPER_DESCRIPTION})
    return in_look(with_cover(report.model_copy(update={"document": document})), "editorial")


LONG_STAGE_PREFIX = "agua suelo aire fuego tierra viento "


def long_opening(look: str) -> HydratedReport:
    """An opening whose headline names twenty long stages reported separately and long facts
    beside a graph of those twenty stages."""
    names = [f"etapa {index:02d} " + LONG_STAGE_PREFIX for index in range(20)]
    parts = [stage_part(name, 1.0, 20.0) for name in names]
    split = staged(20.0, parts)
    metadata = {
        "declared_unit": DECLARED,
        "year": 2024,
        "first": "dato " + "claro " * 70,
        "second": "dato " + "firme " * 70,
    }
    facts = [ResultFact(label="Año", key="year")]
    facts.extend(
        [ResultFact(label="Primero", key="first"), ResultFact(label="Segundo", key="second")]
    )
    headline_block = KeyResultBlock(
        id="result",
        title="",
        alias="base",
        method_id=GWP.id,
        digits=3,
        per="declared_unit",
        facts=facts,
    )
    held = source("base", metadata=metadata, apart=names)
    answered = headline_of(
        headline_block,
        held,
        [DemandItem(ref=ForegroundRef(code="refining"), amount=1.0)],
        Score(value=4.466684873780768, unit=GWP.unit, method_id=GWP.id),
        GWP,
        "es",
        split_separate(split.stages or [], split.total.value, names),
    )
    assert split.stages is not None
    stage_split = split_separate(split.stages, split.total.value, names)
    arrows = [(names[before], names[after]) for before, after in STRESS_ARROWS]
    graph = a_graph(names, arrows, names[5])
    model = ModelGraphBlock(id="model", title="Modelo por etapas", alias="base", method_id=GWP.id)
    group = NamedGroup(
        id="opening",
        title="Apertura",
        place="opening",
        blocks=[headline_block, model],
    )
    report = hydrated_of(
        [group],
        {
            "result": answered,
            "model": graph_of(model, graph, stage_split, 1.0, "es"),
        },
        [held],
        {GWP.id: GWP},
        title=COPPER_TITLE,
        language="es",
    )
    return in_look(with_cover(report), look)


def pdf_words(
    folder: Path, report: HydratedReport
) -> tuple[list[tuple[int, float, float, float, float, str]], int]:
    """Each word the compiled PDF carries, with its page and box, and the page count. The PDF is
    compiled on every system; its words are read with poppler's `pdftotext` on all but Windows,
    which packages none, the fonts and the Typst that place them being the same on each."""
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    if sys.platform == "win32":
        pytest.skip("the PDF compiled; its words are read by pdftotext, on Linux and macOS")
    binary = shutil.which("pdftotext")
    assert binary is not None, "install poppler, whose pdftotext reads a PDF's words"
    answer = subprocess.run([binary, "-bbox", "-", "-"], input=pdf, capture_output=True, check=True)
    html = answer.stdout.decode("utf-8")
    pages = re.findall(r'<page width="([0-9.]+)" height="([0-9.]+)">(.*?)</page>', html, re.S)
    words: list[tuple[int, float, float, float, float, str]] = []
    for number, (_, _, body) in enumerate(pages, start=1):
        for found in re.finditer(
            r'<word xMin="([0-9.]+)" yMin="([0-9.]+)" xMax="([0-9.]+)" yMax="([0-9.]+)">'
            r"(.*?)</word>",
            body,
        ):
            words.append(
                (
                    number,
                    float(found.group(1)),
                    float(found.group(2)),
                    float(found.group(3)),
                    float(found.group(4)),
                    found.group(5),
                )
            )
    return words, len(pages)


@pytest.mark.parametrize("look", held_looks())
def test_every_word_of_a_long_editorial_opening_is_on_its_page_body(
    tmp_path: Path, look: str
) -> None:
    report = long_opening(look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    words_found, _ = pdf_words(folder, report)
    headline = report.blocks["result"]
    title = report.blocks["model"].title
    labels = [fact.label for fact in headline.facts]
    if look == "sheet":
        title = title.upper()
        labels = [label.upper() for label in labels]
    elif look == "briefing":
        labels = [label.upper() for label in labels]
    expected = [
        headline.separate,
        title,
        *labels,
        *(fact.value for fact in headline.facts),
    ]
    pattern = r"[^\W_]+"
    words = Counter(re.findall(pattern, " ".join(expected).replace("\u2082", "2")))
    drawn = Counter(
        found
        for *_, word in words_found
        for found in re.findall(pattern, word.replace("\u2082", "2"))
    )
    assert not (words - drawn)
    margins = {
        "briefing": (34.0, 84.0, 76.0),
        "editorial": (35.0, 76.0, 90.0),
        "plain": (25 * 72 / 25.4, 25 * 72 / 25.4, 25 * 72 / 25.4),
        "declaration": (22 * 72 / 25.4, 22 * 72 / 25.4, 22 * 72 / 25.4),
        "sheet": (40.0, 88.0, 76.0),
        "technical": (20 * 72 / 25.4, 20 * 72 / 25.4, 20 * 72 / 25.4),
    }
    left, top, bottom = margins[look]
    page_width, page_height = 210 * 72 / 25.4, 297 * 72 / 25.4
    wanted = {word for word in words if len(word) >= 4}
    for page, x1, y1, x2, y2, text in words_found:
        if not wanted & set(re.findall(pattern, text.replace("\u2082", "2"))):
            continue
        assert x1 >= left - 1 and x2 <= page_width - left + 1, (text, page, x1, x2)
        assert y1 >= top - 30 and y2 <= page_height - bottom + 1, (text, page, y1, y2)


def test_an_editorial_opening_that_fits_the_page_moves_whole_under_a_long_title(
    tmp_path: Path,
) -> None:
    report = copper_opening("es", False)
    headline = report.blocks["result"]
    facts = [
        PrintedFact(label=f"Campo {index}", value=" ".join(["palabra"] * 25)) for index in range(5)
    ]
    headline = headline.model_copy(update={"facts": [*headline.facts, *facts]})
    report = report.model_copy(update={"blocks": {**report.blocks, "result": headline}})
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    words, _ = pdf_words(folder, report)
    assert any(page == 1 and word == "kilogramo" for page, *_, word in words)
    feature = {headline.printed, "Campo", "palabra", "Límite", "sistema", "Año", "2024"}
    on_page = [(page, y2, word) for page, _x1, _y1, _x2, y2, word in words if word in feature]
    assert {page for page, _, _ in on_page} == {2}
    assert sum(1 for _, _, word in on_page if word == "palabra") == 125
    assert all(y2 <= 297 * 72 / 25.4 - 90 + 1 for _, y2, _ in on_page)


def printed_lines(folder: Path, report: HydratedReport) -> list[tuple[str, int, float]]:
    """Text, physical page and point size as laid out by Typst."""
    source = folder / "report.typ"
    source.write_text(
        '#show regex(".+"): it => context { metadata((it.text,here().page(),text.size.pt()));it }\n'
        + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return [
        (entry[0], entry[1], entry[2])
        for entry in queried(folder, report, "metadata", "value")
        if isinstance(entry, list)
    ]


def headline_before_a_page_break(width: str) -> HydratedReport:
    """A headline whose title stands at the bottom of a page and its number on the next."""
    base = of_a_headline("en")
    block = base.document.groups[0].blocks[0]
    answered = base.blocks["result"]
    held = base.sources[0]
    blocks: list[ReportBlock] = []
    hydrated: dict[str, HydratedBlock] = {}
    for index in range(9):
        block_id = f"filler{index}"
        blocks.append(block.model_copy(update={"id": block_id, "title": f"Filler {index}"}))
        hydrated[block_id] = answered.model_copy(
            update={"id": block_id, "title": f"Filler {index}", "printed": str(index + 1)}
        )
    targets = (
        [("full", "Resultado", "9.999")]
        if width == "full"
        else [("half", "Resultado A", "9.999"), ("half", "Resultado B", "8.888")]
    )
    for index, (item_width, title, printed) in enumerate(targets):
        block_id = f"target{index}"
        blocks.append(
            block.model_copy(update={"id": block_id, "title": title, "width": item_width})
        )
        hydrated[block_id] = answered.model_copy(
            update={"id": block_id, "title": title, "printed": printed}
        )
    return hydrated_of(group_of(blocks), hydrated, [held], {GWP.id: GWP})


@pytest.mark.parametrize("width", ["full", "half"])
def test_a_headline_title_stays_with_its_number_at_both_widths(tmp_path: Path, width: str) -> None:
    report = headline_before_a_page_break(width)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    lines = printed_lines(folder, report)
    targets = (
        [("Resultado", "9.999")]
        if width == "full"
        else [("Resultado A", "9.999"), ("Resultado B", "8.888")]
    )
    for title, number in targets:
        title_pages = {page for text, page, _ in lines if text == title}
        number_pages = {page for text, page, _ in lines if text == number}
        assert title_pages and title_pages == number_pages


def declaration_cover_with_quiet_headline() -> HydratedReport:
    """A declaration cover whose opening headline carries every quiet line beside a graph."""
    report = copper_opening("en", False)
    document = report.document.model_copy(update={"cover": ReportCover()})
    reported = report.model_copy(update={"document": document})
    headline = reported.blocks["result"]
    fact = headline.facts[0]
    quiet = [
        fact.model_copy(update={"label": f"Note {index}", "value": f"value {index}"})
        for index in range(13)
    ]
    headline = headline.model_copy(
        update={
            "separate": "Reported separately: D (\u2212163.7 kg CO2-Eq).",
            "taken": "This total counts amounts below zero: D (\u2212163.7 kg CO2-Eq).",
            "facts": [*headline.facts, *quiet],
        }
    )
    return in_look(
        reported.model_copy(update={"blocks": {**reported.blocks, "result": headline}}),
        "declaration",
    )


def test_the_declaration_cover_keeps_its_opening_and_about_line_on_one_page(
    tmp_path: Path,
) -> None:
    report = declaration_cover_with_quiet_headline()
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    lines = printed_lines(folder, report)
    assert {page for text, page, _ in lines if text == report.about} == {1}
    pages = pages_of(folder, report)
    contents_page = next(page for text, page, _ in lines if text == "Contents")
    for page in range(1, contents_page):
        body = [
            text
            for text, at, _ in lines
            if at == page
            and text
            not in (
                report.document.title,
                f"{report.words.version} {report.seq}",
                f"{page} / {pages}",
            )
        ]
        assert len(body) != 1
    cover = " ".join(text for text, page, _ in lines if page == 1)
    for quiet in (
        "Reported separately: D",
        "This total counts amounts below zero: D",
    ):
        assert quiet in cover
    assert "Modelo por etapas" in " ".join(text for text, _page, _ in lines)


@pytest.mark.parametrize("photo", [True, False])
def test_the_copper_opening_fits_one_editorial_page(tmp_path: Path, photo: bool) -> None:
    report = copper_opening("es", photo)
    folder = typeset_folder(report, LETTERHEAD, {"shot": png()} if photo else {}, tmp_path)
    assert pages_of(folder, report) == 1
    lines = printed_lines(folder, report)
    page = " ".join(line for line, number, _ in lines if number == 1)
    graph = report.blocks["model"]
    assert graph.form == "graph" and graph.graph is not None and len(graph.graph.nodes) == 7
    for word in (
        COPPER_TITLE,
        COPPER_DESCRIPTION,
        "4,467",
        "Modelo por etapas",
        graph.counts,
        *(node.label for node in graph.graph.nodes),
        *report.document.cover.model_dump().values(),
        "CLIENTE",
        "AUTOR",
        "VERSIÓN",
        "FECHA",
    ):
        assert word in page
    assert "Imagen del producto" not in page and "The product" not in page
    assert len(red_boxes(page_images(folder, report)[0])) == int(photo)


@pytest.mark.parametrize(("length", "points"), [(40, 44), (90, 38), (150, 30)])
def test_editorial_steps_the_title_down_as_it_wraps(
    tmp_path: Path, length: int, points: int
) -> None:
    title = ("litio iii " * 15)[: length - 1] + "i"
    report = in_look(hydrated_of([], {}, [], {}, title=title), "editorial")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    assert (title, 1, points) in printed_lines(folder, report)


def test_an_unbroken_title_keeps_every_letter_at_the_smallest_size(tmp_path: Path) -> None:
    title = "X" * 150
    report = in_look(hydrated_of([], {}, [], {}, title=title), "editorial")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    lines = printed_lines(folder, report)
    printed = "".join(line for line, page, size in lines if page == 1 and size == 30)
    assert printed.replace("\u200b", "") == title


def test_editorial_keeps_the_lines_of_the_twenty_stage_graph(tmp_path: Path) -> None:
    model = graph_report(stress_graph())
    group = model.document.groups[0].model_copy(update={"place": "opening"})
    report = in_look(hydrated_of([group], model.blocks, model.sources, {GWP.id: GWP}), "editorial")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    source = folder / "report.typ"
    source.write_text(
        '#show regex("Intercambio térmico"): it => {\n'
        "  context metadata(here().position().y.pt()); it\n"
        "  context metadata(here().position().y.pt())\n"
        "}\n" + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    start, end = [y for y in queried(folder, report, "metadata", "value") if isinstance(y, float)]
    assert 0 < end - start <= 10


def test_a_long_description_follows_the_graph_on_the_next_page(tmp_path: Path) -> None:
    report = copper_opening("es", True)
    description = " ".join([COPPER_DESCRIPTION] * 3)
    document = report.document.model_copy(update={"description": description})
    report = report.model_copy(update={"document": document})
    folder = typeset_folder(report, LETTERHEAD, {"shot": png()}, tmp_path)
    lines = printed_lines(folder, report)
    assert [page for line, page, _ in lines if line == "refining"] == [1]
    assert [page for line, page, _ in lines if line == description] == [2]


@pytest.mark.parametrize(
    ("long_description", "extra"), [(True, False), (True, True), (False, True)]
)
def test_editorial_contents_follow_the_opening_continuation_on_page_two(
    tmp_path: Path, long_description: bool, extra: bool
) -> None:
    copper = copper_opening("es", True)
    opening = copper.document.groups[0]
    section = NamedGroup(id="results", title="Resultados")
    blocks = dict(copper.blocks)
    for group in [opening, section] if extra else [section]:
        body = f"Texto de {group.title}"
        group.blocks.append(NarrativeBlock(id=group.id, body=body))
        blocks[group.id] = prose(group.id).model_copy(
            update={"runs": [TextRun(text=body)], "parts": [TextPart(text=body)]}
        )
    report = hydrated_of(
        [opening, section],
        blocks,
        copper.sources,
        {GWP.id: GWP},
        title=COPPER_TITLE,
        language="es",
        images=copper.document.images,
    )
    description = " ".join([COPPER_DESCRIPTION] * 3) if long_description else ""
    document = copper.document.model_copy(
        update={"groups": [opening, section], "description": description}
    )
    report = with_document(report, document)
    folder = typeset_folder(report, LETTERHEAD, {"shot": png()}, tmp_path)
    lines = printed_lines(folder, report)
    expected = [description] if long_description else []
    if extra:
        expected.append("Texto de Apertura")
    expected.extend(["Contenido", "Texto de Resultados"])
    assert [line for line, page, _ in lines if page == 2 and line in expected] == expected
    assert pages_of(folder, report) == 2


def editorial_prose(words: int) -> HydratedReport:
    groups = []
    blocks: dict[str, HydratedBlock] = {}
    for index in range(6):
        section = NamedGroup(id=f"s{index}", title=f"Scope {index}", description=f"Detail {index}")
        for at in range(4):
            key = f"p{index}_{at}"
            title = f"Boundary {key}"
            body = f"Start {key} " + "copper " * words
            section.blocks.append(NarrativeBlock(id=key, title=title, body=body))
            blocks[key] = prose(key, title).model_copy(
                update={"runs": [TextRun(text=body)], "parts": [TextPart(text=body)]}
            )
        groups.append(section)
    return in_look(hydrated_of(groups, blocks, [], {}), "editorial")


def editorial_positions(folder: Path, report: HydratedReport) -> dict[str, tuple[int, float]]:
    """The page and baseline at the start of each line, excluding outline entries."""
    source = folder / "report.typ"
    source.write_text(
        '#show regex(".+"): it => {\n'
        "  box(width: 0pt, height: 0pt, context {\n"
        "    metadata((it.text, here().page(), here().position().y.pt(), text.size.pt()))\n"
        "  }); it\n"
        "}\n" + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return {
        line[0].strip(): (line[1], line[2])
        for line in queried(folder, report, "metadata", "value")
        if isinstance(line, list) and ("Scope" not in line[0] or line[3] == 22)
    }


@pytest.mark.parametrize("words", [3, 31, 84, 123, 195])
def test_editorial_titles_and_descriptions_stay_with_their_text(tmp_path: Path, words: int) -> None:
    report = editorial_prose(words)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    positions = editorial_positions(folder, report)
    for section in report.sections:
        heading = f"{section.number} {section.title}"
        assert positions[heading][0] == positions[section.description][0]
        assert positions[heading][0] == positions[section.items[0].caption][0]
        for item in section.items:
            body = f"Start {item.id} " + "copper " * words
            assert positions[item.caption][0] == positions[body.strip()][0], item.caption


def test_editorial_titles_are_closer_to_their_own_paragraph(tmp_path: Path) -> None:
    report = editorial_prose(1)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    positions = editorial_positions(folder, report)
    above, title, below = (
        positions[key][1] for key in ("Start p0_0 copper", "Boundary p0_1", "Start p0_1 copper")
    )
    assert title - above >= below - title + 6
    assert 10 < below - title < 18


LONG_WORDS = ["copper"] * 24 + ["electric"] * 25 + ["cathode"]
LONG_CITED = " ".join(LONG_WORDS)


def long_cited_report(look: str) -> HydratedReport:
    """A narrative whose body and title both cite a four-hundred-character metadata text."""
    block = NarrativeBlock(id="read", title="{{meta:base:norma}}", body="{{meta:base:norma}}")
    held = source("base", metadata={"norma": LONG_CITED})
    values = {"meta:base:norma": CitedText(key="meta:base:norma", text=LONG_CITED)}
    read_title = title_of(block.title, values, None, {}, {}, "en")
    assert read_title.printed == LONG_CITED
    check = verify_narrative(block, values, {}, {})
    runs = prose_runs(block, values, {}, {}, {"base": held}, {GWP.id: GWP}, {}, "en")
    assert runs is not None
    written = block.model_copy(update={"title": LONG_CITED})
    narrative = HydratedNarrative(
        kind="narrative",
        id="read",
        title=LONG_CITED,
        prompt="",
        check=check,
        runs=runs,
        parts=body_parts(block, values, "en"),
        moved=[],
    )
    return in_look(
        hydrated_of(group_of([written]), {written.id: narrative}, [held], {GWP.id: GWP}),
        look,
    )


def word_marks(folder: Path, report: HydratedReport) -> list[dict]:
    """Each word the page draws with its page, left edge, top edge and width."""
    source = folder / "report.typ"
    rule = (
        '#show regex("[A-Za-z]+"): it => box({\n'
        "  it\n"
        "  context {\n"
        "    let pos = here().position()\n"
        "    metadata((word: it.text, page: here().page(), x: pos.x.pt(), "
        "y: pos.y.pt(), width: measure(it).width.pt()))\n"
        "  }\n"
        "})\n"
    )
    source.write_text(rule + source.read_text(encoding="utf-8"), encoding="utf-8")
    return [
        entry
        for entry in queried(folder, report, "metadata", "value")
        if isinstance(entry, dict) and "word" in entry
    ]


def _long_code(index: int) -> str:
    return chr(97 + index // 10) + chr(97 + index % 10)


def long_headline_report() -> HydratedReport:
    """A half-width headline whose twenty long stages reported separately and long per text
    exceed a page."""
    base = of_a_headline("en")
    block = base.document.groups[0].blocks[0].model_copy(update={"width": "half"})
    answered = base.blocks["result"]
    stages = ", ".join(
        f"stage{_long_code(index)} " + " ".join(["copper"] * 15) for index in range(20)
    )
    per_text = " ".join(
        f"perword{_long_code(index)} " + " ".join(["silver"] * 8) for index in range(6)
    ).ljust(400)
    answered = answered.model_copy(
        update={"per": per_text, "separate": f"Reported separately: {stages}."}
    )
    short = block.model_copy(update={"id": "short", "title": "Short"})
    short_answered = answered.model_copy(
        update={"id": "short", "title": "Short", "per": "per 1 kg", "separate": ""}
    )
    return hydrated_of(
        group_of([block, short]),
        {"result": answered, "short": short_answered},
        base.sources,
        {GWP.id: GWP},
    )


@pytest.mark.parametrize("look", held_looks())
def test_a_headline_taller_than_a_page_keeps_every_word_on_its_page_body(
    tmp_path: Path, look: str
) -> None:
    report = in_look(long_headline_report(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    held = report.blocks["result"]
    words = " ".join(
        [held.printed, held.unit or "", held.per, held.separate, held.case, held.method]
    )
    expected = Counter(re.findall(r"[A-Za-z]+", words))
    marks = word_marks(folder, report)
    if look == "briefing":
        marks = [mark for mark in marks if mark["y"] <= A4_HEIGHT - PAGE_MARGINS[look][3] + 0.2]
    pages = {
        mark["page"]
        for mark in marks
        if mark["word"].startswith("stage") or mark["word"].startswith("perword")
    }
    assert pages
    ours = [mark for mark in marks if mark["page"] in pages and mark["word"] in set(expected)]
    counted = Counter(mark["word"] for mark in ours)
    for word, count in expected.items():
        assert counted[word] >= count, (look, word, count, counted[word])
    left, top, right, bottom = PAGE_MARGINS[look]
    assert ours
    for mark in ours:
        assert left - 0.2 <= mark["x"], (look, mark)
        assert mark["x"] + mark["width"] <= A4_WIDTH - right + 0.2, (look, mark)
        assert top - 0.2 <= mark["y"] <= A4_HEIGHT - bottom + 0.2, (look, mark)


@pytest.mark.parametrize("look", held_looks())
def test_a_common_headline_at_half_width_stays_whole(tmp_path: Path, look: str) -> None:
    base = of_a_headline("en")
    first = base.document.groups[0].blocks[0].model_copy(update={"width": "half"})
    second = first.model_copy(update={"id": "second", "title": "Second"})
    answered = base.blocks["result"]
    second_answered = answered.model_copy(update={"id": "second", "title": "Second"})
    report = in_look(
        hydrated_of(
            group_of([first, second]),
            {"result": answered, "second": second_answered},
            base.sources,
            {GWP.id: GWP},
            language="en",
        ),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = styled_lines(folder, report)
    wanted = [
        text
        for text in (
            answered.printed,
            answered.per,
            answered.separate,
            answered.case,
            answered.method,
        )
        if text
    ]
    found = [next(one for one in lines if one["text"] == text) for text in wanted]
    assert len({one["page"] for one in found}) == 1


@pytest.mark.parametrize("look", held_looks())
def test_a_four_hundred_character_cited_text_wraps_within_the_margins(
    tmp_path: Path, look: str
) -> None:
    assert len(LONG_CITED) == 400
    report = long_cited_report(look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = word_marks(folder, report)
    ours = [mark for mark in marks if mark["word"] in set(LONG_WORDS)]
    assert Counter(mark["word"] for mark in ours) == Counter(LONG_WORDS) + Counter(LONG_WORDS)
    left, top, right, bottom = PAGE_MARGINS[look]
    for mark in ours:
        assert mark["x"] >= left - 0.2, (look, mark)
        assert mark["x"] + mark["width"] <= A4_WIDTH - right + 0.2, (look, mark)
        assert top - 0.2 <= mark["y"] <= A4_HEIGHT - bottom + 0.2, (look, mark)
    assert len({round(mark["y"], 1) for mark in ours}) > 1


def test_editorial_repeats_the_logo_on_each_page(tmp_path: Path) -> None:
    report = editorial_prose(31)
    folder = typeset_folder(report, Letterhead(brand=LETTERHEAD.brand, logo=png()), {}, tmp_path)
    pages = page_images(folder, report)
    assert len(pages) > 1
    for page in pages:
        [logo] = red_boxes(page)
        assert logo[0] < 60 and logo[1] < 60 and logo[2] < 35


def test_editorial_sets_gases_in_the_opening_unit_table_header_and_prose(tmp_path: Path) -> None:
    report = copper_opening("es", False)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "opening")
    source = folder / "report.typ"
    source.write_text(
        '#show regex("CO₂"): it => context { metadata(text.size.pt()); it }\n'
        + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    assert 22.3 in queried(folder, report, "metadata", "value")

    table = in_look(of_an_exponent("a table cell"), "editorial")
    folder = typeset_folder(table, LETTERHEAD, {}, tmp_path / "table")
    assert "kg CO₂-Eq</th>" in document_text(folder, table)

    body = "CO2, N2O (CH4). 2CO2 CO20 éN2O N2Ox XCH4 CH42 CO2_CH4"
    block = NarrativeBlock(id="read", body=body)
    held = prose().model_copy(update={"runs": [TextRun(text=body)], "parts": [TextPart(text=body)]})
    narrative = in_look(hydrated_of(group_of([block]), {"read": held}, [], {}), "editorial")
    folder = typeset_folder(narrative, LETTERHEAD, {}, tmp_path / "prose")
    assert "CO₂, N₂O (CH₄). 2CO2 CO20 éN2O N2Ox XCH4 CH42 CO₂_CH₄" in document_text(
        folder, narrative
    )


def test_editorial_without_an_opening_puts_contents_and_section_one_after_the_cover(
    tmp_path: Path,
) -> None:
    report = in_look(with_cover(of_a_headline()), "editorial")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path)
    lines = printed_lines(folder, report)
    assert pages_of(folder, report) == 2
    assert any(line == "Diciembre 2026" and page == 1 for line, page, _ in lines)
    for word in ("Contenido", "1 Findings", "4,467"):
        assert any(line == word and page == 2 for line, page, _ in lines)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("draft", [False, True])
def test_the_opening_prints_once_without_numbers_or_footnotes(
    tmp_path: Path, look: str, language: Language, draft: bool
) -> None:
    report = in_look(copper_opening(language, True), look)
    if draft:
        report = report.model_copy(update={"draft": of_an_unavailable_study(language).draft})
    assert (report.draft is not None) == draft
    folder = typeset_folder(report, LETTERHEAD, {"shot": png()}, tmp_path)
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert not warnings and pdf.startswith(b"%PDF-")
    assert not captions(folder, report)
    lines = printed_lines(folder, report)
    text = " ".join(line for line, _, _ in lines)
    graph = report.blocks["model"]
    assert graph.form == "graph"
    score = printed_number(4.466684873780768, 4, language)
    title = graph.title.upper() if look == "sheet" else graph.title
    for word in (score, "Climate change: fossil, GWP100", title, graph.counts):
        assert text.count(word) == 1
    assert report.opening is not None
    assert report.opening.items[0].caption not in text
    if draft:
        assert report.draft is not None and report.draft.heading in text


def opening_with_a_table_and_a_chart() -> HydratedReport:
    """The recorded report with its table and its chart moved into the opening, each read by the
    caption and the footnote the report states for it."""
    hydrated = recorded()
    opening = hydrated.opening
    assert opening is not None
    [findings] = hydrated.sections
    moved = {"scores", "processes"}
    carried = [
        item.model_copy(update={"number": None}) for item in findings.items if item.id in moved
    ]
    kept = [item for item in findings.items if item.id not in moved]
    return hydrated.model_copy(
        update={
            "opening": opening.model_copy(
                update={"items": [item for item in opening.items if item.id != "photo"] + carried}
            ),
            "sections": [findings.model_copy(update={"items": kept})],
        }
    )


@pytest.mark.parametrize("look", held_looks())
def test_a_table_or_a_chart_of_the_opening_keeps_its_caption_and_its_footnote(
    tmp_path: Path, look: str
) -> None:
    report = in_look(opening_with_a_table_and_a_chart(), look)
    assert report.opening is not None
    items = {item.id: item for item in report.opening.items}
    assert (items["scores"].caption, items["scores"].footnote) == (
        "Scores of each source",
        "gwp \u00b7 fixture",
    )
    assert (items["processes"].caption, items["processes"].footnote) == (
        "Climate change of widget, by process",
        "Total 4.16 kg CO2-Eq \u00b7 gwp: Climate change \u00b7 fixture",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    text = " ".join(line for line, _page, _size in printed_lines(folder, report))
    for item, words in (
        (items["scores"], ["Scores of each source", "gwp \u00b7 fixture"]),
        (
            items["processes"],
            ["Climate change of widget, by process", "gwp: Climate change \u00b7 fixture"],
        ),
    ):
        for word in words:
            shown = [
                one
                for one in [*report.opening.items, *report.sections[0].items]
                if (one.chart is not None or one.table)
                and (
                    (one.caption is not None and word in one.caption)
                    or (one.footnote is not None and word in one.footnote)
                )
            ]
            assert text.count(word) == len(shown), (item.id, word)


def test_the_image_of_a_block_is_written_beside_the_document_under_its_hash(
    tmp_path: Path,
) -> None:
    content = png(4)
    hydrated = picture_of(content)
    record = hydrated.document.images["shot"]
    folder = typeset_folder(hydrated, LETTERHEAD, {"shot": content}, tmp_path / "work")
    assert (folder / f"image-{record.sha256}.png").read_bytes() == content
    assert b"/Subtype/Image" in typeset_report(hydrated, LETTERHEAD, {"shot": content})


def png_with_a_bad_checksum() -> bytes:
    """The square PNG with the first byte of its header chunk's checksum turned."""
    content = bytearray(png())
    content[29] ^= 0xFF
    return bytes(content)


def png_truncated_in_its_data() -> bytes:
    """The square PNG cut inside the data of its image chunk."""
    content = png()
    at = content.index(b"IDAT")
    return content[: at + 10]


def jpeg_truncated_in_its_data() -> bytes:
    """The square JPEG cut halfway through."""
    return JPEG[: len(JPEG) // 2]


def test_an_image_typst_reads_decodes_of_either_kind() -> None:
    typeset.image_decodes(png(), "png")
    typeset.image_decodes(JPEG, "jpeg")


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (png_with_a_bad_checksum, "png"),
        (png_truncated_in_its_data, "png"),
        (jpeg_truncated_in_its_data, "jpeg"),
    ],
    ids=["checksum", "png", "jpeg"],
)
def test_an_image_typst_refuses_does_not_decode(
    content: Callable[[], bytes], kind: ImageKind
) -> None:
    with pytest.raises(Invalid, match="^the image does not decode: "):
        typeset.image_decodes(content(), kind)


def test_the_page_prints_the_caption_and_the_credit_of_an_image(tmp_path: Path) -> None:
    content = png(4)
    hydrated = picture_of(content, title="The product", credit="Carlos")
    folder = typeset_folder(hydrated, LETTERHEAD, {"shot": content}, tmp_path / "work")
    drawn = document_text(folder, hydrated)
    assert drawn.count("The product") == 1
    assert drawn.count("Carlos") == 1


def test_an_awaiting_image_draws_nothing_and_leaves_no_space(tmp_path: Path) -> None:
    pictured = awaiting_picture()
    plain = hydrated_of(group_of([]), {}, [], {})
    first = typeset_folder(pictured, LETTERHEAD, {}, tmp_path / "pictured")
    second = typeset_folder(plain, LETTERHEAD, {}, tmp_path / "plain")
    assert page_images(first, pictured) == page_images(second, plain)


def page_pixels(page: bytes) -> tuple[int, int, int, list[bytes]]:
    """The width, the height, the channels and the rows a PNG page of 72 pixels an inch holds."""
    assert page[:8] == bytes([137, 80, 78, 71, 13, 10, 26, 10])
    at = 8
    packed = b""
    while at < len(page):
        length = struct.unpack(">I", page[at : at + 4])[0]
        kind = page[at + 4 : at + 8]
        body = page[at + 8 : at + 8 + length]
        at += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
            assert (depth, colour) in ((8, 2), (8, 6)), (depth, colour)
            channels = 3 if colour == 2 else 4
            stride = width * channels
        elif kind == b"IDAT":
            packed += body
        elif kind == b"IEND":
            break
    raw = zlib.decompress(packed)
    rows: list[bytes] = []
    prior = bytearray(stride)
    at = 0
    for _ in range(height):
        filter = raw[at]
        line = bytearray(raw[at + 1 : at + 1 + stride])
        at += 1 + stride
        for index in range(stride):
            left = line[index - channels] if index >= channels else 0
            above = prior[index]
            corner = prior[index - channels] if index >= channels else 0
            if filter == 1:
                line[index] = (line[index] + left) & 0xFF
            elif filter == 2:
                line[index] = (line[index] + above) & 0xFF
            elif filter == 3:
                line[index] = (line[index] + (left + above) // 2) & 0xFF
            elif filter == 4:
                whole = left + above - corner
                da, db, dc = abs(whole - left), abs(whole - above), abs(whole - corner)
                nearest = left if (da <= db and da <= dc) else (above if db <= dc else corner)
                line[index] = (line[index] + nearest) & 0xFF
        rows.append(bytes(line))
        prior = line
    return width, height, channels, rows


def red_boxes(page: bytes) -> list[tuple[float, float, float, float]]:
    """The left, the top, the width and the height in points of each red rectangle a page draws,
    in the order the page holds them."""
    width, height, channels, rows = page_pixels(page)
    boxes: list[tuple[float, float, float, float]] = []
    held: list[float] | None = None
    for y, row in enumerate(rows):
        found = [x for x in range(width) if row[x * channels] > 150 and row[x * channels + 1] < 110]
        if not found:
            if held is not None:
                boxes.append((held[0], held[1], held[2] - held[0] + 1, y - held[1]))
                held = None
            continue
        if held is None:
            held = [min(found), y, max(found)]
        else:
            held[0] = min(held[0], min(found))
            held[2] = max(held[2], max(found))
    if held is not None:
        boxes.append((held[0], held[1], held[2] - held[0] + 1, height - held[1]))
    return boxes


MAXIMUM = 90 / 25.4 * 72


def test_a_jpeg_turned_by_its_exif_stands_upright_in_the_compiled_page(
    tmp_path: Path,
) -> None:
    """A 16 by 8 JPEG whose EXIF turns it is drawn 8 by 16, the size the report records."""
    for at, content, ratio in (
        ("upright", turned(JPEG, 6), 2.0),
        ("flat", JPEG, 0.5),
    ):
        hydrated = picture_of(content, title="", credit="")
        folder = typeset_folder(hydrated, LETTERHEAD, {"shot": content}, tmp_path / at)
        [box] = drawn_boxes(folder, hydrated)
        assert box[3] / box[2] == pytest.approx(ratio, rel=0.02)
        record = hydrated.document.images["shot"]
        assert record.height / record.width == pytest.approx(ratio, rel=0.02)


def drawn_boxes(folder: Path, hydrated: HydratedReport) -> list[tuple[float, float, float, float]]:
    """Every red rectangle the pages of the compiled report draw, in page order."""
    return [box for page in page_images(folder, hydrated) for box in red_boxes(page)]


def test_an_image_too_tall_for_the_page_is_drawn_no_taller_than_ninety_millimetres(
    tmp_path: Path,
) -> None:
    content = sized(1000, 4000)
    hydrated = picture_of(content, title="", credit="")
    folder = typeset_folder(hydrated, LETTERHEAD, {"shot": content}, tmp_path / "work")
    pages = page_images(folder, hydrated)
    drawn = [(at, red_boxes(page)) for at, page in enumerate(pages) if red_boxes(page)]
    [(at, [box])] = drawn
    width, height = page_pixels(pages[at])[:2]
    assert box[3] == pytest.approx(MAXIMUM, abs=2.0)
    assert box[3] / box[2] == pytest.approx(4.0, rel=0.02)
    assert box[1] >= 0 and box[1] + box[3] <= height and box[0] + box[2] <= width


def test_a_landscape_image_takes_the_width_of_its_column(tmp_path: Path) -> None:
    content = sized(4000, 1000)
    hydrated = picture_of(content, title="", credit="")
    folder = typeset_folder(hydrated, LETTERHEAD, {"shot": content}, tmp_path / "work")
    [box] = drawn_boxes(folder, hydrated)
    width = page_pixels(next(page for page in page_images(folder, hydrated) if red_boxes(page)))[0]
    assert box[2] / box[3] == pytest.approx(4.0, rel=0.02)
    assert box[3] < MAXIMUM
    assert box[2] == pytest.approx(width - 2 * box[0], rel=0.02)


def test_the_image_carries_the_words_a_reader_hears(tmp_path: Path) -> None:
    content = png(4)
    hydrated = picture_of(content, title="", credit="")
    folder = typeset_folder(hydrated, LETTERHEAD, {"shot": content}, tmp_path / "work")
    answer = typst.query(
        str(folder / "report.typ"), "image", format="json", **bound(folder, hydrated)
    )
    assert isinstance(answer, str)
    assert [one["alt"] for one in json.loads(answer)] == ["a red square"]


LABELS = 200
LABEL_SIZE = 8.5
LABEL_FONTS = ("Lato", "Liberation Sans")
LABEL_ROOM = [(511.0 - (count - 1) * 14.0) / count - 8.0 for count in range(1, 7)]
SCREEN_STAGES = [
    "Extracción minera",
    "Concentración",
    "Transporte de concentrado",
    "Fundición",
    "Electrorrefinación",
    "Suministro eléctrico",
    "Suministro de agua",
    "Refinería electrolítica",
    "Mina a cielo abierto",
    "Tratamiento de aguas",
    "Ley baja (0,50 % Cu)",
    "Intercambio térmico",
]
LETTERS = string.ascii_letters + string.digits + "áéíóúñçüÁÉÍÓÚÑÇ"


def made_labels(count: int) -> list[str]:
    """Labels of one to four made words, drawn by seed from letters, digits and the marks a Spanish
    name carries."""
    rng = np.random.default_rng(11)
    made = []
    for _ in range(count):
        words = [
            "".join(LETTERS[int(one)] for one in rng.integers(0, len(LETTERS), rng.integers(1, 14)))
            for _ in range(int(rng.integers(1, 5)))
        ]
        made.append(" ".join(words))
    return made


def labels_to_wrap() -> list[tuple[str, float]]:
    """Two hundred labels, the screens' own stages and made ones beside them, each with the room a
    box of one to six columns leaves it."""
    texts = [*SCREEN_STAGES, *STRESS, *made_labels(LABELS - len(SCREEN_STAGES) - len(STRESS))]
    assert len(texts) == LABELS
    return [(text, LABEL_ROOM[index % len(LABEL_ROOM)]) for index, text in enumerate(texts)]


def measured_lines(tmp_path: Path, rows: Sequence[tuple[str, str]]) -> list[float]:
    """What Typst measures each text in each bold face at the label size, in points."""
    folder = tmp_path / "measure"
    folder.mkdir(exist_ok=True)
    body = ",\n".join(
        f"  (text: {json.dumps(text, ensure_ascii=False)}, font: {json.dumps(font)})"
        for text, font in rows
    )
    source = "\n".join(
        [
            "#set page(width: 600pt, height: 1000pt, margin: 0pt)",
            "#for row in (",
            body,
            ") {",
            "  context [",
            "    #metadata((width: measure(text(",
            '      font: row.font, weight: "bold", size: 8.5pt, row.text,',
            "    )).width.pt())) <measured>",
            "  ]",
            "}",
        ]
    )
    (folder / "measure.typ").write_text(source + "\n", encoding="utf-8")
    fonts = typst.Fonts(
        include_system_fonts=False,
        include_embedded_fonts=False,
        font_paths=[str(look_folder(name) / "fonts") for name in ("plain", "technical")],
    )
    answer = typst.query(
        str(folder / "measure.typ"),
        "metadata",
        field="value",
        format="json",
        root=str(folder),
        font_paths=fonts,
    )
    assert isinstance(answer, str)
    return [held["width"] for held in json.loads(answer)]


def test_a_label_label_lines_accepts_fits_its_box_in_both_bold_faces(tmp_path: Path) -> None:
    accepted: list[tuple[list[str], float]] = []
    for text, room in labels_to_wrap():
        lines = label_lines(text, room, LABEL_SIZE)
        if lines is not None:
            accepted.append((lines, room))
    assert len(accepted) >= 100
    rows = [(line, font) for lines, _ in accepted for line in lines for font in LABEL_FONTS]
    widths = measured_lines(tmp_path, rows)
    assert len(widths) == len(rows)
    at = 0
    for lines, room in accepted:
        for line in lines:
            for _ in LABEL_FONTS:
                assert widths[at] <= room + 1e-9, (line, room, widths[at])
                at += 1


BASE_STAGES = {
    "mine": 1.5,
    "electricity": 1.2,
    "concentration": 0.8,
    "water": 0.366684873780768,
    "smelting": 0.3,
    "transport": 0.2,
    "refining": 0.1,
}
BASE_CHANGES = {
    "mine": 0.5723,
    "electricity": 0.4033,
    "concentration": 0.245947,
    "water": 0.002506036522209737,
}


def attribution_report(
    stages: Mapping[str, float],
    changes: Mapping[str, float],
    *,
    show_as: str = "chart",
    language: Language = "es",
    width: str = "full",
    base_label: str = "Caso base: red SEN 2024",
    other_label: str = "Ley baja (0,50 % Cu)",
    digits: int = 4,
) -> HydratedReport:
    base = source("base", label=base_label)
    other = source("other", label=other_label)
    block = AttributionBlock(
        id="why",
        title="De la base al mineral de ley baja",
        base_alias="base",
        other_alias="other",
        method_id=GWP.id,
        by="stage",
        digits=digits,
        show_as=show_as,
        width=width,
    )
    base_total = sum(stages.values())
    base_split = staged(
        base_total,
        [stage_part(name, amount, base_total) for name, amount in stages.items()],
    )
    other_stages = {name: amount + changes.get(name, 0.0) for name, amount in stages.items()}
    other_total = sum(other_stages.values())
    other_split = staged(
        other_total,
        [stage_part(name, amount, other_total) for name, amount in other_stages.items()],
    )
    table = attribution_table(block, base, other, base_split, other_split, GWP, language)
    return hydrated_of(
        group_of([block]), {block.id: table}, [base, other], {GWP.id: GWP}, language=language
    )


def points_report(
    pairs: Sequence[tuple[str, str, float]],
    *,
    base: str = "base",
    bands: Sequence[CaseBand] = (),
    language: Language = "es",
    width: str = "full",
    title: str = "Qué cambia frente al caso base",
    digits: int = 4,
) -> HydratedReport:
    sources = [source(alias, label=label) for alias, label, _value in pairs]
    block = ComparisonBlock(
        id="cases",
        title=title,
        show_as="chart",
        width=width,
        digits=digits,
        aliases=[alias for alias, _label, _value in pairs],
        method_ids=[GWP.id],
        base=base,
        bands=list(bands),
    )
    scores = {alias: {GWP.id: score(value, GWP)} for alias, _label, value in pairs}
    table = comparison_table(
        block, {held.alias: held for held in sources}, scores, {GWP.id: GWP}, language
    )
    return hydrated_of(
        group_of([block]), {block.id: table}, sources, {GWP.id: GWP}, language=language
    )


def distribution_report(
    *,
    language: Language = "es",
    width: str = "full",
    title: str = "Incertidumbre del caso base",
    samples: Sequence[float] | None = None,
    reported: float | None = 4.467,
) -> HydratedReport:
    if samples is None:
        samples = [3.7, 3.9, 4.1, 4.3, 4.4, 4.6, 4.8, 5.0, 5.2, 5.5, 5.9, 6.2]
    ordered = sorted(samples)
    method = GWP.model_copy(update={"unit": "kg CO2 eq"})
    summary = MonteCarloSummary(
        n=len(samples),
        mean=sum(samples) / len(samples),
        median=ordered[len(ordered) // 2],
        median_ci95=(ordered[0], ordered[-1]),
        percentiles=(ordered[0], ordered[-1]),
        rel_se=0.01,
    )
    category = MonteCarloCategory(method_id=method.id, summary=summary, samples=samples)
    run = run_of([category], [method])
    block = SensitivityBlock(
        id="spread",
        title=title,
        alias="mix",
        mode="monte_carlo",
        run_id=run.id,
        draw="distribution",
        digits=4,
        width=width,
        show_as="chart",
    )
    held = source("mix", label="Caso base")
    table = sensitivity_table(block, held, run, language)
    draws = RunDraws(
        categories=(category,),
        reported={} if reported is None else {method.id: reported},
        units={method.id: method.unit},
    )
    return hydrated_of(
        group_of([block]),
        {block.id: table},
        [held],
        {method.id: method},
        language=language,
        draws={block.id: draws},
    )


def chart_report(kind: str, language: Language, width: str = "full") -> HydratedReport:
    if kind == "waterfall":
        if width != "full":
            return attribution_report(
                {"a": 2.0, "b": 2.0},
                {"a": 0.5},
                language=language,
                width=width,
                base_label="Base",
                other_label="Caso",
            )
        return attribution_report(
            BASE_STAGES,
            BASE_CHANGES,
            language=language,
            width=width,
            base_label="Base",
            other_label="Caso",
        )
    if kind == "steps":
        return attribution_report(
            BASE_STAGES, BASE_CHANGES, show_as="table", language=language, width=width
        )
    if kind == "points":
        pairs = [
            ("base", "Caso base: red SEN 2024", 4.467),
            ("high", "Ley baja (0,50 % Cu)", 5.691),
            ("low", "Caso bajo", 4.177),
            ("contract_a", "Contrato A", 3.603),
            ("contract_b", "Contrato B", 3.344),
            ("contract_c", "Contrato C", 3.027),
            ("other_a", "Otro caso A", 4.9),
        ]
        bands = [
            CaseBand(
                title="Contratos eléctricos",
                note="Cambian la atribución contable, no la operación física",
                aliases=["contract_a", "contract_b", "contract_c"],
            ),
            CaseBand(title="Otros", note="Una nota", aliases=["other_a"]),
        ]
        return points_report(pairs, bands=bands, language=language, width=width)
    if kind == "distribution":
        return distribution_report(language=language, width=width)
    raise AssertionError(kind)


CHART_CALLS = {
    "waterfall": "waterfall-of(data, block.drawn.at(0), false, style: chart-style(data))",
    "steps": "steps-of(data, block.drawn.at(0), true, style: chart-style(data))",
    "points": "points-of(data, block.drawn.at(0), true, style: chart-style(data))",
    "distribution": "distribution-of(data, block.drawn.at(0), false, style: chart-style(data))",
}


def chart_figures(chart, report: HydratedReport) -> list[str]:
    words = report.words
    found: list[str] = []
    if chart.form in ("waterfall", "steps"):
        found += [chart.base.printed, chart.other.printed, chart.base_label, chart.other_label]
        for step in chart.steps:
            found += [step.label, step.printed]
            if chart.form == "steps":
                found.append(step.running)
    elif chart.form == "points":
        found += [words.base, words.change]
        for panel in chart.panels:
            found += [tick.printed for tick in panel.scale.ticks]
            for band in panel.bands:
                found += [band.title.upper(), band.note]
                for point in band.points:
                    found += [point.label, point.printed]
                    if point.change != "":
                        found.append(point.change)
    elif chart.form == "distribution":
        found += [words.central, words.median, words.reported]
        for panel in chart.panels:
            found += [tick.printed for tick in panel.counts]
            found += [tick.printed for tick in panel.scale.ticks]
            found += [panel.low.printed, panel.high.printed, panel.median.printed]
            if panel.reported is not None:
                found.append(panel.reported.printed)
            found.append(panel.note)
    return [one for one in found if one != ""]


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("kind", ["waterfall", "steps", "points", "distribution"])
def test_each_chart_typesets_with_no_warning_and_prints_its_figures(
    tmp_path: Path, look: str, language: Language, kind: str
) -> None:
    report = in_look(chart_report(kind, language), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    [chart] = report.blocks[
        "why" if kind in ("waterfall", "steps") else ("cases" if kind == "points" else "spread")
    ].drawn
    text = " ".join(one for one, _page, _size in printed_lines(folder, report))
    for one in chart_figures(chart, report):
        assert one in text, (kind, look, language, one)


@pytest.mark.parametrize("kind", ["waterfall", "steps", "points", "distribution"])
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_no_label_of_a_chart_lies_outside_its_width(
    tmp_path: Path, kind: str, width: float
) -> None:
    report = chart_report(kind, "es", width="full" if width == 511.0 else "half")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    block_id = (
        "why" if kind in ("waterfall", "steps") else ("cases" if kind == "points" else "spread")
    )
    marks = chart_marks(folder, report, block_id, CHART_CALLS[kind], width)
    assert marks
    for mark in marks:
        assert -0.01 <= mark["x"] <= width + 0.01, (kind, width, mark)
    labels = [mark for mark in marks if mark["value"].get("chart_part") in ("label", "label_end")]
    assert labels


@pytest.mark.parametrize("look", ["plain", "editorial", "sheet"])
def test_a_waterfall_of_falls_alone_hatches_its_steps(tmp_path: Path, look: str) -> None:
    changes = {"mine": -0.2, "electricity": -0.1, "concentration": -0.05}
    report = in_look(attribution_report(BASE_STAGES, changes, language="es"), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    [chart] = report.blocks["why"].drawn
    assert chart.form == "waterfall"
    assert all(not step.rises for step in chart.steps)
    svg = chart_svg(folder, report, "why", CHART_CALLS["waterfall"])
    assert "<pattern" in svg


def test_a_waterfall_of_a_single_step_compiles(tmp_path: Path) -> None:
    stages = {"mine": 1.0, "smelting": 3.0}
    report = in_look(attribution_report(stages, {"mine": 0.5}, language="es"), "editorial")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    [chart] = report.blocks["why"].drawn
    assert chart.form == "waterfall" and len(chart.steps) == 1
    text = " ".join(one for one, _page, _size in printed_lines(folder, report))
    for one in chart_figures(chart, report):
        assert one in text


def long_label(index: int) -> str:
    prefix = f"caso {index:02d} "
    return prefix + "x" * (100 - len(prefix))


def test_thirty_cases_of_long_labels_take_several_pages_each_with_axis_and_base(
    tmp_path: Path,
) -> None:
    pairs = [(f"case_{index}", long_label(index), 2.0 + index * 0.137) for index in range(30)]
    pairs[5] = ("case_05", long_label(5), 4.467)
    report = in_look(
        points_report(
            pairs,
            base="case_05",
            language="es",
            title="Comparación de casos",
            digits=5,
        ),
        "editorial",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    [chart] = report.blocks["cases"].drawn
    points = [point for band in chart.panels[0].bands for point in band.points]
    base = next(point for point in points if point.base)
    ticks = {tick.printed for tick in chart.panels[0].scale.ticks}
    lines = printed_lines(folder, report)
    values = {point.printed for point in points}
    pages = sorted({page for text, page, _size in lines if text in values})
    assert len(pages) >= 2
    for page in pages:
        on_page = [
            text.replace("\u200b", "") for text, held_page, _size in lines if held_page == page
        ]
        assert on_page.count(base.label) == 1, (page, base.label)
        assert any(text in ticks for text in on_page), page
        assert report.words.change in on_page, page


def test_thirty_steps_of_long_labels_take_several_pages_each_with_heading_and_base(
    tmp_path: Path,
) -> None:
    stages = {long_label(index): 2.0 + index * 0.01 for index in range(30)}
    changes = {long_label(index): 0.005 for index in range(30)}
    report = in_look(
        attribution_report(stages, changes, show_as="table", language="es"), "editorial"
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    [chart] = report.blocks["why"].drawn
    assert chart.form == "steps" and len(chart.steps) == 30
    lines = printed_lines(folder, report)
    values = {step.running for step in chart.steps}
    pages = sorted({page for text, page, _size in lines if text == chart.other.printed})
    assert pages
    chart_pages = sorted({page for text, page, _size in lines if text in values} | set(pages))
    assert len(chart_pages) >= 2
    for page in chart_pages:
        on_page = [text for text, held_page, _size in lines if held_page == page]
        assert on_page.count(chart.base_label) == 1, (page, chart.base_label)
        assert report.words.variation in on_page, page


A4_HEIGHT = 297 * 72 / 25.4
BOTTOM_MARGINS = {
    "briefing": 76.0,
    "declaration": 22 * 72 / 25.4,
    "editorial": 90.0,
    "plain": 25 * 72 / 25.4,
    "sheet": 76.0,
    "technical": 20 * 72 / 25.4,
}


def named_case(index: int) -> str:
    words = (
        "transporte",
        "consolidado",
        "de",
        "materias",
        "primas",
        "y",
        "suministro",
        "local",
        "a",
        "planta",
    )
    held = f"caso {index:02d}"
    for word in words:
        if len(held) + 1 + len(word) <= 68:
            held += " " + word
    return held


def two_half_points_reports() -> HydratedReport:
    first_pairs = [("a_0", named_case(0), 4.467)] + [
        (f"a_{index}", named_case(index), 4.0 + index * 0.1) for index in range(1, 12)
    ]
    second_pairs = [("b_0", named_case(20), 4.467), ("b_1", named_case(21), 5.0)]
    first_block = ComparisonBlock(
        id="cases",
        title="Casos largos",
        show_as="chart",
        width="half",
        digits=4,
        aliases=[alias for alias, _label, _value in first_pairs],
        method_ids=[GWP.id],
        base="a_0",
    )
    second_block = ComparisonBlock(
        id="beside",
        title="Al lado",
        show_as="chart",
        width="half",
        digits=4,
        aliases=[alias for alias, _label, _value in second_pairs],
        method_ids=[GWP.id],
        base="b_0",
    )
    sources = [source(alias, label=label) for alias, label, _value in first_pairs + second_pairs]
    scores = {
        alias: {GWP.id: score(value, GWP)} for alias, _label, value in first_pairs + second_pairs
    }
    methods = {GWP.id: GWP}
    held_sources = {one.alias: one for one in sources}
    blocks = {
        first_block.id: comparison_table(first_block, held_sources, scores, methods, "es"),
        second_block.id: comparison_table(second_block, held_sources, scores, methods, "es"),
    }
    return hydrated_of(
        group_of([first_block, second_block]), blocks, sources, methods, language="es"
    )


def report_chart_marks(folder: Path, report: HydratedReport) -> list[dict]:
    source = folder / "report.typ"
    appended = (
        "#context [#metadata(query(metadata)"
        '.filter(item => type(item.value) == dictionary and "chart_part" in item.value)'
        ".map(item => (value: item.value, page: item.location().page(),"
        " x: item.location().position().x.pt(),"
        " y: item.location().position().y.pt()))) <chart-positions>]\n"
    )
    source.write_text(source.read_text(encoding="utf-8") + appended, encoding="utf-8")
    [found] = queried(folder, report, "<chart-positions>", "value")
    return found


@pytest.mark.parametrize("look", held_looks())
def test_twelve_long_named_cases_at_half_width_stay_above_the_bottom_margin(
    tmp_path: Path, look: str
) -> None:
    report = in_look(two_half_points_reports(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    keys = {f"a_{index}" for index in range(12)}
    ends = {
        (mark["value"]["chart_key"], mark["value"]["chart_part"]): mark
        for mark in marks
        if mark["value"].get("chart_key") in keys
        and mark["value"].get("chart_part") in ("label_end", "value_end")
    }
    expected = {(key, part) for key in keys for part in ("label_end", "value_end")}
    assert set(ends) == expected
    bottom = A4_HEIGHT - BOTTOM_MARGINS[look]
    for (key, part), mark in ends.items():
        assert mark["y"] < bottom, (look, key, part, mark)


def after_prose(words: int, chart: HydratedReport, look: str) -> HydratedReport:
    body = "Start " + "copper " * words
    narrative_block = NarrativeBlock(id="read", title="", body=body)
    narrative = prose("read", "Read").model_copy(
        update={"runs": [TextRun(text=body)], "parts": [TextPart(text=body)]}
    )
    groups = [
        NamedGroup(
            id="g",
            title="Findings",
            blocks=[narrative_block, *chart.document.groups[0].blocks],
        )
    ]
    blocks = {"read": narrative, **chart.blocks}
    return in_look(hydrated_of(groups, blocks, chart.sources, {GWP.id: GWP}, language="es"), look)


@pytest.mark.parametrize("look", held_looks())
def test_a_seven_case_chart_at_a_page_s_foot_moves_whole_to_the_next_page(
    tmp_path: Path, look: str
) -> None:
    labels = [f"caso{index} " + "i" * 125 for index in range(7)]
    pairs = [("base", "Caso base", 4.467)] + [
        (f"k{index}", label, 4.0 + index * 0.1) for index, label in enumerate(labels)
    ]
    chart = points_report(pairs, base="base", language="es", title="Siete casos")
    words = {
        "briefing": 500,
        "declaration": 430,
        "editorial": 500,
        "plain": 500,
        "sheet": 500,
        "technical": 570,
    }[look]
    report = after_prose(words, chart, look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    keys = {f"k{index}" for index in range(7)}
    found = [
        (mark["value"]["chart_key"], mark["page"])
        for mark in marks
        if mark["value"].get("chart_key") in keys
        and mark["value"].get("chart_part") in ("label_end", "value_end")
    ]
    assert len(found) == 14
    pages = {page for _key, page in found}
    assert len(pages) == 1
    lines = printed_lines(folder, report)
    prose_pages = {page for text, page, _size in lines if text == "Start"}
    assert pages.isdisjoint(prose_pages)


def sixty_bars_report(*, credit: bool, width: str = "full") -> HydratedReport:
    values = [float(60 - index) * (-1 if credit and index % 3 == 2 else 1) for index in range(60)]
    total = sum(values)
    block = ContributionBlock(
        id="parts",
        title="Procesos",
        alias="mix",
        method_id=GWP.id,
        by="stage",
        show_as="chart",
        width=width,
        digits=3,
    )
    held = source("mix")
    table = contribution_table(
        block,
        held,
        staged(
            total,
            [
                stage_part(f"Proceso {index:02d}", value, total)
                for index, value in enumerate(values)
            ],
        ),
        GWP,
        "es",
    )
    return hydrated_of(group_of([block]), {block.id: table}, [held], {GWP.id: GWP}, language="es")


def distribution_panels_report(count: int, width: str = "full") -> HydratedReport:
    methods = list(INDICATORS[:count])
    samples = [3.7, 3.9, 4.1, 4.3, 4.4, 4.6, 4.8, 5.0, 5.2, 5.5, 5.9, 6.2]
    categories = [
        MonteCarloCategory(
            method_id=method.id,
            summary=MonteCarloSummary(
                n=12,
                mean=4.8,
                median=4.8,
                median_ci95=(3.7, 6.2),
                percentiles=(3.7, 6.2),
                rel_se=0.01,
            ),
            samples=samples,
        )
        for method in methods
    ]
    run = run_of(categories, methods)
    block = SensitivityBlock(
        id="spread",
        title="Incertidumbre",
        alias="mix",
        mode="monte_carlo",
        run_id=run.id,
        draw="distribution",
        digits=4,
        show_as="chart",
        width=width,
    )
    held = source("mix", label="Caso base")
    table = sensitivity_table(block, held, run, "es")
    return hydrated_of(
        group_of([block]),
        {block.id: table},
        [held],
        {method.id: method for method in methods},
        language="es",
        draws={
            block.id: RunDraws(
                categories=tuple(categories),
                reported={method.id: 4.4 for method in methods},
                units={method.id: method.unit for method in methods},
            )
        },
    )


def copied_methods(count: int) -> list[Method]:
    template = INDICATORS[0]
    names = [
        f"{index} Ecotoxicidad del agua dulce, compuestos orgánicos persistentes"
        for index in range(count)
    ]
    return [
        Method.of(
            (template.tuple[0], template.tuple[1], f"category {index}", name),
            template.unit,
            direction=None,
            caveat=None,
        )
        for index, name in enumerate(names)
    ]


def twenty_eight_intervals_report() -> HydratedReport:
    methods = copied_methods(28)
    samples = [3.7, 3.9, 4.1, 4.3, 4.4, 4.6, 4.8, 5.0, 5.2, 5.5, 5.9, 6.2]
    categories = [
        MonteCarloCategory(
            method_id=method.id,
            summary=MonteCarloSummary(
                n=12,
                mean=4.8,
                median=4.8,
                median_ci95=(3.7, 6.2),
                percentiles=(3.7, 6.2),
                rel_se=0.01,
            ),
            samples=samples,
        )
        for method in methods
    ]
    run = run_of(categories, methods)
    block = SensitivityBlock(
        id="spread",
        title="Incertidumbre",
        alias="mix",
        mode="monte_carlo",
        run_id=run.id,
        draw="interval",
        digits=4,
        show_as="chart",
        width="half",
    )
    held = source("mix", label="Caso base")
    table = sensitivity_table(block, held, run, "es")
    return hydrated_of(
        group_of([block]),
        {block.id: table},
        [held],
        {method.id: method for method in methods},
        language="es",
        draws={
            block.id: RunDraws(
                categories=tuple(categories),
                reported={method.id: 4.4 for method in methods},
                units={method.id: method.unit for method in methods},
            )
        },
    )


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("credit", [False, True])
def test_sixty_bars_stay_above_the_bottom_margin_and_break_by_rows(
    tmp_path: Path, look: str, credit: bool
) -> None:
    report = in_look(sixty_bars_report(credit=credit), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks["parts"].drawn
    [panel] = chart.panels
    if look == "briefing" and not credit:
        assert chart.ring is not None
        compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
            format="svg"
        )
        pages = compiled if isinstance(compiled, list) else [compiled]
        ring_pages = [
            index
            for index, page in enumerate(pages, start=1)
            if ring_slice_paths(page.decode("utf-8"))
        ]
        assert len(ring_pages) == 1
        assert len(ring_slice_paths(pages[ring_pages[0] - 1].decode("utf-8"))) == len(panel.bars)
        styles = text_styles(folder, report)
        bottom = A4_HEIGHT - BOTTOM_MARGINS[look]
        labels = {bar.label for bar in panel.bars}
        for one in styles:
            if one["text"] in labels:
                assert float(one["y"]) < bottom, one
        label_pages = {int(one["page"]) for one in styles if one["text"] in labels}
        assert len(label_pages) > 1
        assert min(label_pages) == ring_pages[0]
        return
    marks = report_chart_marks(folder, report)
    assert marks
    bottom = A4_HEIGHT - BOTTOM_MARGINS[look]
    for mark in marks:
        assert mark["y"] < bottom, (look, credit, mark)
    expected = {
        (bar.key, part)
        for bar in panel.bars
        for part in (
            "row_top",
            "row_bot",
            "bar",
            "bar_end",
            "figure_start",
            "figure_end",
            "plot_left",
            "plot_right",
        )
    }
    found = {
        (mark["value"]["chart_key"], mark["value"]["chart_part"])
        for mark in marks
        if "chart_key" in mark["value"]
    }
    assert expected <= found
    if credit:
        zeros = {
            (mark["value"]["chart_key"], mark["value"]["chart_part"]): mark
            for mark in marks
            if mark["value"].get("chart_part") in ("zero", "zero_end")
        }
        assert len(zeros) == 2 * len(panel.bars)
        for first, second in zip(panel.bars, panel.bars[1:], strict=False):
            end = zeros[(first.key, "zero_end")]
            start = zeros[(second.key, "zero")]
            if end["page"] == start["page"]:
                assert abs(end["y"] - start["y"]) <= 0.1, (look, first.key, second.key)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("count", [6, 8])
def test_six_and_eight_distribution_panels_stay_above_the_bottom_margin(
    tmp_path: Path, look: str, count: int
) -> None:
    report = in_look(distribution_panels_report(count), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    assert marks
    bottom = A4_HEIGHT - BOTTOM_MARGINS[look]
    for mark in marks:
        assert mark["y"] < bottom, (look, count, mark)
    parts = [mark["value"].get("chart_part") for mark in marks]
    assert parts.count("plot_left") == count
    assert parts.count("block_bottom") == count


@pytest.mark.parametrize("look", held_looks())
def test_twenty_eight_intervals_at_half_width_stay_above_the_bottom_margin(
    tmp_path: Path, look: str
) -> None:
    report = in_look(twenty_eight_intervals_report(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    assert marks
    bottom = A4_HEIGHT - BOTTOM_MARGINS[look]
    for mark in marks:
        assert mark["y"] < bottom, (look, mark)
    [chart] = report.blocks["spread"].drawn
    for row in chart.rows:
        found = {
            mark["value"].get("chart_part")
            for mark in marks
            if mark["value"].get("chart_key") == row.key
        }
        assert {
            "interval_plot_left",
            "interval_plot_right",
            "interval_low",
            "interval_mid",
            "interval_high",
            "figure_start",
        } <= found


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("kind", ["points", "steps"])
def test_a_68_letter_name_takes_at_most_three_lines_at_half_width(
    tmp_path: Path, look: str, kind: str
) -> None:
    name = named_case(0)
    assert len(name) == 68
    if kind == "points":
        report = in_look(two_half_points_reports(), look)
        block_id = "cases"
        key = "a_1"
    else:
        report = attribution_report(
            {name: 2.0, "otra": 1.0}, {name: 0.5}, show_as="table", language="es", width="half"
        )
        report = in_look(report, look)
        block_id = "why"
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    [chart] = report.blocks[block_id].drawn
    if kind == "steps":
        key = next(step.key for step in chart.steps if step.label == name)
        marks = chart_marks(folder, report, block_id, CHART_CALLS["steps"], 247)
    else:
        marks = report_chart_marks(folder, report)
    by_part = {
        mark["value"]["chart_part"]: mark
        for mark in marks
        if mark["value"].get("chart_key") == key
        and mark["value"].get("chart_part") in ("label", "label_end")
    }
    assert by_part["label_end"]["y"] - by_part["label"]["y"] <= 40.0


@pytest.mark.parametrize("look", held_looks())
def test_a_narrow_point_stands_at_its_fraction_of_the_row_width(tmp_path: Path, look: str) -> None:
    report = in_look(two_half_points_reports(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    [panel] = report.blocks["cases"].drawn[0].panels
    point = next(one for one in panel.bands[0].points if one.key == "a_1")
    assert point.at is not None
    by_part = {
        mark["value"]["chart_part"]: mark
        for mark in marks
        if mark["value"].get("chart_key") == "a_1"
        and mark["value"].get("chart_part") in ("plot_left", "plot_right", "point")
    }
    left = by_part["plot_left"]["x"]
    right = by_part["plot_right"]["x"]
    assert by_part["point"]["x"] == pytest.approx(left + point.at * (right - left), abs=0.1)


@pytest.mark.parametrize("look", held_looks())
def test_narrow_axis_ticks_stand_over_their_guide_lines(tmp_path: Path, look: str) -> None:
    report = in_look(two_half_points_reports(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    [left] = [
        mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "plot_left"
        and mark["value"].get("chart_key") == "a_1"
    ]
    [right] = [
        mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "plot_right"
        and mark["value"].get("chart_key") == "a_1"
    ]
    ticks = {
        mark["value"]["chart_tick"]: mark["x"] + mark["value"]["chart_width"] / 2
        for mark in marks
        if mark["value"].get("chart_part") == "tick" and left - 20 <= mark["x"] <= right + 20
    }
    grids = {
        mark["value"]["chart_tick"]: mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "grid_top" and mark["value"].get("chart_key") == "a_1"
    }
    assert set(ticks) == set(grids)
    for tick, x in ticks.items():
        assert x == pytest.approx(grids[tick], abs=0.1), tick


@pytest.mark.parametrize("look", held_looks())
def test_a_full_width_point_keeps_its_columns(tmp_path: Path, look: str) -> None:
    report = in_look(
        points_report(
            [
                ("base", "Caso base", 4.467),
                ("high", "Ley baja", 5.691),
                ("low", "Caso bajo", 4.177),
            ],
            base="base",
            language="es",
            width="full",
        ),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    point = next(
        mark
        for mark in marks
        if mark["value"].get("chart_part") == "point" and mark["value"].get("chart_key") == "high"
    )
    plot = {
        mark["value"]["chart_part"]: mark["x"]
        for mark in marks
        if mark["value"].get("chart_key") == "high"
        and mark["value"].get("chart_part") in ("plot_left", "plot_right")
    }
    [panel] = report.blocks["cases"].drawn[0].panels
    held = next(one for one in panel.bands[0].points if one.key == "high")
    assert held.at is not None
    width = plot["plot_right"] - plot["plot_left"]
    assert point["x"] == pytest.approx(plot["plot_left"] + held.at * width, abs=0.1)
    assert width < 400.0


@pytest.mark.parametrize("look", held_looks())
def test_a_point_line_is_drawn_only_where_its_change_is_printed(tmp_path: Path, look: str) -> None:
    base = source("base", label="Base", unit="kg", counted=["A1-A3", "D"], apart=[])
    same = source("same", label="Same", unit="kg", counted=["A1-A3", "D"], apart=[])
    fewer = source("fewer", label="Fewer", unit="kg", counted=["A1-A3"], apart=["D"])
    sources = {"base": base, "same": same, "fewer": fewer}
    block = ComparisonBlock(
        id="cases",
        show_as="chart",
        aliases=["base", "same", "fewer"],
        method_ids=[GWP.id],
        base="base",
    )
    amounts = {"base": 2.0, "same": 3.0, "fewer": 4.0}
    table = comparison_table(
        block,
        sources,
        {alias: {GWP.id: score(value, GWP)} for alias, value in amounts.items()},
        {GWP.id: GWP},
        "en",
    )
    report = in_look(
        hydrated_of(group_of([block]), {block.id: table}, list(sources.values()), {GWP.id: GWP}),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    lines = {
        mark["value"]["chart_key"]
        for mark in marks
        if mark["value"].get("chart_part") == "point_line"
    }
    assert lines == {"same"}


def long_stages_report(width: str) -> HydratedReport:
    stages = {named_case(index): 2.0 + index * 0.1 for index in range(12)}
    changes = {named_case(index): 0.05 for index in range(12)}
    return attribution_report(stages, changes, show_as="table", language="es", width=width)


def tiny_stages_report(width: str) -> HydratedReport:
    stages = {f"Etapa {index}": 1e-6 * 10 * (index + 1) for index in range(8)}
    changes = {name: 1e-6 * (1.234567 + index * 0.1) for index, name in enumerate(stages)}
    return attribution_report(
        stages, changes, show_as="chart", language="es", width=width, digits=6
    )


def forty_cases_report(width: str) -> HydratedReport:
    pairs = [("base", "Caso base", 4.467)] + [
        (f"k{index}", f"Caso {index}", 4.0 + index * 0.1) for index in range(39)
    ]
    return points_report(pairs, base="base", language="es", width=width)


AWKWARD = {
    "sixty bars": lambda width: sixty_bars_report(credit=False, width=width),
    "twelve long stages": long_stages_report,
    "eight tiny stages": tiny_stages_report,
    "forty cases": forty_cases_report,
    "eight distributions": lambda width: distribution_panels_report(8, width=width),
}

A4_WIDTH = 210 * 72 / 25.4
PAGE_MARGINS = {
    "briefing": (34.0, 84.0, 34.0, 76.0),
    "declaration": (22 * 72 / 25.4, 22 * 72 / 25.4, 22 * 72 / 25.4, 22 * 72 / 25.4),
    "editorial": (35.0, 76.0, 35.0, 90.0),
    "plain": (25 * 72 / 25.4, 25 * 72 / 25.4, 25 * 72 / 25.4, 25 * 72 / 25.4),
    "sheet": (40.0, 88.0, 40.0, 76.0),
    "technical": (20 * 72 / 25.4, 20 * 72 / 25.4, 20 * 72 / 25.4, 20 * 72 / 25.4),
}


def report_svg_shapes(folder: Path, report: HydratedReport) -> dict[int, list]:
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    return {index: drawn_shapes(page.decode("utf-8")) for index, page in enumerate(pages, 1)}


def pale(fill: str) -> bool:
    if fill in ("none", "#ffffff", "#fdfcf7") or fill.startswith("url("):
        return True
    if len(fill) == 7 and fill.startswith("#"):
        red, green, blue = (int(fill[index : index + 2], 16) for index in (1, 3, 5))
        return (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255 > 0.78
    return False


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("name", list(AWKWARD))
@pytest.mark.parametrize("width", ["full", "half"])
def test_awkward_reports_keep_labels_and_figures_on_their_page_body(
    tmp_path: Path, look: str, name: str, width: str
) -> None:
    report = in_look(AWKWARD[name](width), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = report_chart_marks(folder, report)
    left_margin, top_margin, right_margin, bottom_margin = PAGE_MARGINS[look]
    for mark in marks:
        part = mark["value"].get("chart_part", "")
        if not (
            "label" in part
            or "figure" in part
            or part
            in (
                "value_start",
                "value_end",
                "change_start",
                "change_end",
                "running_start",
                "running_end",
                "share_start",
                "tick",
                "count_tick",
            )
        ):
            continue
        assert left_margin - 0.2 <= mark["x"] <= A4_WIDTH - right_margin + 0.2, (
            look,
            name,
            width,
            mark,
        )
        assert top_margin - 0.2 <= mark["y"] <= A4_HEIGHT - bottom_margin + 0.2, (
            look,
            name,
            width,
            mark,
        )
    shapes = report_svg_shapes(folder, report)
    mark_pages = {mark["page"] for mark in marks}
    for page, drawn in shapes.items():
        if page not in mark_pages:
            continue
        boxes = [
            (shape.left, shape.top, shape.right, shape.bottom)
            for shape in drawn
            if not pale(shape.fill)
            and shape.right - shape.left > 0.05
            and shape.bottom - shape.top > 0.05
            and shape.left >= left_margin - 0.2
            and shape.top >= top_margin - 0.2
            and shape.right <= A4_WIDTH - right_margin + 0.2
            and shape.bottom <= A4_HEIGHT - bottom_margin + 0.2
        ]
        for index, first in enumerate(boxes):
            for second in boxes[index + 1 :]:
                overlap_x = min(first[2], second[2]) - max(first[0], second[0])
                overlap_y = min(first[3], second[3]) - max(first[1], second[1])
                assert overlap_x <= 0.05 or overlap_y <= 0.05, (
                    look,
                    name,
                    width,
                    page,
                    first,
                    second,
                )


def two_method_points_report(language: Language = "es") -> HydratedReport:
    methods = [INDICATORS[0], INDICATORS[1]]
    aliases = ["base", "other"]
    sources = [source(alias, label=alias) for alias in aliases]
    block = ComparisonBlock(
        id="cases",
        title="Dos métodos",
        show_as="chart",
        digits=4,
        aliases=aliases,
        method_ids=[method.id for method in methods],
        base="base",
    )
    scores = {
        alias: {
            method.id: score(3.0 + index + position, method)
            for position, method in enumerate(methods)
        }
        for index, alias in enumerate(aliases)
    }
    table = comparison_table(
        block,
        {held.alias: held for held in sources},
        scores,
        {method.id: method for method in methods},
        language,
    )
    return hydrated_of(
        group_of([block]),
        {block.id: table},
        sources,
        {method.id: method for method in methods},
        language=language,
    )


@pytest.mark.parametrize("look", held_looks())
def test_a_comparison_of_two_methods_typesets_in_every_look(tmp_path: Path, look: str) -> None:
    report = in_look(two_method_points_report(), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    [chart] = report.blocks["cases"].drawn
    assert len(chart.panels) == 2
    text = " ".join(one for one, _page, _size in printed_lines(folder, report))
    for panel in chart.panels:
        assert panel.heading in text


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0])
def test_row_charts_keep_their_lines_tint_and_labels_inside_their_columns(
    tmp_path: Path, look: str, width: float
) -> None:
    mode = "full" if width == 511.0 else "half"
    long_word = "x" * 140
    points = in_look(
        points_report(
            [
                ("base", "Caso base", 4.467),
                ("other", "Otro caso", 5.691),
                ("longword", long_word, 4.177),
            ],
            language="es",
            width=mode,
        ),
        look,
    )
    points_folder = typeset_folder(points, LETTERHEAD, {}, tmp_path / "points")
    marks = chart_marks(points_folder, points, "cases", CHART_CALLS["points"], width)
    grid_by_x: dict[float, dict[str, list[float]]] = {}
    filled_rows: dict[int, dict[str, list[tuple[int, float]]]] = {}
    for mark in marks:
        value = mark["value"]
        part = value.get("chart_part")
        if part in ("grid_top", "grid_bottom"):
            at = round(mark["x"], 1)
            grid_by_x.setdefault(at, {"grid_top": [], "grid_bottom": []})[part].append(mark["y"])
        if part in ("cell", "cell_end") and value.get("chart_filled"):
            row = filled_rows.setdefault(value["chart_row"], {"cell": [], "cell_end": []})
            row[part].append((value["chart_column"], mark["x"]))
    assert grid_by_x and filled_rows
    for kinds in grid_by_x.values():
        bottoms = sorted(kinds["grid_bottom"])
        tops = sorted(kinds["grid_top"])
        assert len(bottoms) == len(tops) >= 2
        for bottom, top in zip(bottoms[:-1], tops[1:], strict=True):
            assert bottom == pytest.approx(top, abs=0.05)
    for row in filled_rows.values():
        ends = sorted(row["cell_end"])
        starts = sorted(row["cell"])
        assert len(ends) == len(starts) > 1
        for (_col, end), (_next, start) in zip(ends[:-1], starts[1:], strict=True):
            assert end == pytest.approx(start, abs=0.02)
    column_end = max(
        mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "cell_end" and mark["value"].get("chart_column") == 0
    )
    [label_end] = [
        mark
        for mark in marks
        if mark["value"].get("chart_part") == "label_end"
        and mark["value"].get("chart_key") == "longword"
    ]
    assert label_end["x"] <= column_end + 0.01

    steps = in_look(
        attribution_report(
            BASE_STAGES,
            BASE_CHANGES,
            show_as="table",
            language="es",
            width=mode,
            base_label=long_word,
        ),
        look,
    )
    steps_folder = typeset_folder(steps, LETTERHEAD, {}, tmp_path / "steps")
    steps_marks = chart_marks(steps_folder, steps, "why", CHART_CALLS["steps"], width)
    running: list[tuple[str, float, float]] = []
    step_filled: dict[int, dict[str, list[tuple[int, float]]]] = {}
    for mark in steps_marks:
        value = mark["value"]
        part = value.get("chart_part")
        if part in ("run_top", "run_bottom"):
            running.append((part, mark["x"], mark["y"]))
        if part in ("cell", "cell_end") and value.get("chart_filled"):
            row = step_filled.setdefault(value["chart_row"], {"cell": [], "cell_end": []})
            row[part].append((value["chart_column"], mark["x"]))
    bottoms = [(x, y) for part, x, y in running if part == "run_bottom"]
    tops = [(x, y) for part, x, y in running if part == "run_top"]
    assert bottoms and tops
    for bottom_x, bottom_y in bottoms:
        assert any(
            abs(bottom_x - top_x) < 0.05 and abs(bottom_y - top_y) < 0.05 for top_x, top_y in tops
        )
    assert step_filled
    for row in step_filled.values():
        ends = sorted(row["cell_end"])
        starts = sorted(row["cell"])
        assert len(ends) == len(starts) > 1
        for (_col, end), (_next, start) in zip(ends[:-1], starts[1:], strict=True):
            assert end == pytest.approx(start, abs=0.02)
    step_column_end = max(
        mark["x"]
        for mark in steps_marks
        if mark["value"].get("chart_part") == "cell_end" and mark["value"].get("chart_column") == 0
    )
    [step_label_end] = [
        mark
        for mark in steps_marks
        if mark["value"].get("chart_part") == "label_end"
        and mark["value"].get("chart_key") == "base"
    ]
    assert step_label_end["x"] <= step_column_end + 0.01


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0])
def test_row_chart_marks_labels_and_figures_share_each_row_s_middle(
    tmp_path: Path, look: str, width: float
) -> None:
    mode = "full" if width == 511.0 else "half"
    points = in_look(
        points_report(
            [
                ("base", "Caso base", 4.467),
                ("other", "Otro caso", 5.691),
                ("third", "Tercer caso", 4.177),
            ],
            language="es",
            width=mode,
        ),
        look,
    )
    points_folder = typeset_folder(points, LETTERHEAD, {}, tmp_path / "points")
    marks = chart_marks(points_folder, points, "cases", CHART_CALLS["points"], width)
    cells: dict[int, dict[int, float]] = {}
    point_ys: list[float] = []
    for mark in marks:
        value = mark["value"]
        part = value.get("chart_part")
        if part == "cell_middle":
            cells.setdefault(value["chart_row"], {})[value["chart_column"]] = mark["y"]
        elif part == "point":
            point_ys.append(mark["y"])
    assert cells and point_ys
    for point_y in point_ys:
        matching = [row for row in cells.values() if abs(row[0] - point_y) <= 1.0]
        assert matching
        row = matching[0]
        assert row[2] == pytest.approx(row[0], abs=1.0)
        assert row[3] == pytest.approx(row[0], abs=1.0)

    steps = in_look(
        attribution_report(BASE_STAGES, BASE_CHANGES, show_as="table", language="es", width=mode),
        look,
    )
    steps_folder = typeset_folder(steps, LETTERHEAD, {}, tmp_path / "steps")
    steps_marks = chart_marks(steps_folder, steps, "why", CHART_CALLS["steps"], width)
    step_cells: dict[int, dict[int, float]] = {}
    step_marks: list[tuple[str, dict]] = []
    for mark in steps_marks:
        value = mark["value"]
        part = value.get("chart_part")
        if part == "cell_middle":
            step_cells.setdefault(value["chart_row"], {})[value["chart_column"]] = mark["y"]
        elif part in ("base_mark", "other_mark", "step_start", "step_end", "step_zero"):
            step_marks.append((part, mark))
    assert step_cells and step_marks
    for _part, mark in step_marks:
        matching = [row for row in step_cells.values() if abs(row[0] - mark["y"]) <= 1.0]
        assert matching
        row = matching[0]
        assert row[2] == pytest.approx(row[0], abs=1.0)
        assert row[3] == pytest.approx(row[0], abs=1.0)
    by_key: dict[str, dict[str, dict]] = {}
    for mark in steps_marks:
        value = mark["value"]
        part = value.get("chart_part")
        if part in ("run_start_mid", "run_end_mid"):
            by_key.setdefault(value["chart_key"], {})[part] = mark
    assert by_key
    for key, held in by_key.items():
        if "run_start_mid" in held:
            starts = [
                mark
                for mark in steps_marks
                if mark["value"].get("chart_part") == "step_start"
                and mark["value"].get("chart_key") == key
            ]
            if starts:
                assert held["run_start_mid"]["y"] == pytest.approx(starts[0]["y"], abs=1.0)
                assert held["run_start_mid"]["x"] == pytest.approx(starts[0]["x"], abs=0.5)
        if "run_end_mid" in held:
            ends = [
                mark
                for mark in steps_marks
                if mark["value"].get("chart_part") == "step_end"
                and mark["value"].get("chart_key") == key
            ]
            if ends:
                assert held["run_end_mid"]["y"] == pytest.approx(ends[0]["y"], abs=1.0)
                assert held["run_end_mid"]["x"] == pytest.approx(ends[0]["x"], abs=0.5)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0])
def test_a_band_title_row_crosses_no_line_of_the_plot(
    tmp_path: Path, look: str, width: float
) -> None:
    mode = "full" if width == 511.0 else "half"
    points = in_look(
        points_report(
            [
                ("base", "Caso base", 4.467),
                ("other", "Otro caso", 5.691),
                ("third", "Tercer caso", 4.177),
            ],
            bands=[CaseBand(title="Contratos", note="Una nota", aliases=["other", "third"])],
            language="es",
            width=mode,
        ),
        look,
    )
    folder = typeset_folder(points, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, points, "cases", CHART_CALLS["points"], width)
    columns: dict[int, set[int]] = {}
    middles: dict[int, float] = {}
    line_ys: list[float] = []
    for mark in marks:
        value = mark["value"]
        part = value.get("chart_part")
        if part == "cell":
            columns.setdefault(value["chart_row"], set()).add(value["chart_column"])
        elif part == "cell_middle" and value["chart_column"] == 0:
            middles[value["chart_row"]] = mark["y"]
        elif part in ("grid_top", "grid_bottom", "base_top", "base_bottom"):
            line_ys.append(mark["y"])
    [band_row] = [row for row, held in columns.items() if held == {0}]
    band_middle = middles[band_row]
    assert all(abs(y - band_middle) > 1.0 for y in line_ys)
    below_bottoms = [
        mark["y"]
        for mark in marks
        if mark["value"].get("chart_part") == "grid_bottom" and mark["y"] > band_middle
    ]
    below_tops = [
        mark["y"]
        for mark in marks
        if mark["value"].get("chart_part") == "grid_top" and mark["y"] > band_middle
    ]
    assert below_bottoms and below_tops
    assert any(abs(bottom - top) < 0.05 for bottom in below_bottoms for top in below_tops)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_columns_of_figures_stand_ten_points_apart(tmp_path: Path, look: str, width: float) -> None:
    mode = "full" if width == 511.0 else "half"
    points = in_look(
        points_report(
            [("base", "Caso base", 4.467), ("other", "Otro caso", 5.691)],
            language="es",
            width=mode,
        ),
        look,
    )
    folder = typeset_folder(points, LETTERHEAD, {}, tmp_path / "points")
    marks = chart_marks(folder, points, "cases", CHART_CALLS["points"], width)
    value_end = next(
        mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "value_end"
        and mark["value"].get("chart_key") == "other"
    )
    change_start = next(
        mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "change_start"
        and mark["value"].get("chart_key") == "other"
    )
    assert change_start - value_end == pytest.approx(10.0, abs=0.05)

    steps = in_look(
        attribution_report(
            {"mine": 1_000_000.0, "smelting": 1_000_000.0},
            {"mine": 0.5},
            show_as="table",
            language="es",
            width=mode,
            digits=6,
        ),
        look,
    )
    steps_folder = typeset_folder(steps, LETTERHEAD, {}, tmp_path / "steps")
    step_marks = chart_marks(steps_folder, steps, "why", CHART_CALLS["steps"], width)
    change_end = next(
        mark["x"]
        for mark in step_marks
        if mark["value"].get("chart_part") == "change_end"
        and mark["value"].get("chart_key") == "mine"
    )
    running_start = next(
        mark["x"]
        for mark in step_marks
        if mark["value"].get("chart_part") == "running_start"
        and mark["value"].get("chart_key") == "mine"
    )
    assert running_start - change_end == pytest.approx(10.0, abs=0.05)

    bars = in_look(of_a_positive_chart(), look)
    bars_folder = typeset_folder(bars, LETTERHEAD, {}, tmp_path / "bars")
    bar_marks = chart_marks(bars_folder, bars, "parts", "bars-of(data, block, false)", width)
    figure_end = next(
        mark["x"] for mark in bar_marks if mark["value"].get("chart_part") == "figure_end"
    )
    share_start = next(
        mark["x"] for mark in bar_marks if mark["value"].get("chart_part") == "share_start"
    )
    assert share_start - figure_end == pytest.approx(10.0, abs=0.05)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_a_waterfall_connector_starts_and_ends_outside_every_step_box(
    tmp_path: Path, look: str, width: float
) -> None:
    mode = "full" if width == 511.0 else "half"
    report = in_look(chart_report("waterfall", "es", width=mode), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "why", CHART_CALLS["waterfall"], width)
    boxes = [
        (
            mark["x"],
            mark["y"],
            mark["x"] + mark["value"]["chart_width"],
            mark["y"] + mark["value"]["chart_height"],
        )
        for mark in marks
        if mark["value"].get("chart_part") == "step"
    ]
    ends = [
        mark
        for mark in marks
        if mark["value"].get("chart_part") in ("connector_start", "connector_end")
    ]
    assert boxes and ends
    for end in ends:
        for left, top, right, bottom in boxes:
            inside = left + 0.05 < end["x"] < right - 0.05 and top + 0.05 < end["y"] < bottom - 0.05
            assert not inside, (end, (left, top, right, bottom))


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_waterfall_labels_centre_under_their_columns_with_spaced_lines(
    tmp_path: Path, look: str, width: float
) -> None:
    mode = "full" if width == 511.0 else "half"
    if width == 511.0:
        report = attribution_report(
            BASE_STAGES,
            BASE_CHANGES,
            language="es",
            width=mode,
            base_label="Caso base: red SEN 2024",
            other_label="Ley baja (0,50 % Cu)",
        )
    else:
        report = attribution_report(
            {"a": 2.0, "b": 2.0},
            {"a": 0.5},
            language="es",
            width=mode,
            base_label="Caso base: red SEN 2024",
            other_label="Ley baja (0,50 % Cu)",
        )
    report = in_look(report, look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "why", CHART_CALLS["waterfall"], width)
    labels = {
        mark["value"]["chart_key"]: mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "label_middle"
    }
    steps = {
        mark["value"]["chart_key"]: mark["x"]
        for mark in marks
        if mark["value"].get("chart_part") == "step_middle"
    }
    assert labels and steps
    for key, x in steps.items():
        assert labels[key] == pytest.approx(x, abs=1.0)
    lines: dict[str, dict[int, float]] = {}
    for mark in marks:
        value = mark["value"]
        if value.get("chart_part") == "label_line":
            lines.setdefault(value["chart_key"], {})[value["chart_line"]] = mark["y"]
    spaced = False
    for held in lines.values():
        ordered = [held[index] for index in sorted(held)]
        if len(ordered) < 2:
            continue
        spaced = True
        for first, second in zip(ordered, ordered[1:], strict=False):
            assert second - first >= 5.5
    assert spaced


DISTRIBUTION_CASES = (
    ("one bin", [4.2] * 6, 4.9),
    ("no reported", None, None),
    ("reported median", [4.0, 4.2, 4.4, 4.6, 4.8], 4.4),
    ("far reported", None, 10.0),
)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
@pytest.mark.parametrize(("name", "samples", "reported"), DISTRIBUTION_CASES)
def test_every_distribution_label_stays_inside_its_block(
    tmp_path: Path,
    look: str,
    width: float,
    name: str,
    samples: Sequence[float] | None,
    reported: float | None,
) -> None:
    mode = "full" if width == 511.0 else "half"
    report = in_look(
        distribution_report(language="es", width=mode, samples=samples, reported=reported),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "spread", CHART_CALLS["distribution"], width)
    [bottom] = [mark["y"] for mark in marks if mark["value"].get("chart_part") == "block_bottom"]
    labels = [
        mark
        for mark in marks
        if mark["value"].get("chart_part") in ("label", "label_end", "tick", "count_tick")
    ]
    assert labels
    for mark in labels:
        assert -0.01 <= mark["x"] <= width + 0.01, (name, look, width, mark)
        assert -0.01 <= mark["y"] <= bottom + 0.01, (name, look, width, mark)
    keys = {
        mark["value"].get("chart_key")
        for mark in marks
        if mark["value"].get("chart_part") == "label"
    }
    if name == "one bin":
        assert "band" in keys and not ({"low", "high", "central"} & keys)
    if name == "no reported":
        assert "reported" not in keys
        assert not any(mark["value"].get("chart_part") == "reported" for mark in marks)
    if name in ("reported median", "far reported"):
        label_ys = {
            mark["value"]["chart_key"]: mark["y"]
            for mark in marks
            if mark["value"].get("chart_part") == "label"
        }
        assert {"median", "reported"} <= set(label_ys)
        if name == "reported median":
            assert label_ys["reported"] < label_ys["median"]
            reported_bottom = next(
                mark["y"]
                for mark in marks
                if mark["value"].get("chart_part") == "label_bottom"
                and mark["value"].get("chart_key") == "reported"
            )
            assert label_ys["median"] > reported_bottom
            assert label_ys["median"] - reported_bottom == pytest.approx(3.0, abs=0.1)
        else:
            assert label_ys["reported"] == pytest.approx(label_ys["median"], abs=0.05)


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
def test_distribution_places_its_labels_lines_bins_and_axis(
    tmp_path: Path, look: str, width: float
) -> None:
    mode = "full" if width == 511.0 else "half"
    report = in_look(distribution_report(language="es", width=mode), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "spread", CHART_CALLS["distribution"], width)
    by_part: dict[str, list[dict]] = {}
    for mark in marks:
        by_part.setdefault(mark["value"].get("chart_part"), []).append(mark)
    band_bottom = by_part["band_label_bottom"][0]["y"]
    band_line = by_part["band_low"][0]["y"]
    assert band_line - band_bottom == pytest.approx(3.0, abs=0.05)
    label_ys = {
        mark["value"]["chart_key"]: mark["y"]
        for mark in by_part["label"]
        if mark["value"].get("chart_key") in ("median", "reported")
    }
    assert label_ys
    assert min(label_ys.values()) - band_line == pytest.approx(4.0, abs=0.05)
    label_bottoms = [
        mark["y"]
        for mark in by_part["label_bottom"]
        if mark["value"].get("chart_key") in ("median", "reported")
    ]
    plot_top = by_part["plot_left"][0]["y"]
    plot_bottom = by_part["plot_bottom"][0]["y"]
    assert plot_top - max(label_bottoms) == pytest.approx(3.0, abs=0.05)
    assert by_part["median_bottom"][0]["y"] == pytest.approx(plot_bottom, abs=0.05)
    assert by_part["reported_bottom"][0]["y"] == pytest.approx(plot_bottom, abs=0.05)
    tick_rows = sorted({round(mark["y"], 2) for mark in by_part["tick"]})
    assert 1 <= len(tick_rows) <= 2
    axis_height = by_part["block_bottom"][0]["y"] - plot_bottom
    assert axis_height == pytest.approx(16.0 if len(tick_rows) == 1 else 26.0, abs=0.05)
    for bin_mark in by_part["bin"]:
        value = bin_mark["value"]
        if value["chart_bin_width"] > 3.0:
            assert value["chart_bin_width"] - value["chart_width"] == pytest.approx(0.6, abs=0.01)
        else:
            assert value["chart_width"] == pytest.approx(value["chart_bin_width"], abs=0.01)


def test_editorial_draws_a_named_chart_s_title_above_it_in_serif(tmp_path: Path) -> None:
    report = in_look(attribution_report(BASE_STAGES, BASE_CHANGES, language="es"), "editorial")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    title = report.blocks["why"].title
    captions_text = " ".join(captions(folder, report))
    assert "FIGURA 1.1" in captions_text and title in captions_text
    positions = editorial_positions(folder, report)
    sizes_folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "sizes")
    sizes = [
        size for text, _page, size in printed_lines(sizes_folder, report) if text.strip() == title
    ]
    assert sizes and sizes[0] == pytest.approx(20.0, abs=0.1)
    base_label = next(key for key in positions if key.startswith("Caso base: red SEN"))
    assert positions[title][1] < positions[base_label][1]


def filled_editorial(words: int, chart: HydratedReport) -> HydratedReport:
    body = "Start " + "copper " * words
    narrative_block = NarrativeBlock(id="read", title="", body=body)
    narrative = prose("read", "Read").model_copy(
        update={"runs": [TextRun(text=body)], "parts": [TextPart(text=body)]}
    )
    groups = [
        NamedGroup(
            id="g",
            title="Findings",
            blocks=[narrative_block, *chart.document.groups[0].blocks],
        )
    ]
    blocks = {"read": narrative, **chart.blocks}
    return in_look(
        hydrated_of(groups, blocks, chart.sources, {GWP.id: GWP}, language="es"),
        "editorial",
    )


@pytest.mark.parametrize("case", ["waterfall", "small points", "thirty cases"])
def test_editorial_keeps_a_named_chart_s_title_on_its_first_page(tmp_path: Path, case: str) -> None:
    if case == "waterfall":
        chart = chart_report("waterfall", "es")
        block_id = "why"
    elif case == "small points":
        chart = in_look(
            points_report(
                [
                    ("base", "Caso A", 4.467),
                    ("b", "Caso B", 5.691),
                    ("c", "Caso C", 4.177),
                ],
                language="es",
            ),
            "editorial",
        )
        block_id = "cases"
    else:
        chart = in_look(
            points_report(
                [(f"k{index}", f"Caso {index}", 2.0 + index * 0.13) for index in range(30)],
                base="k0",
                language="es",
            ),
            "editorial",
        )
        block_id = "cases"
    report = filled_editorial(500, chart)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = printed_lines(folder, report)
    title = report.blocks[block_id].title
    [title_page] = [page for text, page, _size in lines if text.strip() == title]
    [drawn_chart] = report.blocks[block_id].drawn
    if drawn_chart.form == "waterfall":
        first_mark = drawn_chart.base.printed
    else:
        first_mark = drawn_chart.panels[0].bands[0].points[0].printed
    pages = sorted({page for text, page, _size in lines if text.strip() == first_mark})
    assert pages and title_page == pages[0]


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", [511.0, 247.0])
@pytest.mark.parametrize("kind", ["steps", "thirty cases"])
def test_a_breaking_chart_s_last_row_keeps_the_first_row_s_plot_edges(
    tmp_path: Path, look: str, width: float, kind: str
) -> None:
    mode = "full" if width == 511.0 else "half"
    if kind == "steps":
        stages = {f"Etapa {index:02d}": 1.0 + index * 0.01 for index in range(30)}
        changes = {f"Etapa {index:02d}": 0.005 for index in range(30)}
        report = in_look(
            attribution_report(stages, changes, show_as="table", language="es", width=mode),
            look,
        )
        block_id = "why"
        first_key = "base"
        last_key = "other"
        call = CHART_CALLS["steps"]
    else:
        report = in_look(
            points_report(
                [(f"k{index}", f"Caso {index}", 2.0 + index * 0.13) for index in range(30)],
                base="k0",
                language="es",
                width=mode,
            ),
            look,
        )
        block_id = "cases"
        first_key = "k0"
        last_key = "k29"
        call = CHART_CALLS["points"]
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, block_id, call, width)
    assert all(-0.01 <= mark["x"] <= width + 0.01 for mark in marks), kind
    edges: dict[tuple[str, str], float] = {}
    for mark in marks:
        value = mark["value"]
        part = value.get("chart_part")
        if part in ("plot_left", "plot_right") and value.get("chart_key") in (
            first_key,
            last_key,
        ):
            edges[(value["chart_key"], part)] = mark["x"]
    for part in ("plot_left", "plot_right"):
        assert edges[(first_key, part)] == pytest.approx(edges[(last_key, part)], abs=0.5)


def plot_of(marks: list[dict]) -> tuple[float, float, dict[int, float]]:
    left = next(mark["x"] for mark in marks if mark["value"].get("chart_part") == "plot_left")
    right = max(mark["x"] for mark in marks if mark["value"].get("chart_part") == "plot_right")
    rows = {
        mark["value"]["chart_row"]: mark["y"]
        for mark in marks
        if mark["value"].get("chart_part") == "cell_middle"
        and mark["value"].get("chart_column") == 0
    }
    return left, right, rows


@pytest.mark.parametrize("look", ["editorial", "plain"])
def test_points_shapes_stand_at_their_values_rows_and_line(tmp_path: Path, look: str) -> None:
    report = in_look(chart_report("points", "es"), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "cases", CHART_CALLS["points"], 511)
    left, right, rows = plot_of(marks)
    shapes = drawn_shapes(chart_svg(folder, report, "cases", CHART_CALLS["points"], 511))
    markers = [
        shape
        for shape in shapes
        if 4 <= shape.right - shape.left <= 8 and 4 <= shape.bottom - shape.top <= 8
    ]
    [panel] = report.blocks["cases"].drawn[0].panels
    base_x = left + panel.base_at * (right - left)
    signatures = set()
    for band in panel.bands:
        for point in band.points:
            if point.at is None:
                continue
            expected = left + point.at * (right - left)
            marker = min(markers, key=lambda shape: abs(shape.middle[0] - expected))
            assert marker.middle[0] == pytest.approx(expected, abs=0.6)
            assert any(abs(marker.middle[1] - y) <= 0.6 for y in rows.values())
            if not point.base:
                low, high = sorted((base_x, expected))
                lines = [
                    shape
                    for shape in shapes
                    if abs(shape.top - shape.bottom) < 0.1
                    and abs(shape.top - marker.middle[1]) <= 0.6
                    and abs(shape.left - low) <= 0.6
                    and abs(shape.right - high) <= 0.6
                    and shape.corners == 2
                ]
                assert lines, point.key
        chosen = next(
            (point for point in band.points if not point.base and point.at is not None), None
        )
        if chosen is not None and chosen.at is not None:
            expected = left + chosen.at * (right - left)
            marker = min(markers, key=lambda shape: abs(shape.middle[0] - expected))
            signatures.add((marker.fill, marker.corners))
    assert len(signatures) >= 3

    def line_groups(x: float, dashed: bool) -> list[tuple[float, float]]:
        pieces = sorted(
            (shape.top, shape.bottom)
            for shape in shapes
            if abs(shape.left - shape.right) < 0.1
            and shape.bottom > shape.top
            and abs(shape.middle[0] - x) <= 0.6
            and shape.dashed is dashed
        )
        assert pieces
        merged = [[pieces[0][0], pieces[0][1]]]
        for top, bottom in pieces[1:]:
            if top <= merged[-1][1] + 1.0:
                merged[-1][1] = max(merged[-1][1], bottom)
            else:
                merged.append([top, bottom])
        return [(top, bottom) for top, bottom in merged]

    assert len(line_groups(base_x, True)) == len(panel.bands)
    for tick in panel.scale.ticks:
        tick_x = left + tick.at * (right - left)
        assert len(line_groups(tick_x, False)) == len(panel.bands)


@pytest.mark.parametrize("look", ["editorial", "plain"])
def test_steps_shapes_span_bars_hatch_falls_and_run_whole_lines(tmp_path: Path, look: str) -> None:
    report = in_look(
        attribution_report(
            {"a": 3.0, "b": 2.0, "c": 1.0},
            {"a": 0.5, "b": -0.2},
            show_as="table",
            language="es",
        ),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "why", CHART_CALLS["steps"], 511)
    left, right, rows = plot_of(marks)
    shapes = drawn_shapes(chart_svg(folder, report, "why", CHART_CALLS["steps"], 511))
    [chart] = report.blocks["why"].drawn
    row_ids = sorted(rows)
    base_y, other_y = rows[row_ids[1]], rows[row_ids[-1]]
    rise_fill = None
    for index, step in enumerate(chart.steps):
        row_y = rows[row_ids[2 + index]]
        start_x = left + step.start * (right - left)
        end_x = left + step.end * (right - left)
        if step.start == step.end:
            circles = [
                shape
                for shape in shapes
                if 3 <= shape.right - shape.left <= 6
                and 3 <= shape.bottom - shape.top <= 6
                and abs(shape.middle[0] - start_x) <= 0.6
                and abs(shape.middle[1] - row_y) <= 0.6
                and shape.stroke != "none"
                and shape.fill not in ("none", rise_fill)
            ]
            assert circles, step.key
        else:
            first = min(start_x, end_x)
            span = max(abs(end_x - start_x), 0.5)
            bars = [
                shape
                for shape in shapes
                if abs(shape.left - first) <= 0.6
                and abs(shape.right - (first + span)) <= 0.6
                and abs(shape.middle[1] - row_y) <= 0.6
                and 4 <= shape.bottom - shape.top <= 8
            ]
            assert bars, step.key
            bar = bars[0]
            if step.rises:
                rise_fill = bar.fill
                assert not bar.fill.startswith("url(")
            else:
                assert bar.fill.startswith("url(")
    pieces = sorted(
        (shape.top, shape.bottom)
        for shape in shapes
        if shape.dashed and abs(shape.left - shape.right) < 0.1 and shape.bottom > shape.top
    )
    assert pieces and pieces[0][0] <= base_y + 1.0
    covered = base_y
    for top, bottom in pieces:
        assert top <= covered + 1.0
        covered = max(covered, bottom)
    assert covered >= other_y - 1.0


@pytest.mark.parametrize("look", ["editorial", "plain"])
def test_waterfall_boxes_span_totals_columns_and_hatch_falls(tmp_path: Path, look: str) -> None:
    report = in_look(
        attribution_report(BASE_STAGES, {"mine": 0.5, "electricity": -0.2}, language="es"),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = drawn_shapes(chart_svg(folder, report, "why", CHART_CALLS["waterfall"], 511))
    markers = sorted(
        (
            shape
            for shape in shapes
            if 4 <= shape.right - shape.left <= 8
            and 4 <= shape.bottom - shape.top <= 8
            and shape.fill not in ("none", "#ffffff", "#fdfcf7")
        ),
        key=lambda shape: shape.left,
    )
    assert len(markers) == 2
    base_marker, other_marker = markers
    [chart] = report.blocks["why"].drawn
    slope = (base_marker.middle[1] - other_marker.middle[1]) / (chart.base.at - chart.other.at)
    intercept = base_marker.middle[1] - slope * chart.base.at
    boxes = sorted(
        (
            shape
            for shape in shapes
            if shape.right - shape.left > 10
            and shape.bottom > shape.top
            and shape.fill not in ("none", "#ffffff", "#fdfcf7")
        ),
        key=lambda shape: shape.left,
    )
    assert len(boxes) == len(chart.steps)
    columns = len(chart.steps) + 2
    column = 511.0 / columns
    box_width = column * 0.62
    assert all(box.right - box.left == pytest.approx(box_width, abs=0.6) for box in boxes)
    for index, (step, box) in enumerate(zip(chart.steps, boxes, strict=True)):
        col = index + 1
        expected_left = (col + 0.5) * column - box_width / 2
        assert box.right - box.left > column / 2
        assert box.right - box.left < column
        assert box.middle[0] == pytest.approx((col + 0.5) * column, abs=0.6)
        assert box.left == pytest.approx(expected_left, abs=0.6)
        assert box.right == pytest.approx(expected_left + box_width, abs=0.6)
        start_y = intercept + slope * step.start
        end_y = intercept + slope * step.end
        assert box.top == pytest.approx(min(start_y, end_y), abs=0.6)
        assert box.bottom == pytest.approx(max(start_y, end_y), abs=0.6)
        if step.rises:
            assert not box.fill.startswith("url(")
        else:
            assert box.fill.startswith("url(")


@pytest.mark.parametrize("look", ["editorial", "plain"])
@pytest.mark.parametrize("kind", ["points", "steps"])
def test_base_row_tint_pieces_meet_across_the_block(tmp_path: Path, look: str, kind: str) -> None:
    report = in_look(chart_report(kind, "es"), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    block_id = "cases" if kind == "points" else "why"
    shapes = drawn_shapes(chart_svg(folder, report, block_id, CHART_CALLS[kind], 511))
    tint = [
        shape
        for shape in shapes
        if shape.corners == 4
        and shape.right - shape.left > 20
        and shape.bottom - shape.top > 5
        and shape.fill not in ("none", "#ffffff", "#fdfcf7")
    ]
    rows: dict[tuple[float, float], list] = {}
    for shape in tint:
        rows.setdefault((round(shape.top, 1), round(shape.bottom, 1)), []).append(shape)
    assert rows
    for pieces in rows.values():
        ordered = sorted(pieces, key=lambda shape: shape.left)
        assert ordered[0].left == pytest.approx(0.0, abs=0.1)
        assert ordered[-1].right == pytest.approx(511.0, abs=0.1)
        for earlier, later in zip(ordered, ordered[1:], strict=False):
            assert earlier.right == pytest.approx(later.left, abs=0.1)


@pytest.mark.parametrize("look", ["editorial", "plain"])
def test_distribution_bins_lines_and_axis_in_shapes(tmp_path: Path, look: str) -> None:
    report = in_look(chart_report("distribution", "es"), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    marks = chart_marks(folder, report, "spread", CHART_CALLS["distribution"], 511)
    plot_left = next(mark for mark in marks if mark["value"].get("chart_part") == "plot_left")
    plot_right = max(mark["x"] for mark in marks if mark["value"].get("chart_part") == "plot_right")
    plot_bottom = next(
        mark["y"] for mark in marks if mark["value"].get("chart_part") == "plot_bottom"
    )
    left, top = plot_left["x"], plot_left["y"]
    width, height = plot_right - left, plot_bottom - top
    shapes = drawn_shapes(chart_svg(folder, report, "spread", CHART_CALLS["distribution"], 511))
    bin_shapes = [
        (index, shape)
        for index, shape in enumerate(shapes)
        if shape.corners == 4
        and shape.right - shape.left > 1
        and shape.bottom > shape.top
        and shape.fill not in ("none", "#ffffff", "#fdfcf7")
        and shape.left > 1
        and shape.top > 1
    ]
    [panel] = report.blocks["spread"].drawn[0].panels
    expected_bins = [one for one in panel.bins if one[2] > 0]
    assert len(bin_shapes) == len(expected_bins)
    ordered = sorted(bin_shapes, key=lambda pair: pair[1].left)
    last_bin_index = max(index for index, _shape in ordered)
    for (start, end, fraction), (_index, shape) in zip(expected_bins, ordered, strict=True):
        expected_left = left + start * width
        expected_right = left + end * width
        assert shape.left == pytest.approx(expected_left, abs=0.61)
        assert shape.right == pytest.approx(expected_right, abs=0.61)
        assert shape.bottom == pytest.approx(plot_bottom, abs=0.6)
        assert shape.top == pytest.approx(plot_bottom - fraction * height, abs=0.6)
    median_x = left + panel.median.at * width
    median_lines = [
        (index, shape)
        for index, shape in enumerate(shapes)
        if abs(shape.left - shape.right) < 0.1
        and abs(shape.middle[0] - median_x) <= 0.6
        and abs(shape.top - top) <= 0.6
        and abs(shape.bottom - plot_bottom) <= 0.6
        and not shape.dashed
        and shape.stroke not in ("none", "#ffffff", "#fdfcf7", "#c8cdc2", "#d7d7d7")
    ]
    assert median_lines and median_lines[0][0] > last_bin_index
    assert panel.reported is not None
    reported_x = left + panel.reported.at * width
    reported_lines = [
        (index, shape)
        for index, shape in enumerate(shapes)
        if abs(shape.left - shape.right) < 0.1
        and abs(shape.middle[0] - reported_x) <= 0.6
        and abs(shape.top - top) <= 0.6
        and abs(shape.bottom - plot_bottom) <= 0.6
        and shape.dashed
    ]
    assert reported_lines and reported_lines[0][0] > last_bin_index


@pytest.mark.parametrize("look", ["editorial", "plain"])
def test_row_rules_grow_for_a_three_line_label(tmp_path: Path, look: str) -> None:
    report = in_look(
        points_report(
            [
                ("base", "Base", 4.467),
                (
                    "long",
                    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu",
                    5.691,
                ),
            ],
            base="base",
            language="es",
        ),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = drawn_shapes(chart_svg(folder, report, "cases", CHART_CALLS["points"], 511))
    levels: dict[float, list] = {}
    for shape in shapes:
        if (
            abs(shape.top - shape.bottom) < 0.05
            and shape.right - shape.left > 5
            and shape.stroke != "none"
        ):
            levels.setdefault(round(shape.top, 2), []).append(shape)
    rules = sorted(y for y, pieces in levels.items() if len(pieces) >= 2)
    assert len(rules) >= 3
    heights = [later - earlier for earlier, later in zip(rules, rules[1:], strict=False)]
    assert heights[-1] > heights[0] + 8.0


@pytest.mark.parametrize("look", ["editorial", "plain"])
def test_a_140_letter_word_takes_zero_width_spaces(tmp_path: Path, look: str) -> None:
    word = "x" * 140
    report = in_look(
        points_report([("base", "Base", 4.467), ("long", word, 5.691)], base="base", language="es"),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    call = (
        "points-row-cells(data, block.drawn.at(0).panels.at(0), "
        "block.drawn.at(0).panels.at(0).bands.at(0), "
        "block.drawn.at(0).panels.at(0).bands.at(0).points.at(1), "
        "chart-style(data), 120pt).at(0)"
    )
    texts = cell_texts(folder, report, "cases", call)
    rendered = [text for text in texts if text.replace("\u200b", "") == word]
    assert rendered
    assert all(piece == "x" for piece in rendered[0].split("\u200b"))
    assert len(rendered[0]) >= len(word) + len(word) - 1


def two_charts_report(specs: Sequence[tuple[str, str, float]]) -> HydratedReport:
    base = source("base", label="Base")
    other = source("other", label="Low")
    base_total = 4.0
    base_split = staged(
        base_total,
        [stage_part("mine", 2.0, base_total), stage_part("use", 2.0, base_total)],
    )
    blocks = []
    tables: dict[str, HydratedTable] = {}
    for block_id, width, change in specs:
        other_total = base_total + change
        other_split = staged(
            other_total,
            [
                stage_part("mine", 2.0 + change, other_total),
                stage_part("use", 2.0, other_total),
            ],
        )
        block = AttributionBlock(
            id=block_id,
            title="Chart " + block_id,
            base_alias="base",
            other_alias="other",
            method_id=GWP.id,
            by="stage",
            digits=4,
            show_as="chart",
            width=width,
        )
        blocks.append(block)
        tables[block_id] = attribution_table(block, base, other, base_split, other_split, GWP, "es")
    return in_look(
        hydrated_of(group_of(blocks), tables, [base, other], {GWP.id: GWP}, language="es"),
        "editorial",
    )


def test_sticky_title_of_a_breaking_chart_stays_with_its_first_two_rows(
    tmp_path: Path,
) -> None:
    chart = in_look(
        points_report(
            [(f"k{index}", f"Caso {index}", 2.0 + index * 0.13) for index in range(30)],
            base="k0",
            language="es",
        ),
        "editorial",
    )
    report = filled_editorial(540, chart)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = printed_lines(folder, report)
    title = report.blocks["cases"].title
    [title_page] = [page for text, page, _size in lines if text.strip() == title]
    for label in ("Caso 1", "Caso 2"):
        pages = [page for text, page, _size in lines if text.strip() == label]
        assert pages and pages[0] == title_page, label


def test_eighteen_points_stand_between_a_footnote_and_the_next_chart_s_line(
    tmp_path: Path,
) -> None:
    report = two_charts_report([("why", "full", 0.5), ("why2", "full", 0.8)])
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    positions = editorial_positions(folder, report)
    footnote = next(key for key in positions if key.startswith("Total 0,5000"))
    line = positions["FIGURA 1.2"][1]
    assert line - positions[footnote][1] == pytest.approx(33.15775, abs=0.5)


def test_eighteen_points_stand_over_a_pair_of_half_width_charts(tmp_path: Path) -> None:
    report = two_charts_report([("why", "full", 0.5), ("why2", "half", 0.8), ("why3", "half", 0.9)])
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    positions = editorial_positions(folder, report)
    footnote = next(key for key in positions if key.startswith("Total 0,5000"))
    line = positions["FIGURA 1.2"][1]
    assert line - positions[footnote][1] == pytest.approx(33.15775, abs=0.5)


def test_ten_points_follow_a_section_s_heading(tmp_path: Path) -> None:
    report = two_charts_report([("why", "full", 0.5), ("why2", "full", 0.8)])
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    positions = editorial_positions(folder, report)
    assert positions["FIGURA 1.1"][1] - positions["1 Findings"][1] == pytest.approx(15.784, abs=0.5)


@pytest.mark.parametrize("look", held_looks())
def test_a_citing_title_prints_in_each_look_and_never_shows_braces(
    tmp_path: Path, look: str
) -> None:
    for resolved in (True, False):
        hydrated = in_look(citing_hydrated(resolved), look)
        folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / f"work-{resolved}")
        pdf, warnings = typst.compile_with_warnings(
            str(folder / "report.typ"), **bound(folder, hydrated)
        )
        assert warnings == [] and pdf.startswith(b"%PDF-")
        text = document_text(folder, hydrated)
        assert "{{" not in text
        drawn_captions = captions(folder, hydrated)
        assert not any("{{" in caption for caption in drawn_captions)
        if resolved:
            assert any("Where the footprint goes 12.5" in caption for caption in drawn_captions)
        else:
            assert any("m_gwp by source" in caption for caption in drawn_captions)


def test_the_editorial_head_over_a_chart_prints_the_citing_title(tmp_path: Path) -> None:
    hydrated = in_look(citing_hydrated(), "editorial")
    folder = typeset_folder(hydrated, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert any("Where the footprint goes 12.5" in caption for caption in captions(folder, hydrated))
    assert "{{" not in document_text(folder, hydrated)


def placed_lines(folder: Path, report: HydratedReport) -> list[tuple[str, int, float]]:
    """Text, page and baseline position as laid out by Typst."""
    source = folder / "report.typ"
    source.write_text(
        '#show regex(".+"): it => {\n'
        "  box(width: 0pt, height: 0pt, context {\n"
        "    metadata((it.text, here().page(), here().position().y.pt()))\n"
        "  }); it\n"
        "}\n" + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return [
        (entry[0], entry[1], entry[2])
        for entry in queried(folder, report, "metadata", "value")
        if isinstance(entry, list) and len(entry) == 3
    ]


@pytest.mark.parametrize("look", held_looks())
def test_a_band_of_forty_five_repeats_its_title_and_note_on_every_page_it_touches(
    tmp_path: Path, look: str
) -> None:
    free = 31
    pairs = [("base", "Caso base", 4.467)] + [
        (f"k{index}", f"Libre{index}" if index < free else f"Contrato{index}", 4.0 + index * 0.02)
        for index in range(free + 45)
    ]
    band = CaseBand(
        title="Electricos",
        note="Cambian la atribución",
        aliases=[f"k{index}" for index in range(free, free + 45)],
    )
    report = in_look(points_report(pairs, bands=[band], language="es"), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = placed_lines(folder, report)
    cases = [(page, y) for text, page, y in lines if text.startswith("Contrato")]
    pages = sorted({page for page, _y in cases})
    assert len(pages) > 1
    for page in pages:
        titles = [y for text, held, y in lines if held == page and text == "ELECTRICOS"]
        notes = [y for text, held, y in lines if held == page and text == "Cambian la atribución"]
        on_page = [y for held, y in cases if held == page]
        assert len(titles) == 1 and len(notes) == 1
        assert titles[0] < min(on_page) and notes[0] < min(on_page)
        assert titles[0] < max(on_page)


def styled_lines(folder: Path, hydrated: HydratedReport) -> list[dict[str, object]]:
    """Text, page, position, size and height of every text the report lays out."""
    source = folder / "report.typ"
    source.write_text(
        '#show regex(".+"): it => {\n'
        "  box(width: 0pt, height: 0pt, context {\n"
        "    metadata((text: it.text, page: here().page(), y: here().position().y.pt(), "
        "size: text.size.pt(), height: measure(it).height.pt()))\n"
        "  }); it\n"
        "}\n" + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return [
        one
        for one in queried(folder, hydrated, "metadata", "value")
        if isinstance(one, dict) and "text" in one
    ]


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("three_lines", [False, True])
def test_label_lines_stand_at_least_their_size_apart_inside_their_box(
    tmp_path: Path, look: str, three_lines: bool
) -> None:
    report = in_look(of_a_three_line_label() if three_lines else of_a_separate_graph(), look)
    held = report.blocks["model"]
    assert held.form == "graph" and held.graph is not None and held.layout is not None
    stage = next(
        stage for stage in held.layout.roomy.stages if stage.key == "water" and len(stage.lines) > 1
    )
    node = next(node for node in held.graph.nodes if node.key == "water")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = styled_lines(folder, report)
    found = [
        next(one for one in lines if one["text"] == text and one["page"] == report_page)
        for text in stage.lines
        for report_page in [next(one["page"] for one in lines if one["text"] == text)]
    ]
    for first, second in zip(found, found[1:], strict=False):
        assert second["y"] - first["y"] >= first["size"] - 0.01
        assert first["y"] + first["height"] <= second["y"] + 0.01
    figure = next(one for one in lines if one["text"] == node.printed)
    assert found[-1]["y"] + found[-1]["height"] <= figure["y"] + 0.01
    assert figure["y"] + figure["height"] - found[0]["y"] <= stage.height + 0.01


HEADLINE_FOOT_ROWS = {
    "briefing": 50,
    "plain": 44,
    "technical": 46,
    "declaration": 45,
    "editorial": 90,
    "sheet": 62,
}
HEADLINE_STRANDED_ROWS = {
    "briefing": 49,
    "plain": 41,
    "technical": 45,
    "declaration": 44,
    "editorial": 89,
    "sheet": 61,
}


def report_beneath_headline(rows: int) -> HydratedReport:
    """A report with a table of these rows before a headline naming a stage reported separately."""
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="table"
    )
    table = contribution_table(block, source("base"), by_process([1.0] * rows), GWP, "en")
    headline = of_a_headline_with_a_stage_reported_separately()
    held_headline = headline.document.groups[0].blocks[0]
    return hydrated_of(
        group_of([block, held_headline]),
        {"parts": table, "result": headline.blocks["result"]},
        headline.sources,
        {GWP.id: GWP},
    )


@pytest.mark.parametrize("look", held_looks())
def test_a_headline_at_the_page_foot_moves_whole_to_the_next_page(
    tmp_path: Path, look: str
) -> None:
    report = in_look(report_beneath_headline(HEADLINE_FOOT_ROWS[look]), look)
    held = report.blocks["result"]
    assert held.form == "headline"
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = styled_lines(folder, report)
    wanted = [
        text for text in (held.printed, held.per, held.separate, held.case, held.method) if text
    ]
    found = [next(one for one in lines if one["text"] == text) for text in wanted]
    assert len({one["page"] for one in found}) == 1


def report_with_stray_headline_footnote(rows: int, width: str) -> HydratedReport:
    """A report whose last headline's body fits the page and whose footnote alone does not."""
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="process", show_as="table"
    )
    table = contribution_table(block, source("base"), by_process([1.0] * rows), GWP, "en")
    headline = of_a_headline_with_a_stage_reported_separately()
    held_headline = headline.document.groups[0].blocks[0].model_copy(update={"width": width})
    return hydrated_of(
        group_of([block, held_headline]),
        {"parts": table, "result": headline.blocks["result"]},
        headline.sources,
        {GWP.id: GWP},
    )


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("width", ["full", "half"])
def test_a_headline_keeps_its_title_body_and_footnote_on_one_page(
    tmp_path: Path, look: str, width: str
) -> None:
    report = in_look(report_with_stray_headline_footnote(HEADLINE_STRANDED_ROWS[look], width), look)
    held = report.blocks["result"]
    assert held.form == "headline"
    item = next(item for item in report.sections[0].items if item.id == "result")
    assert item.footnote is not None
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = printed_lines(folder, report)
    wanted = (item.caption, held.printed, item.footnote)
    assert len({page for text, page, _ in lines if text in wanted}) == 1


def test_the_rule_over_a_row_separate_is_drawn_in_the_table(tmp_path: Path) -> None:
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="stage", show_as="table"
    )
    held = source("base", apart=["D"])
    table = contribution_table(
        block,
        held,
        staged(
            2.0,
            [stage_part("A", 3.0, 2.0), stage_part("B", 1.0, 2.0), stage_part("D", -2.0, 2.0)],
        ),
        GWP,
        "en",
    )
    report = hydrated_of(group_of([block]), {"parts": table}, [held], {GWP.id: GWP})
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pages = report_svg_shapes(folder, report)
    for shapes in pages.values():
        rules = [
            shape
            for shape in shapes
            if shape.corners == 2 and shape.right - shape.left > 300 and shape.stroke != "none"
        ]
        if len(rules) < 4:
            continue
        top = min(rules, key=lambda shape: shape.top)
        accent = [shape for shape in rules if shape.stroke == top.stroke]
        assert len(accent) == 3
        return
    raise AssertionError("the table draws no rule to part its row apart")


def test_the_rule_over_the_first_row_separate_is_drawn_once_for_a_table_of_two(
    tmp_path: Path,
) -> None:
    block = ContributionBlock(
        id="parts", alias="base", method_id=GWP.id, by="stage", show_as="table"
    )
    held = source("base", apart=["D", "E"])
    table = contribution_table(
        block,
        held,
        staged(
            2.0,
            [
                stage_part("A", 3.0, 2.0),
                stage_part("B", 1.0, 2.0),
                stage_part("D", -2.0, 2.0),
                stage_part("E", 0.5, 2.0),
            ],
        ),
        GWP,
        "en",
    )
    report = hydrated_of(group_of([block]), {"parts": table}, [held], {GWP.id: GWP})
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pages = report_svg_shapes(folder, report)
    for shapes in pages.values():
        rules = [
            shape
            for shape in shapes
            if shape.corners == 2 and shape.right - shape.left > 300 and shape.stroke != "none"
        ]
        if len(rules) < 4:
            continue
        top = min(rules, key=lambda shape: shape.top)
        accent = [shape for shape in rules if shape.stroke == top.stroke]
        assert len(accent) == 3
        return
    raise AssertionError("the table draws no rule to part its rows apart")


def of_a_stage_matrix(
    stage_names: Sequence[str],
    apart: Sequence[str] = (),
    total: bool = True,
) -> HydratedReport:
    scores = [1.0 + index * 0.25 for index in range(len(stage_names))]
    whole = sum(scores)
    result = staged(
        whole,
        [stage_part(name, score, whole) for name, score in zip(stage_names, scores, strict=True)],
        GWP,
    )
    block = StageMatrixBlock(
        id="matrix",
        alias="base",
        method_ids=[GWP.id],
        stages=list(stage_names),
        labels={GWP.id: "Indicator"},
        total=total,
    )
    held = source("base", apart=list(apart))
    table = matrix_table(block, held, {GWP.id: result}, {GWP.id: GWP}, "en")
    return hydrated_of(group_of([block]), {block.id: table}, [held], {GWP.id: GWP})


def placed_words(folder: Path, report: HydratedReport, pattern: str = "[A-Za-z]+") -> list[dict]:
    """Each word the page draws with its page, position, width and height."""
    source_file = folder / "report.typ"
    rule = (
        '#show regex("' + pattern + '"): it => box({\n'
        "  it\n"
        "  context {\n"
        "    let pos = here().position()\n"
        "    metadata((word: it.text, page: here().page(), x: pos.x.pt(), "
        "      y: pos.y.pt(), width: measure(it).width.pt(), "
        '      height: measure(text(top-edge: "bounds", bottom-edge: "bounds", '
        "it)).height.pt()))\n"
        "  }\n"
        "})\n"
    )
    source_file.write_text(rule + source_file.read_text(encoding="utf-8"), encoding="utf-8")
    return [
        entry
        for entry in queried(folder, report, "metadata", "value")
        if isinstance(entry, dict) and "word" in entry
    ]


def page_sizes(folder: Path, report: HydratedReport) -> list[tuple[int, int]]:
    return [struct.unpack(">II", image[16:24]) for image in page_images(folder, report)]


@pytest.mark.parametrize("look", held_looks())
def test_eight_stage_matrix_columns_take_landscape_with_no_word_off_or_over_another(
    tmp_path: Path, look: str
) -> None:
    report = in_look(of_a_stage_matrix([f"Stage {index}" for index in range(1, 8)]), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    sizes = page_sizes(folder, report)
    assert sum(1 for width, height in sizes if width > height) == 1
    marks = placed_words(folder, report)
    for mark in marks:
        width, height = sizes[mark["page"] - 1]
        assert mark["x"] >= -0.2, (look, mark)
        assert mark["x"] + mark["width"] <= width + 0.2, (look, mark)
        assert mark["y"] >= -0.2, (look, mark)
        assert mark["y"] + mark["height"] <= height + 0.2, (look, mark)
    for index, first in enumerate(marks):
        for second in marks[index + 1 :]:
            if first["page"] != second["page"]:
                continue
            overlap_x = min(first["x"] + first["width"], second["x"] + second["width"]) - max(
                first["x"], second["x"]
            )
            overlap_y = min(first["y"] + first["height"], second["y"] + second["height"]) - max(
                first["y"], second["y"]
            )
            assert overlap_x <= 0.05 or overlap_y <= 0.05, (look, first, second)
    name = next(mark for mark in marks if mark["word"] == "Indicator")
    unit = next(mark for mark in marks if mark["word"] == "kg")
    assert unit["page"] == name["page"] and abs(unit["y"] - name["y"]) <= 2.0


@pytest.mark.parametrize("look", held_looks())
def test_six_stage_matrix_columns_stay_upright(tmp_path: Path, look: str) -> None:
    report = in_look(of_a_stage_matrix([f"Stage {index}" for index in range(1, 6)]), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    assert all(width <= height for width, height in page_sizes(folder, report))


@pytest.mark.parametrize("look", held_looks())
def test_the_rule_beside_the_first_column_reported_separately_stands_once(
    tmp_path: Path, look: str
) -> None:
    report = in_look(of_a_stage_matrix(["A", "B", "Golf"], apart=["Golf"]), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = [shape for page in report_svg_shapes(folder, report).values() for shape in page]
    vertical = [
        shape
        for shape in shapes
        if shape.corners == 2
        and abs(shape.right - shape.left) < 0.5
        and shape.bottom - shape.top > 5
        and shape.stroke != "none"
    ]
    assert len(vertical) == 2
    assert len({round(shape.left, 1) for shape in vertical}) == 1


def test_fifteen_stages_part_the_matrix_and_repeat_the_unit_in_each_part(tmp_path: Path) -> None:
    report = of_a_stage_matrix([f"Stage {index}" for index in range(1, 16)])
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    marks = placed_words(folder, report)
    assert len([mark for mark in marks if mark["word"] == "kg"]) == 2
    assert any(mark["word"] == "Stage" for mark in marks)
    assert "continued" in document_text(folder, report)


def test_a_total_head_naming_six_stages_wraps(tmp_path: Path) -> None:
    names = ["Alpha", "Bravo", "Charlie", "Golf", "Delta", "Echo", "Foxtrot"]
    report = of_a_stage_matrix(names, apart=["Golf"])
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    added = {"Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot"}
    marks = [mark for mark in placed_words(folder, report) if mark["word"] in added]
    assert all(mark["word"] in added for mark in marks)
    assert len({round(mark["y"], 1) for mark in marks}) >= 2


@pytest.mark.parametrize("look", held_looks())
def test_stage_matrix_units_share_one_left_edge_past_the_longest_name_line(
    tmp_path: Path, look: str
) -> None:
    first = Method.of(
        (FIXTURE_DATABASE.name, "IPCC 2021", "category one", "indicator one"),
        "kg",
        direction=None,
        caveat=None,
    )
    second = Method.of(
        (FIXTURE_DATABASE.name, "EF v3.1", "category two", "indicator two"),
        "cubic metre",
        direction=None,
        caveat=None,
    )
    names = {
        first.id: "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima",
        second.id: (
            "mike november oscar papa quebec romeo sierra tango "
            "uniform victor whiskey xray yankee zulu"
        ),
    }
    block = StageMatrixBlock(
        id="matrix",
        alias="base",
        method_ids=[first.id, second.id],
        labels=names,
        total=False,
    )
    results = {
        first.id: staged(3.33, [stage_part("A", 1.11, 3.33), stage_part("B", 2.22, 3.33)], first),
        second.id: staged(9.99, [stage_part("A", 4.44, 9.99), stage_part("B", 5.55, 9.99)], second),
    }
    table = matrix_table(
        block,
        source("base"),
        results,
        {first.id: first, second.id: second},
        "en",
    )
    report = in_look(
        hydrated_of(
            group_of([block]),
            {block.id: table},
            [source("base")],
            {first.id: first, second.id: second},
        ),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    marks = placed_words(folder, report)
    units = [next(mark for mark in marks if mark["word"] == word) for word in ("kg", "cubic")]
    assert units[0]["page"] == units[1]["page"]
    assert abs(units[0]["x"] - units[1]["x"]) <= 0.2
    for label, unit in zip(names.values(), units, strict=True):
        words = set(label.split())
        row = [mark for mark in marks if mark["word"] in words]
        assert len({round(mark["y"], 1) for mark in row}) >= 2
        longest = max(mark["x"] + mark["width"] for mark in row)
        assert unit["x"] - longest >= 5.0
        assert abs(unit["y"] - min(mark["y"] for mark in row)) <= 2.0
    figures = placed_words(folder, report, "[0-9]+[.][0-9]+")
    first_stage = [mark for mark in figures if mark["word"] in {"1.11", "4.44"}]
    second_stage = [mark for mark in figures if mark["word"] in {"2.22", "5.55"}]
    assert len(first_stage) == len(second_stage) == 2
    for first_mark in first_stage:
        second_mark = next(
            mark
            for mark in second_stage
            if mark["page"] == first_mark["page"] and abs(mark["y"] - first_mark["y"]) <= 0.5
        )
        span = first_mark["x"] + first_mark["width"] - units[0]["x"]
        step = second_mark["x"] + second_mark["width"] - first_mark["x"] - first_mark["width"]
        assert span < 1.5 * step


def of_a_parameter_table(
    parameters: Sequence[Parameter],
    values: Mapping[str, float],
    cases: Sequence[Case] = (),
    language: Language = "en",
    **fields: object,
) -> HydratedReport:
    system = ProductSystem(
        id=uuid.UUID(int=77),
        name="Copper",
        database=FIXTURE_DATABASE,
        parameters=list(parameters),
        cases=list(cases),
    )
    block = ParameterTableBlock(id="params", alias="base", **fields)
    table = parameter_rows(block, source("base"), system, values, language)
    return hydrated_of(
        group_of([block]), {block.id: table}, [source("base")], {}, language=language
    )


@pytest.mark.parametrize("look", held_looks())
def test_a_parameter_table_of_132_rows_breaks_by_whole_rows_with_its_head_on_every_page(
    tmp_path: Path, look: str
) -> None:
    parameters = [
        Parameter(
            name=f"p{index:03d}" + "x" * 37,
            value=float(index),
            unit="kg_per_widget_01",
            description=("copper " * 100)[:600].strip(),
        )
        for index in range(132)
    ]
    assert all(len(parameter.name) == 41 for parameter in parameters)
    assert all(len(parameter.unit) == 16 for parameter in parameters)
    values = {parameter.name: float(1000 + index) for index, parameter in enumerate(parameters)}
    report = in_look(of_a_parameter_table(parameters, values, digits=6), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    sizes = page_sizes(folder, report)
    marks = placed_words(folder, report, "[A-Za-z0-9_.]+")
    names = {parameter.name for parameter in parameters}
    row_pages = sorted({mark["page"] for mark in marks if mark["word"] in names})
    head_pages = sorted({mark["page"] for mark in marks if mark["word"] == "Value"})
    assert head_pages == row_pages
    by_word: dict[str, list[dict]] = {}
    for mark in marks:
        by_word.setdefault(mark["word"], []).append(mark)
    for index, parameter in enumerate(parameters):
        [name] = by_word[parameter.name]
        [value] = by_word[printed_number(float(1000 + index), 6, "en")]
        assert name["page"] == value["page"]
        assert abs(name["y"] - value["y"]) <= 3.0
    value_words = {printed_number(float(1000 + index), 6, "en") for index in range(len(parameters))}
    rights = [mark["x"] + mark["width"] for mark in marks if mark["word"] in value_words]
    assert max(rights) - min(rights) <= 0.5
    for mark in marks:
        width, height = sizes[mark["page"] - 1]
        assert mark["x"] >= -0.2, (look, mark)
        assert mark["x"] + mark["width"] <= width + 0.2, (look, mark)
        assert mark["y"] >= -0.2, (look, mark)
        assert mark["y"] + mark["height"] <= height + 0.2, (look, mark)
    table_words = (
        names
        | {"Value", "Unit", "Spread", "Cases", "copper", "kg_per_widget_01", "fixed"}
        | value_words
    )
    table_marks = [mark for mark in marks if mark["word"] in table_words]
    left, _top, right, _bottom = PAGE_MARGINS[look]
    for mark in table_marks:
        width, _height = sizes[mark["page"] - 1]
        assert mark["x"] >= left - 0.2, (look, mark)
        assert mark["x"] + mark["width"] <= width - right + 0.2, (look, mark)
    for index, first in enumerate(table_marks):
        for second in table_marks[index + 1 :]:
            if first["page"] != second["page"]:
                continue
            overlap_x = min(first["x"] + first["width"], second["x"] + second["width"]) - max(
                first["x"], second["x"]
            )
            overlap_y = min(first["y"] + first["height"], second["y"] + second["height"]) - max(
                first["y"], second["y"]
            )
            assert overlap_x <= 0.05 or overlap_y <= 0.05, (look, first, second)


@pytest.mark.parametrize("look", held_looks())
def test_a_parameter_table_keeps_a_forty_character_name_whole_and_units_aligned(
    tmp_path: Path, look: str
) -> None:
    first_name = "a" * 40
    second_name = "b" * 40
    parameters = [
        Parameter(name=first_name, value=1.25, unit="kg", description="Una frase."),
        Parameter(name=second_name, value=123.0, unit="cubic metre", description="Otra frase."),
    ]
    values = {first_name: 1.25, second_name: 123.0}
    report = in_look(of_a_parameter_table(parameters, values), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    marks = placed_words(folder, report, "[A-Za-z0-9_.]+")
    sizes = page_sizes(folder, report)
    for name in (first_name, second_name):
        [mark] = [one for one in marks if one["word"] == name]
        width, _height = sizes[mark["page"] - 1]
        assert mark["x"] >= -0.2
        assert mark["x"] + mark["width"] <= width + 0.2
        assert mark["width"] > 40.0
    kg = next(one for one in marks if one["word"] == "kg")
    cubic = next(one for one in marks if one["word"] == "cubic")
    assert abs(kg["x"] - cubic["x"]) <= 0.2
    one = next(one for one in marks if one["word"] == "1.25")
    other = next(one for one in marks if one["word"] == "123")
    assert abs((one["x"] + one["width"]) - (other["x"] + other["width"])) <= 0.5


@pytest.mark.parametrize("look", held_looks())
def test_the_explanation_stands_under_its_name_on_one_left_edge_and_values_on_one_right(
    tmp_path: Path, look: str
) -> None:
    first = Parameter(
        name="massfactor",
        value=1.25,
        unit="kg",
        description="First description here. More words.",
        uncertainty=Uncertainty(type="normal", params={"loc": 1.25, "scale": 0.02}),
    )
    second = Parameter(
        name="powerfactor",
        value=123.0,
        unit="kg",
        description="Other explanation here. More words.",
    )
    report = in_look(
        of_a_parameter_table(
            [first, second],
            {"massfactor": 1.25, "powerfactor": 123.0},
            [Case(name="heavy_case", values={"massfactor": 2.0})],
        ),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    marks = placed_words(folder, report, "[A-Za-z0-9_.]+")
    name = next(mark for mark in marks if mark["word"] == "massfactor")
    explanation = next(mark for mark in marks if mark["word"] == "First")
    assert abs(explanation["x"] - name["x"]) <= 0.2
    assert explanation["y"] > name["y"] + 3.0
    other_name = next(mark for mark in marks if mark["word"] == "powerfactor")
    other_explanation = next(mark for mark in marks if mark["word"] == "Other")
    assert abs(other_name["x"] - name["x"]) <= 0.2
    assert abs(other_explanation["x"] - name["x"]) <= 0.2
    for header, text in (("Spread", "normal"), ("Cases", "heavy_case")):
        head = next(mark for mark in marks if mark["word"] == header)
        cell = next(mark for mark in marks if mark["word"] == text)
        assert abs(cell["x"] - head["x"]) <= 0.2, (look, header, head, cell)
    first_value = next(mark for mark in marks if mark["word"] == "1.25")
    second_value = next(mark for mark in marks if mark["word"] == "123")
    head = next(mark for mark in marks if mark["word"] == "Value")
    right = head["x"] + head["width"]
    assert abs((first_value["x"] + first_value["width"]) - right) <= 0.5
    assert abs((second_value["x"] + second_value["width"]) - right) <= 0.5


@pytest.mark.parametrize("look", held_looks())
def test_a_parameter_name_wider_than_its_column_breaks_after_an_underscore(
    tmp_path: Path, look: str
) -> None:
    long_name = "consumo_neto_de_anodo_por_balance_de_cobre_extra_con_partes_de"
    parameters = [
        Parameter(
            name=long_name,
            value=1.0,
            unit="kg_per_widget_01_with_a_long_unit_name",
            description="Una frase.",
            uncertainty=Uncertainty(type="normal", params={"loc": 1.0, "scale": 0.02}),
        ),
        Parameter(name="short_name", value=2.0, unit="kg", description="Otra frase."),
    ]
    report = in_look(of_a_parameter_table(parameters, {long_name: 1.0, "short_name": 2.0}), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    marks = placed_words(folder, report, "[A-Za-z0-9_]+")
    parts = long_name.split("_")
    long_parts = [part + "_" for part in parts[:-1]] + [parts[-1]]
    fragments = [mark for mark in marks if mark["word"] in long_parts]
    assert Counter(mark["word"] for mark in fragments) == Counter(long_parts)
    assert all(mark["word"].endswith("_") for mark in fragments if mark["word"] != parts[-1])
    assert len({round(mark["y"], 1) for mark in fragments}) >= 2


@pytest.mark.parametrize("look", held_looks())
def test_132_parameter_rows_of_a_real_model_take_at_most_eight_pages(
    tmp_path: Path, look: str
) -> None:
    parameters = [
        Parameter(
            name=f"p{index:03d}" + "x" * 22,
            value=float(index),
            unit="kg",
            description=("copper " * 10).strip()[:70],
        )
        for index in range(132)
    ]
    assert all(len(parameter.name) == 26 for parameter in parameters)
    values = {parameter.name: float(index) for index, parameter in enumerate(parameters)}
    report = in_look(of_a_parameter_table(parameters, values), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert pages_of(folder, report) <= 8


@pytest.mark.parametrize("look", held_looks())
def test_a_parameter_row_over_the_page_foot_moves_whole_to_the_next_page(
    tmp_path: Path, look: str
) -> None:
    parameters = [
        Parameter(
            name=f"row{index:02d}",
            value=float(index + 1),
            unit="kg",
            description=f"start{index} " + "copper " * 120 + f"end{index}",
        )
        for index in range(8)
    ]
    values = {parameter.name: float(index + 1) for index, parameter in enumerate(parameters)}
    report = in_look(of_a_parameter_table(parameters, values), look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    marks = placed_words(folder, report, "[A-Za-z0-9_.]+")
    by_word = {mark["word"]: mark for mark in marks}
    for index in range(8):
        assert by_word[f"start{index}"]["page"] == by_word[f"end{index}"]["page"], index


@pytest.mark.parametrize("look", held_looks())
def test_a_parameter_table_starts_case_names_on_one_left_edge_including_one_that_wraps(
    tmp_path: Path, look: str
) -> None:
    long_case = "longcaseone longcasetwo longcasethree longcasefour longcasefive longcasesix"
    parameters = [
        Parameter(name="firstparam", value=1.0, unit="kg"),
        Parameter(name="secondparam", value=2.0, unit="kg"),
    ]
    cases = [
        Case(name="shortcase", values={"firstparam": 1.5}),
        Case(name=long_case, values={"secondparam": 2.5}),
    ]
    report = in_look(
        of_a_parameter_table(parameters, {"firstparam": 1.0, "secondparam": 2.0}, cases),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    marks = placed_words(folder, report, "[A-Za-z0-9_]+")
    head = next(mark for mark in marks if mark["word"] == "Cases")
    short = next(mark for mark in marks if mark["word"] == "shortcase")
    assert abs(short["x"] - head["x"]) <= 0.2
    long_marks = [mark for mark in marks if mark["word"].startswith("longcase")]
    lines: dict[float, list[dict]] = {}
    for mark in long_marks:
        lines.setdefault(round(mark["y"], 1), []).append(mark)
    assert len(lines) >= 2
    for words in lines.values():
        first = min(words, key=lambda mark: mark["x"])
        assert abs(first["x"] - short["x"]) <= 0.2, (look, short, first)


@pytest.mark.parametrize("look", held_looks())
def test_a_parameter_table_s_spread_never_wraps_in_its_row(tmp_path: Path, look: str) -> None:
    parameter = Parameter(
        name="pressurefactor",
        value=2.5e-4,
        unit="kg_per_widget_01",
        uncertainty=Uncertainty(
            type="triangular",
            params={"minimum": 1e-4, "loc": 2e-4, "maximum": 3e-4},
        ),
    )
    case_name = "case " * 11 + "cases"
    assert len(case_name) == 60
    report = in_look(
        of_a_parameter_table(
            [parameter],
            {"pressurefactor": 2.5e-4},
            [Case(name=case_name, values={"pressurefactor": 2.5e-4})],
            language="es",
        ),
        look,
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    _, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == []
    spread = spread_words(parameter, "es")
    tokens = spread.split(" ")
    marks = placed_words(folder, report, "[^ ]+")
    held = [mark for mark in marks if mark["word"] in tokens]
    assert Counter(mark["word"] for mark in held) == Counter(tokens)
    assert len({mark["page"] for mark in held}) == 1
    assert max(mark["y"] for mark in held) - min(mark["y"] for mark in held) <= 1.0


def page_geometry(folder: Path, hydrated: HydratedReport) -> tuple[float, float, float]:
    """The page's width and height and the body's width of the working folder, in points."""
    source = folder / "report.typ"
    rule = (
        "#show outline: it => {\n"
        "  it\n"
        "  context [#metadata((width: page.width.pt(), height: page.height.pt())) <page-size>]\n"
        "  layout(size => [#metadata((width: size.width.pt())) <body-width>])\n"
        "}\n"
    )
    source.write_text(rule + source.read_text(encoding="utf-8"), encoding="utf-8")
    [size] = queried(folder, hydrated, "<page-size>", "value")
    [body] = queried(folder, hydrated, "<body-width>", "value")
    return float(size["width"]), float(size["height"]), float(body["width"])


PAPER_SIZES = {"letter": (612.0, 792.0), "a4": (595.28, 841.89)}


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("paper", ["letter", "a4"])
def test_paper_states_the_page_size_of_each_look(tmp_path: Path, look: str, paper: str) -> None:
    hydrated = with_settings(recorded(), look, LookSettings(paper=paper))
    folder = typeset_folder(hydrated, LETTERHEAD, recorded_images(), tmp_path / "work")
    width, height, _ = page_geometry(folder, hydrated)
    expected_width, expected_height = PAPER_SIZES[paper]
    assert abs(width - expected_width) <= 0.1
    assert abs(height - expected_height) <= 0.1


@pytest.mark.parametrize("look", held_looks())
def test_margins_move_the_body_width_or_stop_at_the_widest_side(tmp_path: Path, look: str) -> None:
    mm = 72 / 25.4
    own = PAGE_MARGINS[look][0]
    widths: dict[tuple[str, str], float] = {}
    for paper in ("a4", "letter"):
        page_width = A4_WIDTH if paper == "a4" else 8.5 * 72
        for margins in ("narrow", "normal", "wide"):
            hydrated = with_settings(recorded(), look, LookSettings(paper=paper, margins=margins))
            folder = typeset_folder(
                hydrated, LETTERHEAD, recorded_images(), tmp_path / f"{paper}-{margins}"
            )
            _, _, body = page_geometry(folder, hydrated)
            step = {"narrow": -5.0, "normal": 0.0, "wide": 5.0}[margins] * mm
            side = min(25.0 * mm, own + step)
            assert abs(body - (page_width - 2 * side)) <= 0.1, (look, paper, margins, body)
            assert body >= 453.0
            widths[(paper, margins)] = body
    for paper in ("a4", "letter"):
        normal = widths[(paper, "normal")]
        assert abs(widths[(paper, "narrow")] - normal - 10 * mm) <= 0.1
        wide_side = min(25.0 * mm, own + 5 * mm)
        assert abs((normal - widths[(paper, "wide")]) - 2 * (wide_side - own)) <= 0.1
    if look == "plain":
        assert round(widths[("a4", "wide")], 1) == 453.5


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("paper", ["a4", "letter"])
@pytest.mark.parametrize("margins", ["narrow", "normal", "wide"])
def test_each_look_and_settings_pair_compiles_with_no_warning(
    tmp_path: Path, look: str, paper: str, margins: str
) -> None:
    hydrated = with_settings(recorded(), look, LookSettings(paper=paper, margins=margins))
    folder = typeset_folder(hydrated, LETTERHEAD, recorded_images(), tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(
        str(folder / "report.typ"), **bound(folder, hydrated)
    )
    assert pdf.startswith(b"%PDF-")
    assert warnings == []


@pytest.mark.parametrize("look", held_looks())
def test_normal_margins_and_a4_paper_draw_the_bytes_of_the_settings_unstated(
    look: str,
) -> None:
    images = recorded_images()
    base = typeset_report(in_look(recorded(), look), LETTERHEAD, images)
    for stated in (LookSettings(margins="normal"), LookSettings(paper="a4")):
        assert typeset_report(with_settings(recorded(), look, stated), LETTERHEAD, images) == base


@pytest.mark.parametrize("look", held_looks())
def test_a_breaking_chart_on_letter_draws_nothing_below_the_bottom_margin(
    tmp_path: Path, look: str
) -> None:
    report = with_settings(sixty_bars_report(credit=False), look, LookSettings(paper="letter"))
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    if look == "briefing":
        [chart] = report.blocks["parts"].drawn
        assert isinstance(chart, BarsChart)
        assert chart.ring is not None
        panel = chart.panels[0]
        wanted = (
            {bar.label for bar in panel.bars}
            | {bar.printed for bar in panel.bars}
            | {bar.share for bar in panel.bars}
            | {chart.total, report.words.total, chart.ring.printed, chart.ring.note}
        )
        boxes = text_boxes(folder, report)
        pages = {
            int(one["page"]) for one in boxes if one["text"] in {bar.label for bar in panel.bars}
        }
        assert len(pages) > 1
        bottom = 792.0 - BOTTOM_MARGINS[look]
        for one in boxes:
            if one["text"] in wanted:
                assert float(one["baseline"]) + 0.2 * float(one["size"]) < bottom, (look, one)
        return
    marks = report_chart_marks(folder, report)
    assert len({mark["page"] for mark in marks}) > 1
    bottom = 792.0 - BOTTOM_MARGINS[look]
    for mark in marks:
        assert mark["y"] < bottom, (look, mark)


BODY_SIZES = {
    "briefing": 10.5,
    "declaration": 11.0,
    "editorial": 10.5,
    "plain": 10.0,
    "sheet": 10.0,
    "technical": 9.5,
}
HEADING_SPACES = {
    "briefing": 20.0,
    "declaration": 16.0,
    "editorial": 20.0,
    "plain": 14.0,
    "sheet": 18.0,
    "technical": 12.0,
}


def sentence_narrative(block_id: str, text: str) -> HydratedNarrative:
    """A narrative whose every term resolved, drawing this one text."""
    return prose(block_id, "").model_copy(
        update={"runs": [TextRun(text=text)], "parts": [TextPart(text=text)]}
    )


def prose_table_chart_report(look: str, settings: LookSettings) -> HydratedReport:
    """One long narrative, one source table and one bar chart in one section."""
    base = of_a_source_table_and_a_bar_chart()
    body = "Start " + "copper " * 200
    narrative_block = NarrativeBlock(id="read", title="Read", body=body)
    narrative = sentence_narrative("read", body)
    groups = [
        NamedGroup(
            id="findings",
            title="Findings",
            blocks=[narrative_block, *base.document.groups[0].blocks],
        )
    ]
    blocks = {"read": narrative, **base.blocks}
    report = hydrated_of(groups, blocks, base.sources, {GWP.id: GWP}, language="es")
    return with_settings(report, look, settings)


@pytest.mark.parametrize("look", held_looks())
def test_prose_stands_at_the_look_s_size_shifted_and_every_other_word_keeps_its_size(
    tmp_path: Path, look: str
) -> None:
    others: dict[str, Counter[tuple[str, float]]] = {}
    for text_size, shift in (("small", -1), ("normal", 0), ("large", 1)):
        report = prose_table_chart_report(look, LookSettings(text_size=text_size))
        folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / text_size)
        lines = styled_lines(folder, report)
        prose_lines = [
            one for one in lines if "copper" in str(one["text"]) or "Start" in str(one["text"])
        ]
        assert prose_lines
        expected = BODY_SIZES[look] + shift
        for one in prose_lines:
            assert float(one["size"]) == pytest.approx(expected, abs=0.01)
        others[text_size] = Counter(
            (str(one["text"]), round(float(one["size"]), 2))
            for one in lines
            if one not in prose_lines
        )
    assert others["small"] == others["normal"] == others["large"]


def body_fractions(folder: Path, report: HydratedReport, look: str) -> list[list[tuple]]:
    """Every drawn shape's page box as fractions of the page body, page by page."""
    left, top, right, bottom = PAGE_MARGINS[look]
    width = A4_WIDTH - left - right
    height = A4_HEIGHT - top - bottom
    return [
        [
            (
                round((shape.left - left) / width, 3),
                round((shape.top - top) / height, 3),
                round((shape.right - left) / width, 3),
                round((shape.bottom - top) / height, 3),
                shape.fill,
                shape.stroke,
                shape.dashed,
                shape.corners,
            )
            for shape in shapes
        ]
        for _page, shapes in sorted(report_svg_shapes(folder, report).items())
    ]


@pytest.mark.parametrize("look", held_looks())
def test_a_chart_s_marks_stand_at_the_same_body_fractions_at_each_text_size(
    tmp_path: Path, look: str
) -> None:
    fractions: list[list[list[tuple]]] = []
    for text_size in ("small", "normal", "large"):
        report = with_settings(
            chart_report("points", "es"), look, LookSettings(text_size=text_size)
        )
        folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / text_size)
        fractions.append(body_fractions(folder, report, look))
    assert fractions[0] == fractions[1] == fractions[2]


@pytest.mark.parametrize("look", held_looks())
def test_a_narrative_gap_prints_at_one_size_over_the_three_text_sizes(
    tmp_path: Path, look: str
) -> None:
    for text_size in ("small", "normal", "large"):
        report = with_settings(of_two_gaps(), look, LookSettings(text_size=text_size))
        item = next(one for one in report.sections[0].items if one.id == "read")
        assert item.gap is not None
        folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / text_size)
        found = [one for one in styled_lines(folder, report) if one["text"] == item.gap]
        assert found
        assert float(found[0]["size"]) == pytest.approx(BODY_SIZES[look], abs=0.01)


def spacing_report(look: str, settings: LookSettings) -> HydratedReport:
    """Two sections, the first of them holding two narrative items."""
    first = NarrativeBlock(id="first", title="", body="First passage.")
    second = NarrativeBlock(id="second", title="", body="Second passage.")
    third = NarrativeBlock(id="third", title="", body="Third passage.")
    blocks = {
        "first": sentence_narrative("first", "First passage."),
        "second": sentence_narrative("second", "Second passage."),
        "third": sentence_narrative("third", "Third passage."),
    }
    groups = [
        NamedGroup(id="one", title="One", blocks=[first, second]),
        NamedGroup(id="two", title="Two", blocks=[third]),
    ]
    report = hydrated_of(groups, blocks, [source("base")], {GWP.id: GWP})
    return with_settings(report, look, settings)


@pytest.mark.parametrize("look", held_looks())
def test_narrow_and_wide_scale_the_space_above_the_second_heading_and_between_two_items(
    tmp_path: Path, look: str
) -> None:
    def y_of(lines: list[dict[str, object]], text: str) -> float:
        found = [one for one in lines if one["text"] == text]
        assert found, text
        return float(max(found, key=lambda one: (one["page"], one["y"]))["y"])

    gaps: dict[str, tuple[float, float]] = {}
    for spacing in ("narrow", "normal", "wide"):
        report = spacing_report(look, LookSettings(spacing=spacing))
        folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / spacing)
        lines = styled_lines(folder, report)
        first = y_of(lines, "First passage.")
        second = y_of(lines, "Second passage.")
        heading = y_of(lines, "2 Two")
        gaps[spacing] = (heading - second, second - first)
    for index, own in ((0, HEADING_SPACES[look]), (1, 7.0)):
        assert gaps["normal"][index] - gaps["narrow"][index] == pytest.approx(0.3 * own, abs=0.5)
        assert gaps["wide"][index] - gaps["normal"][index] == pytest.approx(0.4 * own, abs=0.5)


@pytest.mark.parametrize("look", held_looks())
def test_normal_text_size_and_spacing_draw_the_bytes_of_the_settings_unstated(
    look: str,
) -> None:
    images = recorded_images()
    base = typeset_report(in_look(recorded(), look), LETTERHEAD, images)
    for stated in (LookSettings(text_size="normal"), LookSettings(spacing="normal")):
        assert typeset_report(with_settings(recorded(), look, stated), LETTERHEAD, images) == base


def test_chart_style_room_reads_the_paper_and_margins(tmp_path: Path) -> None:
    mm = 72 / 25.4
    heights = {"a4": 297 * mm, "letter": 792.0}
    ends = {"plain": 25.0 * mm, "declaration": 22.0 * mm, "technical": 20.0 * mm}
    fixed = {"briefing": 84.0 + 76.0, "editorial": 76.0 + 90.0, "sheet": 88.0 + 76.0}
    steps = {"narrow": -5.0 * mm, None: 0.0, "wide": 5.0 * mm}
    order = [(paper, margins) for paper in ("a4", "letter") for margins in ("narrow", None, "wide")]
    for look in held_looks():
        report = in_look(recorded(), look)
        folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / look)
        source = folder / "rooms.typ"
        source.write_text(
            '#import "look.typ": chart-style\n'
            '#let base = json("report.json")\n'
            "#let with-case(paper, margins) = (\n"
            "  ..base,\n"
            "  report: (\n"
            "    ..base.report,\n"
            "    look: (\n"
            "      ..base.report.look,\n"
            "      settings: (..base.report.look.settings, paper: paper, margins: margins),\n"
            "    ),\n"
            "  ),\n"
            ")\n"
            "#context [#metadata((\n"
            '  chart-style(with-case("a4", "narrow")).room.pt(),\n'
            '  chart-style(with-case("a4", none)).room.pt(),\n'
            '  chart-style(with-case("a4", "wide")).room.pt(),\n'
            '  chart-style(with-case("letter", "narrow")).room.pt(),\n'
            '  chart-style(with-case("letter", none)).room.pt(),\n'
            '  chart-style(with-case("letter", "wide")).room.pt(),\n'
            ")) <rooms>]\n",
            encoding="utf-8",
        )
        answer = typst.query(
            str(source), "<rooms>", field="value", format="json", **bound(folder, report)
        )
        assert isinstance(answer, str)
        [rooms] = json.loads(answer)
        for (paper, margins), room in zip(order, rooms, strict=True):
            expected = heights[paper] - (
                fixed[look] if look in fixed else 2 * (ends[look] + steps[margins])
            )
            assert float(room) == pytest.approx(expected, abs=0.1), (look, paper, margins)


@pytest.mark.parametrize("look", held_looks())
def test_hiding_the_contents_drops_its_page_and_keeps_headings_and_captions(
    tmp_path: Path, look: str
) -> None:
    images = recorded_images()
    with_contents = with_settings(recorded(), look, LookSettings(contents=True))
    without = with_settings(recorded(), look, LookSettings(contents=False))
    with_folder = typeset_folder(with_contents, LETTERHEAD, images, tmp_path / "with")
    without_folder = typeset_folder(without, LETTERHEAD, images, tmp_path / "without")
    assert without.words.contents not in headings(without_folder, without)
    assert without.words.contents not in document_text(without_folder, without)
    assert headings(without_folder, without) == [
        f"{section.number} {section.title}" for section in without.sections
    ]
    assert Counter(captions(without_folder, without)) == Counter(
        captions(with_folder, with_contents)
    )
    if look not in ("briefing", "editorial", "sheet"):
        assert pages_of(without_folder, without) == pages_of(with_folder, with_contents) - 1


def three_section_wide_report(look: str, settings: LookSettings) -> HydratedReport:
    """Three sections, a wide table last in the first and first in the second."""
    base = of_a_wide_table()
    wide_block = base.document.groups[0].blocks[0]
    wide_table = base.blocks["scores"]
    second_block = wide_block.model_copy(update={"id": "scores_two"})
    second_table = wide_table.model_copy(update={"id": "scores_two"})
    first = NarrativeBlock(id="first", title="", body="First passage.")
    second = NarrativeBlock(id="second", title="", body="Second passage.")
    third = NarrativeBlock(id="third", title="", body="Third passage.")
    groups = [
        NamedGroup(id="first", title="First", blocks=[first, wide_block]),
        NamedGroup(id="second", title="Second", blocks=[second_block, second]),
        NamedGroup(id="third", title="Third", blocks=[third]),
    ]
    blocks = {
        "first": sentence_narrative("first", "First passage."),
        "scores": wide_table,
        "scores_two": second_table,
        "second": sentence_narrative("second", "Second passage."),
        "third": sentence_narrative("third", "Third passage."),
    }
    methods = {one.id: one for one in WIDE_INDICATORS}
    report = hydrated_of(groups, blocks, base.sources, methods)
    return with_settings(report, look, settings)


@pytest.mark.parametrize("look", held_looks())
def test_each_section_starts_an_upright_page_with_its_heading_first(
    tmp_path: Path, look: str
) -> None:
    report = three_section_wide_report(look, LookSettings(contents=False, section_page=True))
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    lines = styled_lines(folder, report)
    sizes = page_sizes(folder, report)
    top, bottom = PAGE_MARGINS[look][1], PAGE_MARGINS[look][3]
    heading_pages: list[int] = []
    for section in report.sections:
        text = f"{section.number} {section.title}"
        found = [one for one in lines if one["text"] == text]
        assert found, (look, text)
        heading = max(found, key=lambda one: (int(one["page"]), float(one["y"])))
        page = int(heading["page"])
        y = float(heading["y"])
        heading_pages.append(page)
        width, height = sizes[page - 1]
        assert width < height, (look, page, width, height)
        on_page = [
            one
            for one in lines
            if int(one["page"]) == page and top - 0.5 <= float(one["y"]) <= height - bottom + 0.5
        ]
        assert min(float(one["y"]) for one in on_page) >= y - 1.0, (look, page, heading)
    assert len(set(heading_pages)) == 3
    body_pages = {
        int(one["page"])
        for one in lines
        if top - 0.5 <= float(one["y"]) <= sizes[int(one["page"]) - 1][1] - bottom + 0.5
        and str(one["text"]).strip()
    }
    assert body_pages == set(range(1, len(sizes) + 1))


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("kind", ["one", "none"])
@pytest.mark.parametrize("setting", ["contents", "section_page"])
def test_a_report_of_one_section_or_none_compiles_with_no_warning_under_both_settings(
    tmp_path: Path, look: str, kind: str, setting: str
) -> None:
    if kind == "one":
        base = of_a_source_table_and_a_bar_chart()
    else:
        base = hydrated_of([], {}, [source("base")], {GWP.id: GWP})
    settings = (
        LookSettings(contents=False) if setting == "contents" else LookSettings(section_page=True)
    )
    report = with_settings(base, look, settings)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert pdf.startswith(b"%PDF-")
    assert warnings == []


@pytest.mark.parametrize("look", held_looks())
def test_contents_true_and_section_page_false_draw_the_bytes_of_the_settings_unstated(
    look: str,
) -> None:
    images = recorded_images()
    base = typeset_report(in_look(recorded(), look), LETTERHEAD, images)
    for stated in (LookSettings(contents=True), LookSettings(section_page=False)):
        assert typeset_report(with_settings(recorded(), look, stated), LETTERHEAD, images) == base


STATES = ["#ffe680", "#cdee62", "#101010", "#ffffff", "#7f7f7f", "#3a5680", "#e4002b"]
LOOK_GREYS = {"#737373", "#d7d7d7"}


def contrast_ratio(one: str, other: str) -> float:
    """The contrast ratio between two hex colours."""

    def luminance(colour: str) -> float:
        def linear(channel: int) -> float:
            value = channel / 255
            return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

        red, green, blue = map(linear, bytes.fromhex(colour.removeprefix("#")))
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    first, second = luminance(one), luminance(other)
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


def svg_pages(folder: Path, report: HydratedReport) -> list[str]:
    """Each page the working folder compiles to, as SVG text."""
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    return [page.decode("utf-8") for page in pages]


def text_fills(pages: Sequence[str]) -> set[str]:
    """Every fill the SVG gives a text glyph."""
    return {
        fill.lower()
        for page in pages
        for fill in re.findall(r'<use\b[^>]*\bfill="(#[0-9a-fA-F]{6})"', page)
    }


def draft_box_fill(pages: Sequence[str], paper: str, left_margin: float, top_margin: float) -> str:
    """The fill of the largest box the pages draw that is not the paper."""
    boxes = [
        shape
        for page in pages
        for shape in drawn_shapes(page)
        if shape.fill not in ("none", paper)
        and shape.left >= left_margin - 0.5
        and shape.top >= top_margin - 0.5
        and shape.right - shape.left > 100
        and shape.bottom - shape.top > 10
    ]
    assert boxes
    return max(
        boxes, key=lambda shape: (shape.right - shape.left) * (shape.bottom - shape.top)
    ).fill


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("colour", STATES)
@pytest.mark.parametrize("kind", ["recorded", "draft"])
def test_every_text_stands_at_4_5_on_the_paper_for_a_stated_primary(
    tmp_path: Path, look: str, colour: str, kind: str
) -> None:
    settings = LookSettings(primary=colour)
    if kind == "recorded":
        report = with_settings(recorded(), look, settings)
        images = recorded_images()
    else:
        report = with_settings(a_long_draft(), look, settings)
        images = {}
    letterhead = Letterhead(brand=Brand(primary=colour), logo=None)
    folder = typeset_folder(report, letterhead, images, tmp_path / "work")
    pages = svg_pages(folder, report)
    paper = "#fdfcf7" if look == "editorial" else "#ffffff"
    allowed: set[str] = set()
    if look in ("briefing", "sheet"):
        brand = typeset_data(report, letterhead)["brand"]
        assert isinstance(brand, dict)
        allowed.update(str(brand[key]).lower() for key in ("on_primary", "on_accent"))
        allowed.add("#ffffff")
    fills = text_fills(pages)
    assert fills
    for fill in fills:
        if fill in LOOK_GREYS or fill in allowed:
            continue
        assert contrast_ratio(fill, paper) >= 4.5, (look, colour, kind, fill)
    if kind == "draft":
        brand = typeset_data(report, letterhead)["brand"]
        assert isinstance(brand, dict)
        label = str(brand["label_on_tint"])
        assert label in fills
        top = 0.0 if look == "briefing" else PAGE_MARGINS[look][1]
        box_fill = draft_box_fill(pages, paper, PAGE_MARGINS[look][0], top)
        assert contrast_ratio(label, box_fill) >= 4.5, (look, colour, box_fill, label)


@pytest.mark.parametrize(
    ("colour", "ink"),
    [
        ("#ffe680", "#14171f"),
        ("#cdee62", "#14171f"),
        ("#ffffff", "#14171f"),
        ("#101010", "#ffffff"),
        ("#1447b8", "#ffffff"),
    ],
)
def test_ink_on_chooses_the_ink_at_the_higher_ratio(colour: str, ink: str) -> None:
    assert typeset.ink_on(colour) == ink


def test_ink_on_stands_at_4_5_on_every_one_of_the_seven() -> None:
    for colour in (
        "#ffe680",
        "#cdee62",
        "#101010",
        "#ffffff",
        "#3a5680",
        "#e4002b",
        "#1447b8",
    ):
        ink = typeset.ink_on(colour)
        assert ink in (typeset.DARK_INK, "#ffffff")
        assert contrast_ratio(ink, colour) >= 4.5


@pytest.mark.parametrize(
    "colour",
    ["#e8262b", "#2e86ab", "#d9480f", "#1a7fd4", "#7b7b7b"],
)
def test_ink_on_answers_black_where_dark_ink_and_white_both_fall_short(colour: str) -> None:
    assert typeset.ink_on(colour) == "#000000"
    assert contrast_ratio("#000000", colour) >= 4.5


def test_ink_on_stands_at_4_5_on_every_grey() -> None:
    for value in range(0, 256, 5):
        colour = f"#{value:02x}{value:02x}{value:02x}"
        assert contrast_ratio(typeset.ink_on(colour), colour) >= 4.5, colour


def test_the_default_primary_is_its_own_label() -> None:
    assert LETTERHEAD.brand.primary == "#3a5680"
    brand = typeset_data(recorded(), LETTERHEAD)["brand"]
    assert isinstance(brand, dict) and brand["label"] == "#3a5680"


APPENDIX_SECTIONS = (("one", "One"), ("two", "Two"), ("three", "Three"), ("four", "Four"))


def long_prose(block_id: str, body: str) -> HydratedNarrative:
    """A resolved narrative drawing this body."""
    return prose(block_id).model_copy(
        update={"runs": [TextRun(text=body)], "parts": [TextPart(text=body)]}
    )


def appendix_report(
    look: str,
    *,
    appendix: str | None = "three",
    section_page: bool | None = None,
    language: Language = "en",
) -> HydratedReport:
    """A report of four sections, a table, a figure and a long narrative in the appendix."""
    start = "three"
    groups: list[NamedGroup] = []
    blocks: dict[str, HydratedBlock] = {}
    for ident, title in APPENDIX_SECTIONS:
        section_blocks: list[ReportBlock] = []
        if ident == start:
            table = SourceTableBlock(id="pinned", title="Pinned")
            parts = ContributionBlock(
                id="parts", title="", alias="base", method_id=GWP.id, by="process"
            )
            body = " ".join(["copper"] * 1000)
            narrative = NarrativeBlock(id="long", title="", body=body)
            section_blocks = [table, parts, narrative]
            blocks["pinned"] = source_table(table, [source("base")], language)
            blocks["parts"] = charted(
                parts,
                contribution_table(
                    parts, source("base"), by_process([2.0, 1.5, 0.5]), GWP, language
                ),
                {"base": source("base")},
                language,
            )
            blocks["long"] = long_prose("long", body)
        else:
            body = f"{title} text."
            narrative = NarrativeBlock(id=f"text_{ident}", title="", body=body)
            section_blocks = [narrative]
            blocks[narrative.id] = long_prose(narrative.id, body)
        groups.append(NamedGroup(id=ident, title=title, blocks=section_blocks))
    settings = LookSettings(appendix=appendix, section_page=section_page)
    report = hydrated_of(
        groups,
        blocks,
        [source("base")],
        {GWP.id: GWP},
        title="Study",
        language=language,
        settings=settings,
    )
    return with_settings(report, look, settings)


def wide_appendix_report(look: str) -> HydratedReport:
    """A report whose second section ends in a wide table and whose third opens the appendix."""
    aliases = [f"s{index}" for index in range(11)]
    sources = [source(alias) for alias in aliases]
    methods = {one.id: one for one in WIDE_INDICATORS}
    wide = ComparisonBlock(
        id="scores", aliases=aliases, method_ids=[one.id for one in WIDE_INDICATORS]
    )
    scores = {
        alias: {one.id: score(4.0 + index, one) for index, one in enumerate(WIDE_INDICATORS)}
        for alias in aliases
    }
    table = comparison_table(wide, {one.alias: one for one in sources}, scores, methods, "en")
    pinned = SourceTableBlock(id="pinned")
    groups = [
        NamedGroup(
            id="one",
            title="One",
            blocks=[NarrativeBlock(id="text_one", title="", body="One text.")],
        ),
        NamedGroup(id="two", title="Two", blocks=[wide]),
        NamedGroup(id="three", title="Three", blocks=[pinned]),
    ]
    blocks: dict[str, HydratedBlock] = {
        "text_one": long_prose("text_one", "One text."),
        "scores": table,
        "pinned": source_table(pinned, sources, "en"),
    }
    settings = LookSettings(appendix="three")
    report = hydrated_of(groups, blocks, sources, methods, title="Study", settings=settings)
    return with_settings(report, look, settings)


def page_body_lines(
    lines: Sequence[tuple[str, int, float]], report: HydratedReport, page: int, pages: int
) -> list[str]:
    """The lines of a page other than its header, footer and page number."""
    ignored = {
        report.document.title,
        report.words.appendix,
        LETTERHEAD.brand.name,
        f"{report.words.version} {report.seq}",
        f"{page} / {pages}",
    }
    if report.look.name == "briefing":
        ignored.update({report.about, f"{page:02d}"})
    return [text for text, at, _ in lines if at == page and text.strip() and text not in ignored]


def page_has_body(
    words: Sequence[tuple[int, float, float, float, float, str]],
    report: HydratedReport,
    page: int,
    pages: int,
) -> bool:
    """Whether the page carries a word other than its header, footer and page number."""
    excluded_from = [
        report.document.title,
        report.words.appendix,
        report.words.version,
        LETTERHEAD.brand.name,
        str(report.seq),
        str(page),
        str(pages),
    ]
    if report.look.name == "briefing":
        excluded_from.extend([f"{page:02d}", f"{pages:02d}"])
    excluded = set(re.findall(r"[^\W_]+", " ".join(excluded_from)))
    return any(
        at == page
        and re.search(r"[^\W_]", word)
        and word not in excluded
        and not (report.look.name == "briefing" and _y1 > A4_HEIGHT - PAGE_MARGINS["briefing"][3])
        for at, _x1, _y1, _x2, _y2, word in words
    )


@pytest.mark.parametrize("look", held_looks())
@pytest.mark.parametrize("language", ["en", "es"])
def test_an_appendix_letters_its_sections_its_contents_and_its_figures(
    tmp_path: Path, look: str, language: Language
) -> None:
    report = appendix_report(look, language=language)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = printed_lines(folder, report)
    pages = pages_of(folder, report)
    assert [text for text in headings(folder, report) if text != report.words.contents] == [
        "1 One",
        "2 Two",
        "A Three",
        "B Four",
    ]
    heading = "A Three"
    appendix_page = max(at for text, at, _ in lines if text == heading)
    assert appendix_page > 1
    assert pages > appendix_page
    assert [at for text, at, _ in lines if text == heading and at < appendix_page]
    for text in ("A Three", "B Four"):
        assert sum(1 for value, _, _ in lines if value == text) == 2
    found = captions(folder, report)
    assert any(caption.startswith(f"{report.words.table} A.1 ") for caption in found)
    assert any(caption.startswith(f"{report.words.figure} A.2 ") for caption in found)
    title = report.document.title
    appendix_word = {"en": "Appendix", "es": "Anexo"}[language]
    assert report.words.appendix == appendix_word
    if look in ("briefing", "sheet"):
        placed = styled_lines(folder, report)
        for page in range(2, appendix_page):
            header = [one["text"] for one in placed if one["page"] == page and one["y"] < 68]
            assert title in header
            assert appendix_word not in header
        for page in range(appendix_page, pages + 1):
            header = [one["text"] for one in placed if one["page"] == page and one["y"] < 68]
            assert appendix_word in header
            assert title not in header
    else:
        for page in range(2, appendix_page):
            on_page = [text for text, at, _ in lines if at == page]
            assert title in on_page
            assert appendix_word not in on_page
        for page in range(appendix_page, pages + 1):
            on_page = [text for text, at, _ in lines if at == page]
            assert appendix_word in on_page
            assert title not in on_page
    assert page_body_lines(lines, report, appendix_page, pages)[0] == heading


@pytest.mark.parametrize("look", held_looks())
def test_only_the_first_appendix_section_starts_a_page(tmp_path: Path, look: str) -> None:
    groups = [
        NamedGroup(
            id=ident,
            title=title,
            blocks=[NarrativeBlock(id=f"text_{ident}", body=f"{title} text.")],
        )
        for ident, title in (("one", "One"), ("two", "Two"), ("three", "Three"))
    ]
    blocks: dict[str, HydratedBlock] = {
        f"text_{ident}": long_prose(f"text_{ident}", f"{title} text.")
        for ident, title in (("one", "One"), ("two", "Two"), ("three", "Three"))
    }
    settings = LookSettings(appendix="two")
    report = hydrated_of(
        groups, blocks, [source("base")], {GWP.id: GWP}, title="Study", settings=settings
    )
    report = with_settings(report, look, settings)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = printed_lines(folder, report)
    pages = pages_of(folder, report)
    starts = [
        page
        for page in range(1, pages + 1)
        if page_body_lines(lines, report, page, pages)[:1] == ["A Two"]
    ]
    assert len(starts) == 1
    body = page_body_lines(lines, report, starts[0], pages)
    assert "B Three" in body
    assert body.index("A Two") < body.index("B Three")


@pytest.mark.parametrize("look", held_looks())
def test_an_appendix_at_the_first_section_starts_no_blank_page(tmp_path: Path, look: str) -> None:
    report = appendix_report(look, appendix="one")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = printed_lines(folder, report)
    words, pages = pdf_words(folder, report)
    for page in range(1, pages + 1):
        assert page_has_body(words, report, page, pages)
    assert any(text == "A One" for text, _, _ in lines)


@pytest.mark.parametrize("look", held_looks())
def test_an_appendix_after_a_wide_table_stands_upright_with_no_blank_page(
    tmp_path: Path, look: str
) -> None:
    report = wide_appendix_report(look)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = printed_lines(folder, report)
    words, _ = pdf_words(folder, report)
    images = page_images(folder, report)
    pages = len(images)
    for page in range(1, pages + 1):
        assert page_has_body(words, report, page, pages)
    appendix_page = max(at for text, at, _ in lines if text == "A Three")
    width, height = struct.unpack(">II", images[appendix_page - 1][16:24])
    assert width < height


@pytest.mark.parametrize("look", held_looks())
def test_the_appendix_and_section_page_make_one_break(tmp_path: Path, look: str) -> None:
    with_appendix = appendix_report(look, section_page=True)
    without = appendix_report(look, appendix=None, section_page=True)
    folder = typeset_folder(with_appendix, LETTERHEAD, {}, tmp_path / "with")
    baseline = typeset_folder(without, LETTERHEAD, {}, tmp_path / "without")
    words, pages = pdf_words(folder, with_appendix)
    assert pages == pages_of(baseline, without)
    for page in range(1, pages + 1):
        assert page_has_body(words, with_appendix, page, pages)


@pytest.mark.parametrize("look", held_looks())
def test_no_appendix_draws_the_bytes_of_the_settings_unstated(look: str) -> None:
    base = appendix_report(look, appendix=None)
    named = appendix_report(look, appendix="missing")
    assert typeset_report(named, LETTERHEAD, {}) == typeset_report(base, LETTERHEAD, {})


def text_styles(folder: Path, report: HydratedReport) -> list[dict]:
    """Every line of text with its page, place, size, fill, weight and font."""
    source = folder / "report.typ"
    rule = (
        '#show regex(".+"): it => context { metadata((text: it.text, page: here().page(), '
        "x: here().position().x.pt(), y: here().position().y.pt(), "
        "width: measure(it).width.pt(), size: text.size.pt(), fill: text.fill, "
        "weight: str(text.weight), height: measure(it).height.pt(), "
        "font: text.font, tracking: text.tracking)); it }\n"
    )
    source.write_text(rule + source.read_text(encoding="utf-8"), encoding="utf-8")
    return [
        entry
        for entry in queried(folder, report, "metadata", "value")
        if isinstance(entry, dict) and "text" in entry
    ]


def text_boxes(folder: Path, report: HydratedReport) -> list[dict]:
    """Every line of text with its page, left edge, width, size, cap top and baseline."""
    source = folder / "report.typ"
    rule = (
        '#show regex(".+"): it => box({\n'
        "  it\n"
        "  context {\n"
        "    let pos = here().position()\n"
        "    metadata((text: it.text, page: here().page(), "
        "x: pos.x.pt(), baseline: pos.y.pt(), width: measure(it).width.pt(), "
        "size: text.size.pt(), weight: str(text.weight), "
        'top: (pos.y - measure(text(top-edge: "cap-height", '
        'bottom-edge: "baseline", it)).height).pt()))\n'
        "  }\n"
        "})\n"
    )
    source.write_text(rule + source.read_text(encoding="utf-8"), encoding="utf-8")
    return [
        entry
        for entry in queried(folder, report, "metadata", "value")
        if isinstance(entry, dict) and "text" in entry
    ]


def nine_page_sheet_report() -> HydratedReport:
    """Seven sections on the engineering sheet, one holding a landscape wide table."""
    wide = of_a_wide_table()
    wide_block = wide.document.groups[0].blocks[0]
    wide_table = wide.blocks["scores"]
    groups: list[NamedGroup] = []
    blocks: dict[str, HydratedBlock] = {}
    for index in range(6):
        block = NarrativeBlock(id=f"passage_{index}", body="A passage.")
        groups.append(NamedGroup(id=f"group_{index}", title=f"Section {index + 1}", blocks=[block]))
        blocks[block.id] = sentence_narrative(block.id, "A passage.")
    groups.append(NamedGroup(id="wide", title="Wide", blocks=[wide_block]))
    blocks["scores"] = wide_table
    methods = {one.id: one for one in WIDE_INDICATORS}
    settings = LookSettings(contents=False, section_page=True)
    report = hydrated_of(groups, blocks, wide.sources, methods, settings=settings)
    return in_look(report, "sheet")


def test_the_sheet_frame_closes_on_every_page_of_nine_with_a_landscape_page(
    tmp_path: Path,
) -> None:
    report = nine_page_sheet_report()
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    sizes = page_sizes(folder, report)
    assert len(sizes) == 9
    assert sum(1 for width, height in sizes if width > height) == 1
    pages = report_svg_shapes(folder, report)
    svg = svg_pages(folder, report)
    for page, shapes in sorted(pages.items()):
        landscape = sizes[page - 1][0] > sizes[page - 1][1]
        width, height = (A4_HEIGHT, A4_WIDTH) if landscape else (A4_WIDTH, A4_HEIGHT)
        assert any(
            shape.fill.lower() == "#ffffff"
            and abs(shape.left) <= 0.1
            and abs(shape.top) <= 0.1
            and abs(shape.right - width) <= 0.5
            and abs(shape.bottom - height) <= 0.5
            for shape in shapes
        ), page
        found = [
            shape
            for shape in shapes
            if shape.fill == "none"
            and shape.stroke.lower() == "#142234"
            and abs(shape.left - 27.5) <= 0.3
            and abs(shape.right - (width - 27.5)) <= 0.3
            and abs(shape.top - 27.0) <= 0.3
            and abs(shape.bottom - (height - 27.0)) <= 0.3
        ]
        assert len(found) == 1, (page, landscape)
        assert re.search(
            r'<path fill="none" stroke="#142234" stroke-width="0.8"[^>]*d="[^"]*Z',
            svg[page - 1],
        ), page


@pytest.mark.parametrize(
    ("accent", "ink"),
    [("#ffe680", "#14171f"), ("#cdee62", "#14171f"), ("#101010", "#ffffff")],
)
def test_the_sheet_head_third_cell_is_the_stated_accent_with_its_ink(
    tmp_path: Path, accent: str, ink: str
) -> None:
    report = with_settings(hydrated_of([], {}, [], {}), "sheet", LookSettings(accent=accent))
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    cells = [
        shape
        for shape in shapes
        if shape.fill.lower() == accent
        and abs((shape.right - shape.left) - 74.0) <= 0.3
        and abs((shape.bottom - shape.top) - 41.0) <= 0.3
    ]
    assert len(cells) == 1
    cell = cells[0]
    assert cell.top == pytest.approx(27.0, abs=0.3)
    assert cell.right == pytest.approx(A4_WIDTH - 27.5, abs=0.5)
    styles = text_styles(folder, report)
    [number] = [entry for entry in styles if entry["text"] == "1 / 1"]
    assert number["fill"] == f'rgb("{ink}")'
    assert number["size"] == pytest.approx(9.5, abs=0.01)
    assert number["font"] == "liberation mono"


@pytest.mark.parametrize(
    ("primary", "ink"),
    [("#ffe680", "#14171f"), ("#cdee62", "#14171f"), ("#101010", "#ffffff")],
)
def test_the_sheet_head_first_cell_is_the_stated_primary_with_its_ink(
    tmp_path: Path, primary: str, ink: str
) -> None:
    report = with_settings(hydrated_of([], {}, [], {}), "sheet", LookSettings(primary=primary))
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    cells = [
        shape
        for shape in shapes
        if shape.fill.lower() == primary
        and abs((shape.right - shape.left) - 160.0) <= 0.3
        and abs((shape.bottom - shape.top) - 41.0) <= 0.3
    ]
    assert len(cells) == 1
    styles = text_styles(folder, report)
    [brand] = [entry for entry in styles if entry["text"] == "Kimel Tech SpA"]
    assert brand["fill"] == f'rgb("{ink}")'


def test_the_sheet_head_puts_a_logo_on_white_before_the_name_in_ink(tmp_path: Path) -> None:
    letterhead = Letterhead(brand=LETTERHEAD.brand, logo=png())
    report = in_look(hydrated_of([], {}, [], {}), "sheet")
    folder = typeset_folder(report, letterhead, {}, tmp_path / "work")
    styles = text_styles(folder, report)
    [brand] = [entry for entry in styles if entry["text"] == "Kimel Tech SpA"]
    assert brand["fill"] == 'rgb("#142234")'
    assert brand["x"] >= 27.5 + 10.0
    shapes = report_svg_shapes(folder, report)[1]
    cells = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#ffffff"
        and abs((shape.right - shape.left) - 160.0) <= 0.3
        and abs((shape.bottom - shape.top) - 41.0) <= 0.3
    ]
    assert len(cells) == 1
    assert not any(
        shape.fill.lower() == "#3a5680"
        and abs((shape.right - shape.left) - 160.0) <= 0.3
        and abs((shape.bottom - shape.top) - 41.0) <= 0.3
        for shape in shapes
    )
    [logo] = red_boxes(page_images(folder, report)[0])
    assert logo[0] >= 27.5
    assert logo[0] + logo[2] <= 27.5 + 160.0
    assert logo[1] >= 27.0 and logo[1] + logo[3] <= 68.0


def test_a_sheet_brand_mark_centres_its_logo_and_name_in_the_masthead_cell(
    tmp_path: Path,
) -> None:
    letterhead = Letterhead(brand=LETTERHEAD.brand, logo=png())
    report = in_look(recorded(), "sheet")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    pages = page_images(folder, report)
    shapes_folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "shapes")
    shapes = report_svg_shapes(shapes_folder, report)
    for page in (1, 2):
        [cell] = [
            shape
            for shape in shapes[page]
            if shape.fill.lower() == "#ffffff"
            and abs((shape.right - shape.left) - 160.0) <= 0.3
            and abs((shape.bottom - shape.top) - 41.0) <= 0.3
        ]
        [logo] = head_logo_boxes(pages[page - 1])
        [name] = [one for one in boxes if one["page"] == page and one["text"] == "Kimel Tech SpA"]
        cell_middle = cell.middle[1]
        logo_middle = logo[1] + logo[3] / 2
        name_middle = (float(name["top"]) + float(name["baseline"])) / 2
        assert abs(logo_middle - cell_middle) <= 0.5
        assert abs(name_middle - cell_middle) <= 0.5


def test_the_sheet_head_prints_the_brand_on_the_primary_and_the_about_on_paper(
    tmp_path: Path,
) -> None:
    report = in_look(hydrated_of([], {}, [], {}), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    cells = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#3a5680"
        and abs((shape.right - shape.left) - 160.0) <= 0.3
        and abs((shape.bottom - shape.top) - 41.0) <= 0.3
    ]
    assert len(cells) == 1
    assert cells[0].left == pytest.approx(27.5, abs=0.3)
    styles = text_styles(folder, report)
    [brand] = [entry for entry in styles if entry["text"] == "Kimel Tech SpA"]
    assert brand["size"] == pytest.approx(13.0, abs=0.01)
    assert brand["weight"] == "bold"
    assert brand["fill"] == 'rgb("#ffffff")'
    assert brand["font"] == "lato"
    assert any(
        entry["font"] == "liberation mono"
        and entry["size"] == pytest.approx(8.0, abs=0.01)
        and entry["fill"] == 'rgb("#142234")'
        for entry in styles
        if entry["text"].strip() and entry["text"] != "1 / 1"
    )
    [about] = [
        entry
        for entry in styles
        if entry["page"] == 1
        and entry["font"] == "liberation mono"
        and entry["size"] == pytest.approx(8.0, abs=0.01)
        and entry["y"] < 68
    ]
    assert about["text"] == report.about


@pytest.mark.parametrize("length", [140, 400])
def test_a_long_sheet_title_stays_inside_the_frame_in_the_head_and_the_foot(
    tmp_path: Path, length: int
) -> None:
    title = "X" * length
    base = of_a_wide_table()
    report = in_look(
        base.model_copy(update={"document": base.document.model_copy(update={"title": title})}),
        "sheet",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    words, pages = pdf_words(folder, report)
    assert pages >= 2
    sizes = page_sizes(folder, report)
    found = [(page, x1, y1, x2, y2) for page, x1, y1, x2, y2, word in words if "X" in word]
    assert found
    head = {(page, round(y1, 1)) for page, _x1, y1, _x2, y2 in found if page >= 2 and y2 <= 88}
    foot = {
        (page, round(y1, 1))
        for page, _x1, y1, _x2, _y2 in found
        if y1
        >= (
            (A4_HEIGHT, A4_WIDTH)
            if sizes[page - 1][0] > sizes[page - 1][1]
            else (A4_WIDTH, A4_HEIGHT)
        )[1]
        - 65
    }
    assert head and foot
    assert any("…" in word for page, _x1, _y1, _x2, _y2, word in words if page == 1)
    styles = text_styles(folder, report)
    foot = [entry for entry in styles if entry["page"] == 1 and "…" in entry["text"]]
    assert foot
    for entry in foot:
        assert entry["font"] == "lato"
        assert entry["size"] == pytest.approx(9.0, abs=0.01)
        assert entry["weight"] == "bold"
        assert entry["fill"] == 'rgb("#142234")'
    head = [
        entry
        for entry in styles
        if entry["page"] >= 2
        and entry["y"] < 90
        and entry["font"] == "liberation mono"
        and "X" in entry["text"]
    ]
    assert head and all(entry["size"] == pytest.approx(7.0, abs=0.01) for entry in head)
    for entry in head:
        assert entry["x"] >= 27.5 + 160.0
    for page, x1, y1, x2, y2 in found:
        landscape = sizes[page - 1][0] > sizes[page - 1][1]
        width, height = (A4_HEIGHT, A4_WIDTH) if landscape else (A4_WIDTH, A4_HEIGHT)
        assert x1 >= 27.5 - 1.0, (page, x1, y1)
        assert x2 <= width - 27.5 + 1.0, (page, x2, y1)
        if page >= 2 and y2 <= 88:
            assert x2 <= width - 27.5 - 74.0 + 1.0, (page, x2, y1)
        assert y1 >= 27.0 - 1.0, (page, y1)
        assert y2 <= height - 27.0 + 1.0, (page, y2)


def test_the_sheet_head_with_no_name_and_no_logo_is_a_narrow_primary_cell(
    tmp_path: Path,
) -> None:
    letterhead = Letterhead(brand=Brand(name="", primary="#3a5680", accent="#2d5ca2"), logo=None)
    report = in_look(hydrated_of([], {}, [], {}), "sheet")
    folder = typeset_folder(report, letterhead, {}, tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    cells = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#3a5680"
        and abs((shape.bottom - shape.top) - 41.0) <= 0.3
        and (shape.right - shape.left) <= 30.0
    ]
    assert len(cells) == 1
    cell = cells[0]
    assert cell.right - cell.left == pytest.approx(24.0, abs=0.3)
    assert cell.left == pytest.approx(27.5, abs=0.3)


def test_the_sheet_section_title_stands_in_a_dark_band_across_the_frame(
    tmp_path: Path,
) -> None:
    group = NamedGroup(id="findings", title="Findings", description="Some description", blocks=[])
    report = in_look(hydrated_of([group], {}, [source("base")], {GWP.id: GWP}), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    styles = text_styles(folder, report)
    [heading] = [
        entry
        for entry in styles
        if entry["text"] == "1 Findings" and entry["size"] == pytest.approx(12.0, abs=0.01)
    ]
    assert heading["size"] == pytest.approx(12.0, abs=0.01)
    assert heading["weight"] == "bold"
    assert heading["fill"] == 'rgb("#ffffff")'
    [description] = [entry for entry in styles if entry["text"] == "Some description"]
    assert description["fill"] == 'rgb("#46566b")'
    shapes = report_svg_shapes(folder, report)[heading["page"]]
    bands = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#142234"
        and abs((shape.bottom - shape.top) - 28.0) <= 0.3
        and abs(shape.left - 27.5) <= 0.3
        and abs(shape.right - (A4_WIDTH - 27.5)) <= 0.5
        and shape.top <= heading["y"] <= shape.bottom
    ]
    assert len(bands) == 1
    assert description["y"] >= bands[0].bottom
    assert description["page"] == heading["page"]


def test_the_sheet_without_an_opening_puts_its_cover_fields_at_the_page_foot(
    tmp_path: Path,
) -> None:
    base = with_cover(of_a_headline())
    report = in_look(
        base.model_copy(
            update={
                "document": base.document.model_copy(update={"description": "Cover description."})
            }
        ),
        "sheet",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    styles = text_styles(folder, report)
    [description] = [entry for entry in styles if entry["text"] == "Cover description."]
    assert description["page"] == 1
    assert description["size"] == pytest.approx(12.0, abs=0.01)
    assert description["fill"] == 'rgb("#46566b")'
    label_lines: list[dict] = []
    for label in ("CLIENTE", "AUTOR", "VERSIÓN", "FECHA"):
        [found] = [entry for entry in styles if entry["text"] == label and entry["page"] == 1]
        assert found["size"] == pytest.approx(7.5, abs=0.01)
        assert found["font"] == "liberation mono"
        assert found["fill"] == 'rgb("#3a5680")'
        assert found["tracking"] == "0.6pt"
        label_lines.append(found)
    value_lines: list[dict] = []
    for value in ("Cliente de prueba", "Carlos Gaete-Morales", "3", "Diciembre 2026"):
        [found] = [entry for entry in styles if entry["text"] == value and entry["page"] == 1]
        assert found["size"] == pytest.approx(9.5, abs=0.01)
        assert found["weight"] == "bold"
        assert found["fill"] == 'rgb("#142234")'
        value_lines.append(found)
    assert len({round(entry["y"], 2) for entry in label_lines}) == 1
    assert len({round(entry["y"], 2) for entry in value_lines}) == 1
    for label, value in zip(label_lines, value_lines, strict=True):
        assert label["y"] < value["y"]
        assert label["x"] == pytest.approx(value["x"])
    assert min(entry["y"] for entry in value_lines) > A4_HEIGHT - 120
    lines = printed_lines(folder, report)
    assert pages_of(folder, report) == 2
    for word in ("Contenido", "1 Findings", "4,467"):
        assert any(line == word and page == 2 for line, page, _size in lines)


@pytest.mark.parametrize(("length", "points"), [(20, 30), (90, 24), (150, 20)])
def test_the_sheet_title_steps_down_from_30_to_24_and_20(
    tmp_path: Path, length: int, points: int
) -> None:
    title = ("litio iii " * 15)[: length - 1] + "i"
    report = in_look(hydrated_of([], {}, [], {}, title=title), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    assert (title, 1, points) in printed_lines(folder, report)
    styles = text_styles(folder, report)
    assert any(
        entry["page"] == 1
        and entry["size"] == pytest.approx(points, abs=0.01)
        and entry["weight"] == "bold"
        and entry["font"] == "lato"
        and entry["fill"] == 'rgb("#142234")'
        for entry in styles
    )


def test_the_sheet_chart_style_sets_its_marks_and_captions(tmp_path: Path) -> None:
    letterhead = Letterhead(brand=Brand(primary="#ffe680"), logo=None)
    report = in_look(recorded(), "sheet")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    source = folder / "style.typ"
    source.write_text(
        '#import "look.typ": chart-style\n'
        '#let data = json("report.json")\n'
        "#context [#metadata((\n"
        "  bar: chart-style(data).bar.to-hex(),\n"
        "  rise: chart-style(data).rise.to-hex(),\n"
        "  fall: chart-style(data).fall.to-hex(),\n"
        "  share: chart-style(data).share-fill.to-hex(),\n"
        "  base: chart-style(data).base-fill.to-hex(),\n"
        "  track: chart-style(data).track.to-hex(),\n"
        "  rule: chart-style(data).rule.to-hex(),\n"
        "  ink: chart-style(data).ink.to-hex(),\n"
        "  muted: chart-style(data).muted.to-hex(),\n"
        "  axis: chart-style(data).axis.to-hex(),\n"
        "  paper: chart-style(data).paper.to-hex(),\n"
        "  interval-mark: chart-style(data).interval-mark.to-hex(),\n"
        "  bin: chart-style(data).bin.to-hex(),\n"
        "  figure-weight: chart-style(data).figure-weight,\n"
        "  bar-radius: chart-style(data).bar-radius.pt(),\n"
        "  track-radius: chart-style(data).bar-track-radius.pt(),\n"
        "  radius: chart-style(data).radius.pt(),\n"
        "  bar-height: chart-style(data).bar-height.pt(),\n"
        "  track-height: chart-style(data).bar-track-height.pt(),\n"
        "  caption-above: chart-style(data).caption-above,\n"
        "  caption-font: chart-style(data).caption-title-font,\n"
        "  caption-size: chart-style(data).caption-title-size.pt(),\n"
        "  caption-line-size: chart-style(data).caption-line-size.pt(),\n"
        "  room: chart-style(data).room.pt(),\n"
        "  body-width: chart-style(data).body-width.pt(),\n"
        "  credit-stroke: repr(chart-style(data).credit-stroke),\n"
        "  fall-stroke: repr(chart-style(data).fall-stroke),\n"
        "  point-stroke: repr(chart-style(data).point-stroke),\n"
        "  reported-line: repr(chart-style(data).reported-line),\n"
        "  separate-stroke: repr(chart-style(data).separate-stroke),\n"
        ")) <style>]\n",
        encoding="utf-8",
    )
    answer = typst.query(
        str(source), "<style>", field="value", format="json", **bound(folder, report)
    )
    assert isinstance(answer, str)
    [style] = json.loads(answer)
    assert style["bar"] == "#786c3c"
    assert style["rise"] == "#786c3c"
    assert style["fall"] == "#142234"
    assert style["share"] == "#142234"
    assert style["base"] == "#edf3f8"
    assert style["track"] == "#edf3f8"
    assert style["rule"] == "#a0b0bf"
    assert style["ink"] == "#142234"
    assert style["muted"] == "#46566b"
    assert style["axis"] == "#46566b"
    assert style["paper"] == "#ffffff"
    assert style["interval-mark"] == "#786c3c"
    assert style["bin"] == "#786c3c"
    assert style["figure-weight"] == "bold"
    assert style["bar-radius"] == pytest.approx(0.0)
    assert style["track-radius"] == pytest.approx(0.0)
    assert style["radius"] == pytest.approx(0.0)
    assert style["track-height"] == pytest.approx(style["bar-height"])
    assert style["caption-above"] is False
    assert style["caption-font"] == "Liberation Serif"
    assert style["caption-size"] == pytest.approx(20.0)
    assert style["caption-line-size"] == pytest.approx(8.0)
    assert style["room"] == pytest.approx(A4_HEIGHT - 164.0, abs=0.1)
    assert style["body-width"] == pytest.approx(A4_WIDTH - 80.0, abs=0.1)
    assert "#142234" in style["credit-stroke"]
    assert "#142234" in style["fall-stroke"]
    assert "#786c3c" in style["point-stroke"]
    assert "#786c3c" in style["reported-line"]
    assert "#786c3c" in style["separate-stroke"]
    for key in ("credit", "fall-fill"):
        hatch = folder / f"{key}.typ"
        hatch.write_text(
            '#import "look.typ": chart-style\n'
            '#let data = json("report.json")\n'
            f"#rect(width: 10pt, height: 10pt, fill: chart-style(data).{key})\n",
            encoding="utf-8",
        )
        drawn = typst.compile(str(hatch), format="svg", **bound(folder, report)).decode("utf-8")
        assert "<pattern" in drawn and 'stroke="#142234"' in drawn, key


def test_the_sheet_sets_lato_ten_point_unjustified_unhyphenated_prose(tmp_path: Path) -> None:
    report = in_look(hydrated_of([], {}, [], {}), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    source = (folder / "look.typ").read_text(encoding="utf-8")
    assert "#let body-size = 10pt" in source
    assert 'set text(font: "Lato",' in source
    assert "size: body-size" in source
    assert (
        "    fill: ink,\n    hyphenate: false,\n  )\n  set par(justify: false, leading: 0.6em)"
        in source
    )
    assert "set par(justify: false, leading: 0.6em)" in source
    assert 'top-edge: "cap-height"' in source
    assert 'bottom-edge: "baseline"' in source


def test_the_sheet_foot_lines_marks_and_version_stand_under_the_frame(tmp_path: Path) -> None:
    report = in_look(of_a_headline(), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pages = pages_of(folder, report)
    styles = text_styles(folder, report)
    [title] = [
        entry
        for entry in styles
        if entry["text"] == "Study" and entry["page"] == 1 and entry["y"] > A4_HEIGHT - 100
    ]
    assert title["x"] == pytest.approx(40.0, abs=0.1)
    assert title["size"] == pytest.approx(9.0, abs=0.01)
    assert title["weight"] == "bold"
    assert title["font"] == "lato"
    assert title["fill"] == 'rgb("#142234")'
    [version] = [entry for entry in styles if entry["text"] == "versión 2" and entry["page"] == 1]
    assert version["size"] == pytest.approx(8.0, abs=0.01)
    assert version["font"] == "liberation mono"
    assert version["fill"] == 'rgb("#46566b")'
    assert version["x"] > A4_WIDTH / 2
    assert version["x"] + version["width"] == pytest.approx(A4_WIDTH - 40.0, abs=0.5)
    shapes = report_svg_shapes(folder, report)[1]
    lines = [
        shape
        for shape in shapes
        if shape.fill == "none"
        and shape.stroke.lower() == "#142234"
        and abs(shape.top - (A4_HEIGHT - 27.0 - 38.0)) <= 0.3
        and abs(shape.bottom - (A4_HEIGHT - 27.0 - 38.0)) <= 0.3
        and abs(shape.left - 27.5) <= 0.3
        and abs(shape.right - (A4_WIDTH - 27.5)) <= 0.3
    ]
    assert len(lines) == 1
    assert len(queried(folder, report, "<ecosemantic-version>")) == pages
    assert queried(folder, report, "<ecosemantic-draft-mark>") == []

    draft = in_look(of_an_unavailable_study(), "sheet")
    draft_folder = typeset_folder(draft, LETTERHEAD, {}, tmp_path / "draft")
    draft_pages = pages_of(draft_folder, draft)
    assert len(queried(draft_folder, draft, "<ecosemantic-draft-mark>")) == draft_pages
    versions = [text_of(one) for one in queried(draft_folder, draft, "<ecosemantic-version>")]
    assert len(versions) == draft_pages
    assert all(version.startswith("Draft · version ") for version in versions)


@pytest.mark.parametrize("words", [3, 31, 84, 123, 195])
def test_the_sheet_section_heading_stays_with_its_first_item(tmp_path: Path, words: int) -> None:
    report = in_look(editorial_prose(words), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    lines = styled_lines(folder, report)
    for section in report.sections:
        heading = f"{section.number} {section.title}"
        [page] = [max(one["page"] for one in lines if one["text"] == heading and one["page"] > 1)]
        assert any(one["page"] == page and one["text"] == section.description for one in lines)
        caption = section.items[0].caption
        assert any(one["page"] == page and one["text"] == caption for one in lines)


OPENING_VARIANTS = (
    ("recorded", (), ("headline", "facts", "image")),
    ("no headline", ("result",), ("image",)),
    ("no graph", ("model",), ("headline", "facts", "image")),
    ("no image", ("photo",), ("headline", "facts")),
    ("no headline no graph", ("result", "model"), ("image",)),
    ("no headline no image", ("result", "photo"), ()),
    ("no graph no image", ("model", "photo"), ("headline", "facts")),
    ("prose alone", None, ()),
)

SHEET_CELL_WEIGHTS = {
    (): (),
    ("headline", "facts", "image"): (38.0, 32.0, 30.0),
    ("headline", "facts"): (54.0, 46.0),
    ("headline", "image"): (56.0, 44.0),
    ("headline",): (100.0,),
    ("image",): (100.0,),
}


def opening_variant(
    name: str, dropped: tuple[str, ...] | None, look: str = "sheet"
) -> tuple[HydratedReport, dict[str, bytes]]:
    if dropped is None:
        block = NarrativeBlock(id="read", body="Opening prose.")
        report = hydrated_of(
            [NamedGroup(id="opening", title="Opening", place="opening", blocks=[block])],
            {"read": long_prose("read", "Opening prose.")},
            [source("base")],
            {GWP.id: GWP},
        )
        return in_look(report, look), {}
    base = recorded()
    assert base.opening is not None
    opening = base.opening.model_copy(
        update={"items": [item for item in base.opening.items if item.id not in dropped]}
    )
    return in_look(base.model_copy(update={"opening": opening}), look), recorded_images()


def assert_sheet_opening_clean(folder: Path, report: HydratedReport) -> list[dict]:
    sizes = page_sizes(folder, report)
    words, pages = pdf_words(folder, report)
    assert pages == len(sizes)
    for page, x1, y1, x2, y2, word in words:
        landscape = sizes[page - 1][0] > sizes[page - 1][1]
        width, height = (A4_HEIGHT, A4_WIDTH) if landscape else (A4_WIDTH, A4_HEIGHT)
        assert x1 >= 27.5 - 1.0, (page, word, x1)
        assert x2 <= width - 27.5 + 1.0, (page, word, x2)
        assert y1 >= 27.0 - 1.0, (page, word, y1)
        assert y2 <= height - 27.0 + 1.0, (page, word, y2)
    marks = placed_words(folder, report, "[0-9A-Za-z,.%−-]+")
    for index, first in enumerate(marks):
        for second in marks[index + 1 :]:
            if first["page"] != 1 or second["page"] != 1:
                continue
            overlap_x = min(first["x"] + first["width"], second["x"] + second["width"]) - max(
                first["x"], second["x"]
            )
            overlap_y = min(first["y"], second["y"]) - max(
                first["y"] - first["height"], second["y"] - second["height"]
            )
            assert overlap_x <= 0.05 or overlap_y <= 0.05, (first, second)
    return marks


@pytest.mark.parametrize(("name", "dropped", "cells"), OPENING_VARIANTS)
def test_sheet_openings_with_a_missing_part_draw_no_empty_cell_and_stay_inside_the_frame(
    tmp_path: Path,
    name: str,
    dropped: tuple[str, ...] | None,
    cells: tuple[str, ...],
) -> None:
    report, images = opening_variant(name, dropped)
    folder = typeset_folder(report, LETTERHEAD, images, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    values = queried(folder, report, "<ecosemantic-sheet-cell>", "value")
    found = [value["sheet_cell"] for value in values]
    assert found == list(cells), name
    weights = SHEET_CELL_WEIGHTS[cells]
    total = sum(weights)
    frame_width = A4_WIDTH - 55.0
    for kind, weight, value in zip(cells, weights, values, strict=True):
        assert kind == value["sheet_cell"]
        assert value["width"] == pytest.approx(frame_width * weight / total, abs=0.3)
        assert value["height"] > 10.0
        assert value["height"] >= value["content_height"] + 20.0 - 0.1
    shapes = report_svg_shapes(folder, report)[1]
    for kind, value in zip(cells, values, strict=True):
        if kind not in ("headline", "facts"):
            continue
        expected = "#edf3f8" if kind == "headline" else "#ffffff"
        assert any(
            shape.fill.lower() == expected
            and shape.stroke == "none"
            and abs((shape.right - shape.left) - value["width"]) <= 0.3
            and abs((shape.bottom - shape.top) - value["height"]) <= 0.3
            for shape in shapes
        ), (name, kind)
    horizontal = [
        shape
        for shape in shapes
        if shape.fill == "none"
        and shape.stroke.lower() == "#142234"
        and abs(shape.top - shape.bottom) <= 0.1
        and abs((shape.right - shape.left) - frame_width) <= 0.5
    ]
    assert len(horizontal) == (4 if cells else 2), name
    if cells:
        row_height = values[0]["height"]
        vertical = [
            shape
            for shape in shapes
            if shape.fill == "none"
            and shape.stroke.lower() == "#142234"
            and abs(shape.left - shape.right) <= 0.1
            and abs((shape.bottom - shape.top) - row_height) <= 0.6
        ]
        assert len(vertical) == len(cells) - 1, name
    marks = assert_sheet_opening_clean(folder, report)
    if cells == ("headline",):
        headline = report.blocks["result"]
        assert headline.facts
        [number] = [mark for mark in marks if mark["word"] == headline.printed]
        [label] = [mark for mark in marks if mark["word"] == headline.facts[0].label.split()[0]]
        assert label["x"] > number["x"] + number["width"]


def sheet_opening_of(
    report: HydratedReport, language: Language = "en", look: str = "sheet"
) -> HydratedReport:
    group = report.document.groups[0]
    opening = NamedGroup(id="opening", title="Opening", place="opening", blocks=list(group.blocks))
    return in_look(
        hydrated_of(
            [opening],
            report.blocks,
            report.sources,
            {GWP.id: GWP},
            title=report.document.title,
            language=language,
            boundaries=report.check.boundaries,
        ),
        look,
    )


def sheet_special_opening(name: str, look: str = "sheet") -> HydratedReport:
    if name == "twenty stages":
        return long_opening(look)
    if name == "listed graph":
        return sheet_opening_of(of_a_listed_graph(), look=look)
    if name == "negative headline":
        return sheet_opening_of(of_a_headline_with_a_credit(["D"]), look=look)
    base = of_a_headline("en")
    answered = base.blocks["result"]
    if name == "forty letter unit":
        answered = answered.model_copy(update={"unit": "X" * 40})
    if name == "two hundred letter fact":
        answered = answered.model_copy(
            update={"facts": [PrintedFact(label="Fact", value="Y" * 200)]}
        )
    group = NamedGroup(
        id="opening",
        title="Opening",
        place="opening",
        blocks=list(base.document.groups[0].blocks),
    )
    return in_look(
        hydrated_of(
            [group],
            {"result": answered},
            base.sources,
            {GWP.id: GWP},
            title="Study",
            language="en",
        ),
        look,
    )


@pytest.mark.parametrize(
    "name",
    [
        "twenty stages",
        "listed graph",
        "negative headline",
        "forty letter unit",
        "two hundred letter fact",
    ],
)
def test_sheet_special_openings_typeset_clean_inside_the_frame(tmp_path: Path, name: str) -> None:
    report = sheet_special_opening(name)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    words, pages = pdf_words(folder, report)
    assert pages == len(page_sizes(folder, report))
    text = " ".join(word for *_, word in words).replace("\u200b", "")
    compact = "".join(text.split())
    assert_sheet_opening_clean(folder, report)
    if name == "negative headline":
        headline = report.blocks["result"]
        assert headline.separate and headline.taken
        for line in (headline.separate, headline.taken):
            expected = "".join(line.replace("CO2", "CO₂").split())
            assert expected in compact
    if name in ("twenty stages", "listed graph"):
        assert "".join(report.blocks["model"].title.upper().split()) in compact
    if name == "forty letter unit":
        assert "X" * 40 in compact
    if name == "two hundred letter fact":
        assert "Y" * 200 in compact


def test_the_sheet_graph_places_are_editorial_s_as_fractions_of_the_width(
    tmp_path: Path,
) -> None:
    base = recorded()
    assert base.opening is not None
    opening = base.opening.model_copy(
        update={"items": [item for item in base.opening.items if item.id == "model"]}
    )
    report = base.model_copy(update={"opening": opening})
    fractions: dict[str, list[tuple[float, float, float]]] = {}
    for look in ("editorial", "sheet"):
        held = in_look(report, look)
        folder = typeset_folder(held, LETTERHEAD, {}, tmp_path / look)
        pages = report_svg_shapes(folder, held)
        if look == "editorial":
            boxes = [
                shape
                for shape in pages[1]
                if shape.fill.lower() == "#e9eee5"
                and shape.right - shape.left > 1.0
                and shape.bottom - shape.top > 1.0
            ]
            left_margin = 35.0
        else:
            boxes = [
                shape
                for shape in pages[1]
                if shape.stroke.lower() == "#142234"
                and shape.fill.lower() in ("#ffffff", "#edf3f8")
                and shape.right - shape.left > 1.0
                and shape.bottom - shape.top > 1.0
            ]
            left_margin = 40.0
        body_width = A4_WIDTH - 2 * left_margin
        fractions[look] = sorted(
            (
                round((shape.left - left_margin) / body_width, 3),
                round((shape.right - shape.left) / body_width, 3),
                round(shape.bottom - shape.top, 1),
            )
            for shape in boxes
        )
    assert fractions["editorial"]
    assert fractions["sheet"] == fractions["editorial"]


def test_the_sheet_graph_marks_its_ground_boxes_band_dashed_stage_and_note(
    tmp_path: Path,
) -> None:
    report = sheet_opening_of(of_a_separate_graph(), language="es")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    held = report.blocks["model"]
    assert held.form == "graph" and held.graph is not None
    styles = text_styles(folder, report)
    [title] = [entry for entry in styles if entry["text"] == held.title.upper()]
    assert title["font"] == "liberation mono"
    assert title["size"] == pytest.approx(9.0, abs=0.01)
    assert title["fill"] == 'rgb("#142234")'
    assert title["tracking"] == "0.6pt"
    [counts] = [entry for entry in styles if entry["text"] == held.counts]
    assert counts["font"] == "liberation mono"
    assert counts["size"] == pytest.approx(8.0, abs=0.01)
    assert counts["fill"] == 'rgb("#46566b")'
    assert counts["x"] > title["x"]
    assert counts["y"] == pytest.approx(title["y"], abs=16.0)
    pages = report_svg_shapes(folder, report)
    shapes = pages[1]
    bands = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#edf3f8"
        and shape.stroke.lower() == "#142234"
        and shape.bottom - shape.top > 10
    ]
    assert bands
    [band_label] = [entry for entry in styles if entry["text"] == "electricity"]
    assert band_label["fill"] == 'rgb("#142234")'
    boxes = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#ffffff"
        and shape.stroke.lower() == "#142234"
        and shape.bottom - shape.top > 10
        and shape.right - shape.left > 10
    ]
    assert boxes and any(not shape.dashed for shape in boxes)
    assert any(shape.dashed for shape in boxes)
    grounds = [shape for shape in shapes if shape.fill.startswith("url(")]
    assert len(grounds) == 1
    stages = bands + boxes
    assert grounds[0].top == pytest.approx(min(shape.top for shape in stages) - 10.0, abs=0.5)
    assert grounds[0].bottom == pytest.approx(max(shape.bottom for shape in stages) + 10.0, abs=0.5)
    lines = [
        shape
        for shape in shapes
        if shape.fill == "none"
        and shape.stroke.lower() == "#142234"
        and abs(shape.top - shape.bottom) <= 0.1
        and abs((shape.right - shape.left) - (A4_WIDTH - 80.0)) <= 0.5
    ]
    assert len(lines) == 2
    [note] = [entry for entry in styles if entry["text"] == held.note]
    assert note["y"] > max(line.top for line in lines)
    svg = svg_pages(folder, report)[0]
    assert re.search(
        r'<pattern[^>]*width="10" height="10"[^>]*>.*?fill="#a0b0bf"',
        svg,
        re.S,
    )
    assert re.search(
        r'<path fill="#ffffff"[^>]*stroke="#142234" stroke-width="1"[^>]*stroke-dasharray',
        svg,
    )


def test_the_sheet_opening_row_draws_headline_facts_and_image_in_their_cells(
    tmp_path: Path,
) -> None:
    report = in_look(recorded(), "sheet")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    styles = text_styles(folder, report)
    held = report.blocks["result"]
    label_colour = 'rgb("#3a5680")'
    [title] = [entry for entry in styles if entry["text"] == held.title.upper()]
    assert title["page"] == 1
    assert title["font"] == "liberation mono"
    assert title["size"] == pytest.approx(8.0, abs=0.01)
    assert title["fill"] == label_colour
    assert title["tracking"] == "0.6pt"
    [description] = [
        entry
        for entry in styles
        if entry["page"] == 1 and entry["text"] == "The fixture widget, pinned as it was read"
    ]
    assert description["size"] == pytest.approx(12.0, abs=0.01)
    assert description["fill"] == 'rgb("#46566b")'
    [number] = [entry for entry in styles if entry["text"] == held.printed]
    assert number["page"] == 1
    assert number["font"] == "lato"
    assert number["size"] == pytest.approx(54.0, abs=0.05)
    assert number["weight"] == "bold"
    assert number["fill"] == label_colour
    [unit] = [entry for entry in styles if entry["page"] == 1 and entry["text"] == held.unit]
    assert unit["page"] == 1
    assert unit["font"] == "lato"
    assert unit["size"] == pytest.approx(15.0, abs=0.01)
    assert unit["weight"] == "bold"
    assert unit["fill"] == 'rgb("#142234")'
    [per] = [entry for entry in styles if entry["text"] == held.per]
    assert per["page"] == 1 and per["size"] == pytest.approx(10.0, abs=0.01)
    [case] = [
        entry for entry in styles if entry["text"] == held.case and entry["weight"] == "semibold"
    ]
    assert case["page"] == 1 and case["weight"] == "semibold"
    [method] = [entry for entry in styles if entry["text"] == held.method]
    assert method["page"] == 1 and method["fill"] == 'rgb("#46566b")'
    fact = held.facts[0]
    [label] = [
        entry for entry in styles if entry["text"] == fact.label.upper() and entry["page"] == 1
    ]
    assert label["font"] == "liberation mono"
    assert label["size"] == pytest.approx(7.5, abs=0.01)
    assert label["fill"] == label_colour
    assert label["tracking"] == "0.6pt"
    [value] = [entry for entry in styles if entry["text"] == fact.value and entry["page"] == 1]
    assert value["size"] == pytest.approx(10.0, abs=0.01)
    assert value["weight"] == "bold"
    assert value["fill"] == 'rgb("#142234")'
    photo = report.blocks["photo"]
    assert any(entry["text"] == photo.title and entry["page"] == 1 for entry in styles)
    assert any(entry["text"] == photo.credit and entry["page"] == 1 for entry in styles)
    headline_width = (A4_WIDTH - 55.0) * 38.0 / 100.0
    assert any(
        shape.fill.lower() == "#edf3f8"
        and shape.stroke == "none"
        and abs((shape.right - shape.left) - headline_width) <= 0.3
        for shape in shapes
    )
    frame_width = A4_WIDTH - 55.0
    image_left = 27.5 + frame_width * 70.0 / 100.0
    [picture] = red_boxes(page_images(folder, report)[0])
    assert picture[0] >= image_left
    assert picture[0] + picture[2] <= A4_WIDTH - 27.5 + 0.5


def test_the_sheet_facts_are_parted_by_thin_rules(tmp_path: Path) -> None:
    report = in_look(copper_opening("es", True), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {"shot": png()}, tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    rules = [
        shape
        for shape in shapes
        if shape.fill == "none"
        and shape.stroke.lower() == "#a0b0bf"
        and abs(shape.top - shape.bottom) <= 0.1
        and shape.right - shape.left > 20
    ]
    assert len(rules) >= 1


def test_the_sheet_opening_puts_the_cover_fields_at_the_foot_of_page_one(
    tmp_path: Path,
) -> None:
    report = long_opening("sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    styles = text_styles(folder, report)
    for label in ("CLIENTE", "AUTOR", "VERSIÓN", "FECHA"):
        [found] = [entry for entry in styles if entry["text"] == label and entry["page"] == 1]
        assert found["font"] == "liberation mono"
        assert found["size"] == pytest.approx(7.5, abs=0.01)
        assert found["tracking"] == "0.6pt"
        assert found["y"] > A4_HEIGHT - 150.0
        assert found["y"] < A4_HEIGHT - 65.0
        assert found["x"] >= 27.5
        assert found["x"] + found["width"] <= A4_WIDTH - 27.5 + 0.5
    for value in ("Cliente de prueba", "Carlos Gaete-Morales", "3", "Diciembre 2026"):
        [found] = [entry for entry in styles if entry["text"] == value and entry["page"] == 1]
        assert found["weight"] == "bold"
        assert found["size"] == pytest.approx(9.5, abs=0.01)
        assert found["y"] > A4_HEIGHT - 150.0
        assert found["y"] < A4_HEIGHT - 65.0
        assert found["x"] >= 27.5
        assert found["x"] + found["width"] <= A4_WIDTH - 27.5 + 0.5


def test_the_sheet_headline_number_shrinks_to_its_cell_width(tmp_path: Path) -> None:
    base = in_look(recorded(), "sheet")
    held = base.blocks["result"]
    printed = "12345678901234567890"
    report = base.model_copy(
        update={"blocks": {**base.blocks, "result": held.model_copy(update={"printed": printed})}}
    )
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    styles = text_styles(folder, report)
    [number] = [entry for entry in styles if entry["text"] == printed and entry["page"] == 1]
    inner = (A4_WIDTH - 55.0) * 0.38 - 24.0
    assert number["size"] < 54.0
    assert number["weight"] == "bold"
    assert number["fill"] == 'rgb("#3a5680")'
    assert number["width"] <= inner + 0.5


def test_the_sheet_row_cells_share_the_tallest_cell_s_height(tmp_path: Path) -> None:
    base = in_look(recorded(), "sheet")
    held = base.blocks["result"]
    facts = [
        PrintedFact(label=f"Fact {index}", value=" ".join(["copper"] * 40)) for index in range(3)
    ]
    report = base.model_copy(
        update={"blocks": {**base.blocks, "result": held.model_copy(update={"facts": facts})}}
    )
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    values = queried(folder, report, "<ecosemantic-sheet-cell>", "value")
    heights = {value["height"] for value in values}
    assert len(heights) == 1
    tallest = max(value["content_height"] for value in values)
    assert values[1]["content_height"] > values[0]["content_height"]
    assert heights.pop() >= tallest + 20.0 - 0.1


def test_the_sheet_reserves_room_for_the_opening_cover_fields_when_fitting_the_graph(
    tmp_path: Path,
) -> None:
    base = with_cover(recorded())
    held = base.blocks["result"]
    facts = [
        PrintedFact(label=f"Fact {index}", value=" ".join(["copper"] * 45)) for index in range(2)
    ]
    report = in_look(
        base.model_copy(
            update={"blocks": {**base.blocks, "result": held.model_copy(update={"facts": facts})}}
        ),
        "sheet",
    )
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    words, pages = pdf_words(folder, report)
    title = report.blocks["model"].title.upper()
    graph_pages = [
        page
        for page in range(1, pages + 1)
        if title in " ".join(word for at, *_, word in words if at == page)
    ]
    assert graph_pages == [1]


@pytest.mark.parametrize(
    ("room", "photo", "shown", "continued", "drawing", "unit"),
    [
        (90, False, True, False, "close", 1.175),
        (50, False, False, True, "close", 1.175),
        (110, False, True, False, "roomy", 1.42),
        (110, True, True, False, "roomy", 1.14),
        (50, True, False, True, "close", 1.175),
    ],
)
def test_opening_graph_chooses_roomy_close_or_next_page(
    tmp_path: Path,
    room: int,
    photo: bool,
    shown: bool,
    continued: bool,
    drawing: str,
    unit: float,
) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    shutil.copyfile(
        REPOSITORY / "core/ecosemantic/tables/typesetting/draw.typ",
        folder / "draw.typ",
    )
    source = folder / "choice.typ"
    source.write_text(
        '#import "draw.typ": opening-graph\n'
        "#set page(width: 200pt, height: 300pt, margin: 0pt)\n"
        "#let data = (:)\n"
        '#let held = (layout: (form: "drawn", roomy: "roomy", close: "close"))\n'
        "#let model(data, held, drawing, unit) = block(\n"
        "  width: 100%,\n"
        '  height: if drawing == "roomy" { 100pt } else { 60pt },\n'
        "  [#metadata((drawing: drawing, unit: unit.pt())) <picked>],\n"
        ")\n"
        "#context {\n"
        f"  let chosen = opening-graph(data, held, 200pt, {room}pt, {str(photo).lower()}, model)\n"
        "  if chosen.held != none { chosen.held }\n"
        "  if chosen.continued != none { chosen.continued }\n"
        "  [#metadata((held: chosen.held != none, continued: chosen.continued != none)) <choice>]\n"
        "}\n",
        encoding="utf-8",
    )
    [choice] = json.loads(
        typst.query(str(source), "<choice>", field="value", format="json", root=str(folder))
    )
    [picked] = json.loads(
        typst.query(str(source), "<picked>", field="value", format="json", root=str(folder))
    )
    assert choice == {"held": shown, "continued": continued}
    assert picked == {"drawing": drawing, "unit": unit}


SEVEN_CELL_COLOURS = (
    "#ffe680",
    "#cdee62",
    "#101010",
    "#ffffff",
    "#3a5680",
    "#e4002b",
    "#1447b8",
)


def fill_hex(value: object) -> str:
    text = str(value)
    found = re.search(r"#([0-9a-fA-F]{6})", text)
    if found is not None:
        return "#" + found.group(1).lower()
    luma = re.search(r"luma\(([0-9.]+)%\)", text)
    if luma is not None:
        shade = round(255 * float(luma.group(1)) / 100)
        return f"#{shade:02x}{shade:02x}{shade:02x}"
    raise AssertionError(f"no colour for {text}")


@pytest.mark.parametrize("colour", SEVEN_CELL_COLOURS)
def test_every_sheet_text_stands_at_4_5_on_what_is_under_it(tmp_path: Path, colour: str) -> None:
    report = in_look(recorded(), "sheet")
    letterhead = Letterhead(brand=Brand(primary=colour), logo=None)
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    pages = report_svg_shapes(folder, report)
    styles = text_styles(folder, report)
    for entry in styles:
        x = float(entry["x"])
        y = float(entry["y"])
        under: list[Shape] = []
        for shape in pages[int(entry["page"])]:
            if shape.fill in ("none",) or shape.fill.startswith("url("):
                continue
            if (
                shape.left - 0.5 <= x + 0.5 <= shape.right + 0.5
                and shape.top - 0.5 <= y + 0.5 <= shape.bottom + 0.5
            ):
                under.append(shape)
        assert under, (entry,)
        ground = min(
            under, key=lambda shape: (shape.right - shape.left) * (shape.bottom - shape.top)
        )
        ratio = contrast_ratio(fill_hex(entry["fill"]), ground.fill.lower())
        assert ratio >= 4.5, (entry, ground, ratio)


SHEET_OTHER_LOOK_BYTES = (
    ("declaration", "7d4f4e9292a9bbe8eca0578750125d62429f0345c969e3dbcf1d69d434158f13"),
    ("editorial", "124e5350e340fbcb8b077f34cc725b527c28f18215199846975f1517a80140b2"),
    ("plain", "acc3adb39716a2fb9f5a6261b98c94fb46ef03fc4b994e439c4301685a376039"),
    ("technical", "73968d3fd184e103da127b318d49976334bea74fd8132153821328453b9c8732"),
)


@pytest.mark.parametrize(("look", "digest"), SHEET_OTHER_LOOK_BYTES)
def test_the_four_other_looks_keep_their_bytes_over_recorded(look: str, digest: str) -> None:
    pdf = typeset_report(in_look(recorded(), look), LETTERHEAD, recorded_images())
    assert hashlib.sha256(pdf).hexdigest() == digest


def test_the_sheet_row_of_the_copper_headline_with_two_facts_stays_under_170_points(
    tmp_path: Path,
) -> None:
    report = in_look(copper_opening("es", False), "sheet")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    values = queried(folder, report, "<ecosemantic-sheet-cell>", "value")
    assert [value["sheet_cell"] for value in values] == ["headline", "facts"]
    assert len({value["height"] for value in values}) == 1
    assert values[0]["height"] < 170.0


def test_the_sheet_stacks_headline_parts_and_fact_values_at_their_stated_spaces(
    tmp_path: Path,
) -> None:
    report = in_look(recorded(), "sheet")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    styles = text_styles(folder, report)

    def entry(text: str) -> dict:
        return next(one for one in styles if one["text"] == text and one["page"] == 1)

    def top(text: str) -> float:
        found = entry(text)
        return float(found["y"]) - float(found["height"])

    def baseline(text: str) -> float:
        return float(entry(text)["y"])

    assert top("4.158") - baseline("CARBON FOOTPRINT") == pytest.approx(12.0, abs=0.2)
    assert top("kg CO2-Eq") - baseline("4.158") == pytest.approx(10.0, abs=0.2)
    assert top("per one finished widget") - baseline("kg CO2-Eq") == pytest.approx(8.0, abs=0.2)
    assert top("widget") - baseline("per one finished widget") == pytest.approx(6.0, abs=0.2)
    assert top("gwp: Climate change") - baseline("widget") == pytest.approx(6.0, abs=0.2)
    assert top("Cradle to gate") - baseline("BOUNDARY") == pytest.approx(5.0, abs=0.2)
    separated = in_look(sheet_opening_of(of_a_headline_with_a_credit(["D"])), "sheet")
    quiet_folder = typeset_folder(separated, LETTERHEAD, {}, tmp_path / "quiet")
    quiet_styles = text_styles(quiet_folder, separated)
    quiet = next(
        one
        for one in quiet_styles
        if one["page"] == 1 and one["text"] == separated.blocks["result"].separate
    )
    per = next(
        one
        for one in quiet_styles
        if one["page"] == 1 and one["text"] == separated.blocks["result"].per
    )
    assert (quiet["y"] - quiet["height"]) - per["y"] == pytest.approx(6.0, abs=0.2)


@pytest.mark.parametrize(
    ("photo", "cells", "weights"),
    [
        (True, ("headline", "image"), (56.0, 44.0)),
        (False, ("headline",), (100.0,)),
    ],
)
def test_the_sheet_row_closes_up_a_headline_with_an_image_or_alone(
    tmp_path: Path,
    photo: bool,
    cells: tuple[str, ...],
    weights: tuple[float, ...],
) -> None:
    base = in_look(recorded(), "sheet")
    held = base.blocks["result"]
    blocks = {**base.blocks, "result": held.model_copy(update={"facts": []})}
    opening = base.opening
    assert opening is not None
    if not photo:
        opening = opening.model_copy(
            update={"items": [item for item in opening.items if item.id != "photo"]}
        )
    report = base.model_copy(update={"blocks": blocks, "opening": opening})
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    values = queried(folder, report, "<ecosemantic-sheet-cell>", "value")
    assert tuple(value["sheet_cell"] for value in values) == cells
    frame_width = A4_WIDTH - 55.0
    total = sum(weights)
    for weight, value in zip(weights, values, strict=True):
        assert value["width"] == pytest.approx(frame_width * weight / total, abs=0.3)


def test_the_sheet_draws_every_fill_before_the_lines_of_the_frame_and_row(
    tmp_path: Path,
) -> None:
    report = in_look(recorded(), "sheet")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    values = queried(folder, report, "<ecosemantic-sheet-cell>", "value")
    row_height = values[0]["height"]
    frame_width = A4_WIDTH - 55.0
    lines = [
        (index, shape)
        for index, shape in enumerate(shapes)
        if shape.fill == "none"
        and shape.stroke.lower() == "#142234"
        and (
            (
                abs((shape.right - shape.left) - frame_width) <= 0.5
                and abs(shape.bottom - shape.top) <= 0.1
            )
            or (
                abs((shape.bottom - shape.top) - row_height) <= 0.6
                and abs(shape.right - shape.left) <= 0.1
                and 27.5 < shape.left < A4_WIDTH - 27.5
            )
            or (
                shape.corners == 4
                and abs(shape.left - 27.5) <= 0.3
                and abs(shape.top - 27.0) <= 0.3
                and abs(shape.right - (A4_WIDTH - 27.5)) <= 0.5
            )
        )
    ]
    assert lines
    fills = [
        (index, shape)
        for index, shape in enumerate(shapes)
        if shape.fill != "none" and not shape.fill.startswith("url(")
    ]
    for line_index, line in lines:
        for fill_index, fill in fills:
            if fill_index <= line_index:
                continue
            overlap_x = min(fill.right, line.right) - max(fill.left, line.left)
            overlap_y = min(fill.bottom, line.bottom) - max(fill.top, line.top)
            assert not (overlap_x >= -0.05 and overlap_y >= -0.05), (
                line_index,
                line,
                fill_index,
                fill,
            )


def cover_fields_gap(
    words: Sequence[tuple[int, float, float, float, float, str]],
    page: int,
    bottom: str,
) -> float | None:
    """The gap between the lowest drawing of this word on the page and the cover fields."""
    drawn = [entry[4] for entry in words if entry[0] == page and entry[5] == bottom]
    if not drawn:
        return None
    fields = [entry[2] for entry in words if entry[0] == page and entry[5] == "CLIENTE"]
    return min(fields) - max(drawn)


def test_the_sheet_keeps_14_points_between_the_graph_note_and_the_cover_fields(
    tmp_path: Path,
) -> None:
    base = copper_opening("es", True)
    title = (
        "Modelo por etapas del cátodo de cobre Grado A producido en Chile por la ruta "
        "pirometalúrgica"
    )
    gaps: list[float] = []
    moved: list[int] = []
    for stages in range(4, 25):
        keys = chained("s", stages)
        graph = a_graph(keys, chain_arrows(keys) + [(keys[-1], keys[0])], keys[-1])
        assert stage_layout(graph).form == "listed"
        held = graph_report(graph, "en").blocks["model"].model_copy(update={"title": title})
        report = in_look(
            base.model_copy(update={"blocks": {**base.blocks, "model": held}}), "sheet"
        )
        folder = typeset_folder(report, LETTERHEAD, {"shot": png()}, tmp_path / str(stages))
        words, _ = pdf_words(folder, report)
        bottom = held.note.split()[-1]
        gap = cover_fields_gap(words, 1, bottom)
        if gap is not None:
            assert gap >= 14.0, (stages, gap)
            gaps.append(gap)
        else:
            assert any(entry[0] == 2 and entry[5] == bottom for entry in words)
            moved.append(stages)
    assert len(gaps) > 1
    assert all(0.0 < before - after < 14.0 for before, after in zip(gaps, gaps[1:], strict=False))
    assert min(gaps) <= 30.0
    assert moved


def test_the_draw_styles_state_the_band_fill_and_section_description_keys(
    tmp_path: Path,
) -> None:
    report = in_look(recorded(), "sheet")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    source = folder / "style.typ"
    source.write_text(
        '#import "draw.typ": chart-style as base-chart-style, graph-style\n'
        '#import "look.typ": chart-style\n'
        '#let data = json("report.json")\n'
        "#context [#metadata((\n"
        '  base-description: base-chart-style(data).at("section-description"),\n'
        '  base-sticky: base-chart-style(data).at("section-description-sticky"),\n'
        '  sheet-description: chart-style(data).at("section-description"),\n'
        '  sheet-sticky: chart-style(data).at("section-description-sticky"),\n'
        '  band: graph-style(data, rgb("#142234")).at("band-fill"),\n'
        '  figure: graph-style(data, rgb("#142234")).at("figure-fill"),\n'
        '  band-label: graph-style(data, rgb("#142234")).at("band-label-fill"),\n'
        '  band-figure: graph-style(data, rgb("#142234")).at("band-figure-fill"),\n'
        ")) <keys>]\n",
        encoding="utf-8",
    )
    answer = typst.query(
        str(source), "<keys>", field="value", format="json", **bound(folder, report)
    )
    assert isinstance(answer, str)
    [keys] = json.loads(answer)
    assert keys["base-sticky"] is False
    assert keys["sheet-sticky"] is True
    assert keys["base-description"] and keys["sheet-description"] and keys["band"]
    assert keys["figure"] and keys["band-label"] and keys["band-figure"]
    draw = (folder / "draw.typ").read_text(encoding="utf-8")
    assert 'style.at("band-fill", default:' not in draw
    assert 'style.at("figure-fill", default:' not in draw
    assert 'style.at("band-label-fill", default:' not in draw
    assert 'style.at("band-figure-fill", default:' not in draw
    assert 'style.at("section-description", default:' not in draw
    assert 'style.at("section-description-sticky", default:' not in draw
    editorial = in_look(recorded(), "editorial")
    other = typeset_folder(editorial, LETTERHEAD, recorded_images(), tmp_path / "editorial")
    second = other / "style.typ"
    second.write_text(
        '#import "look.typ": chart-style\n'
        '#let data = json("report.json")\n'
        "#context [#metadata((\n"
        '  description: chart-style(data).at("section-description"),\n'
        '  sticky: chart-style(data).at("section-description-sticky"),\n'
        ")) <keys>]\n",
        encoding="utf-8",
    )
    other_answer = typst.query(
        str(second), "<keys>", field="value", format="json", **bound(other, editorial)
    )
    assert isinstance(other_answer, str)
    [other_keys] = json.loads(other_answer)
    assert other_keys["sticky"] is False and other_keys["description"]


def test_a_long_sheet_description_follows_the_opening_on_page_two(tmp_path: Path) -> None:
    report = in_look(copper_opening("es", True), "sheet")
    description = " ".join([COPPER_DESCRIPTION] * 3)
    report = report.model_copy(
        update={"document": report.document.model_copy(update={"description": description})}
    )
    folder = typeset_folder(report, LETTERHEAD, {"shot": png()}, tmp_path / "work")
    lines = printed_lines(folder, report)
    assert [page for line, page, _size in lines if line == description] == [2]


def test_the_briefing_field_reaches_both_page_edges_and_holds_every_text_of_the_headline(
    tmp_path: Path,
) -> None:
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    pages = report_svg_shapes(folder, report)
    shapes = pages[1]
    fields = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= 0.5
    ]
    assert len(fields) == 1
    field = fields[0]
    styles = text_styles(folder, report)
    held = report.blocks["result"]
    wanted = [
        held.title.upper(),
        held.printed,
        held.unit,
        held.per,
        held.case,
        held.method,
        *[fact.label.upper() for fact in held.facts],
        *[fact.value for fact in held.facts],
    ]
    for text in wanted:
        [entry] = [one for one in styles if one["text"] == text and one["page"] == 1]
        assert field.top <= entry["y"] <= field.bottom, text
        assert 34.0 - 0.5 <= entry["x"] <= A4_WIDTH - 34.0 + 0.5, text


def test_a_briefing_field_taller_than_page_one_ends_at_the_bottom_margin(tmp_path: Path) -> None:
    report = in_look(with_draft(with_cover(recorded()), DRAFT_THIRTY_FOUR), "briefing")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    [field] = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= 0.5
    ]
    assert field.bottom == pytest.approx(A4_HEIGHT - 76.0, abs=0.5)
    [line] = [
        shape
        for shape in shapes
        if shape.fill == "none"
        and shape.stroke.lower() == "#201e29"
        and abs(shape.bottom - shape.top) <= 0.1
        and abs((shape.right - shape.left) - (A4_WIDTH - 68.0)) <= 0.5
    ]
    [disc] = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#3a5680"
        and abs((shape.right - shape.left) - 28.0) <= 0.3
        and abs((shape.bottom - shape.top) - 28.0) <= 0.3
    ]
    assert field.bottom < line.top and line.bottom <= A4_HEIGHT
    assert field.bottom < disc.top and disc.bottom <= A4_HEIGHT


def test_a_briefing_field_that_fits_ends_where_its_content_does(tmp_path: Path) -> None:
    report = in_look(with_draft(with_cover(of_an_unavailable_study()), DRAFT_SIX), "briefing")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    [field] = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= 0.5
    ]
    assert field.bottom < A4_HEIGHT - 76.0 - 0.5
    styles = text_styles(folder, report)
    [title] = [
        one
        for one in styles
        if one["text"] == report.document.title and one["page"] == 1 and one["y"] < field.bottom
    ]
    assert field.bottom == pytest.approx(float(title["y"]) + float(title["height"]) + 24.0, abs=0.5)


def test_the_briefing_graph_places_are_editorial_s_as_fractions_of_the_width(
    tmp_path: Path,
) -> None:
    base = recorded()
    assert base.opening is not None
    opening = base.opening.model_copy(
        update={"items": [item for item in base.opening.items if item.id == "model"]}
    )
    report = base.model_copy(update={"opening": opening})
    fractions: dict[str, list[tuple[float, float, float]]] = {}
    for look in ("editorial", "briefing"):
        held = in_look(report, look)
        folder = typeset_folder(held, LETTERHEAD, {}, tmp_path / look)
        pages = report_svg_shapes(folder, held)
        if look == "editorial":
            boxes = [
                shape
                for shape in pages[1]
                if shape.fill.lower() == "#e9eee5"
                and shape.right - shape.left > 1.0
                and shape.bottom - shape.top > 1.0
            ]
            left_margin = 35.0
        else:
            boxes = [
                shape
                for shape in pages[1]
                if shape.fill.lower() == "#ebeef2"
                and shape.left >= 33.0
                and shape.right - shape.left > 1.0
                and shape.bottom - shape.top > 1.0
            ]
            left_margin = 34.0
        body_width = A4_WIDTH - 2 * left_margin
        fractions[look] = sorted(
            (
                round((shape.left - left_margin) / body_width, 3),
                round((shape.right - shape.left) / body_width, 3),
                round(shape.bottom - shape.top, 1),
            )
            for shape in boxes
        )
    assert fractions["editorial"]
    assert fractions["briefing"] == fractions["editorial"]


def test_the_briefing_page_one_draws_its_rule_title_headline_and_foot(
    tmp_path: Path,
) -> None:
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    pages = report_svg_shapes(folder, report)
    shapes = pages[1]
    for fill, width in (("#3a5680", 38.0), ("#2d5ca2", 18.0)):
        found = [
            shape
            for shape in shapes
            if shape.fill.lower() == fill
            and abs((shape.right - shape.left) - width) <= 0.3
            and abs((shape.bottom - shape.top) - 5.0) <= 0.3
        ]
        assert len(found) == 1, fill
    discs = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#3a5680"
        and abs((shape.right - shape.left) - 28.0) <= 0.3
        and abs((shape.bottom - shape.top) - 28.0) <= 0.3
    ]
    assert len(discs) == 1
    styles = text_styles(folder, report)

    def entry(text: str) -> dict:
        return next(one for one in styles if one["text"] == text and one["page"] == 1)

    held = report.blocks["result"]
    titles = [one for one in styles if one["text"] == "Widget study" and one["page"] == 1]
    assert any(
        one["size"] == pytest.approx(46.0, abs=0.01)
        and one["weight"] == "bold"
        and one["font"] == "lato"
        for one in titles
    )
    assert entry(report.document.description)["size"] == pytest.approx(13.0, abs=0.01)
    unit = entry(held.unit)
    assert unit["size"] == pytest.approx(22.0, abs=0.01)
    assert unit["weight"] == "bold"
    title = entry(held.title.upper())
    assert title["size"] == pytest.approx(9.5, abs=0.01)
    assert title["weight"] == "bold"
    assert fill_hex(title["fill"]) == "#3a5680"
    number = entry(held.printed)
    assert number["size"] == pytest.approx(92.0, abs=0.05)
    assert number["weight"] == "bold"
    assert fill_hex(number["fill"]) == "#3a5680"
    per = entry(held.per)
    assert per["size"] == pytest.approx(12.5, abs=0.01)
    assert per["weight"] == "bold"
    footer = [one for one in styles if one["page"] == 1 and one["y"] > A4_HEIGHT - 100]
    assert any(
        one["text"] == "Widget study" and one["size"] == pytest.approx(9.0) for one in footer
    )
    assert any(one["text"] == report.about and one["size"] == pytest.approx(8.5) for one in footer)
    assert len(queried(folder, report, "<ecosemantic-version>")) == pages_of(folder, report)
    assert any(
        shape.fill == "none"
        and shape.stroke.lower() == "#201e29"
        and abs(shape.bottom - shape.top) <= 0.1
        and abs((shape.right - shape.left) - (A4_WIDTH - 68.0)) <= 0.5
        for shape in shapes
    )
    assert fill_hex(entry(report.document.title)["fill"]) == "#201e29"
    assert fill_hex(entry("version 3")["fill"]) == "#56525f"
    assert entry(held.case)["weight"] == "bold"
    assert entry("Finished widget")["weight"] == "bold"
    assert any(
        shape.fill == "none" and shape.stroke.lower() == "#cfccd8"
        for drawn in pages.values()
        for shape in drawn
    )
    assert any(
        shape.fill.lower() == "#ffffff"
        and abs(shape.left) <= 0.1
        and abs(shape.top) <= 0.1
        and abs(shape.right - A4_WIDTH) <= 0.5
        and abs(shape.bottom - A4_HEIGHT) <= 0.5
        for shape in shapes
    )
    paragraph = next(
        one for one in styles if one["text"].startswith("The 4 sources read on fixture")
    )
    assert paragraph["size"] == pytest.approx(10.5, abs=0.01)
    long_text = " ".join(["lead"] * 120)
    narrative = report.blocks["read"]
    assert isinstance(narrative, HydratedNarrative)
    variant = with_settings(report, "briefing", LookSettings(contents=False))
    variant = variant.model_copy(
        update={
            "blocks": {
                **variant.blocks,
                "read": narrative.model_copy(
                    update={
                        "runs": [TextRun(text=long_text)],
                        "parts": [TextPart(text=long_text)],
                    }
                ),
            }
        }
    )
    variant_folder = typeset_folder(variant, LETTERHEAD, recorded_images(), tmp_path / "variant")
    words, _ = pdf_words(variant_folder, variant)
    line_tops = sorted({round(y1, 2) for _page, _x1, y1, _x2, _y2, word in words if word == "lead"})
    assert len(line_tops) >= 2
    assert line_tops[1] - line_tops[0] == pytest.approx(13.82, abs=0.05)
    variant_styles = text_styles(variant_folder, variant)
    [section_heading] = [
        one
        for one in variant_styles
        if one["page"] == 2
        and one["text"] == "1 Findings"
        and one["size"] == pytest.approx(22.0, abs=0.01)
    ]
    assert section_heading["x"] == pytest.approx(34.0, abs=0.1)
    variant_pages = report_svg_shapes(variant_folder, variant)
    bands = [
        shape
        for shape in variant_pages[2]
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= section_heading["y"] <= shape.bottom
    ]
    assert len(bands) == 1
    assert bands[0].top == pytest.approx(84.0, abs=0.1)


def test_the_briefing_headline_number_shrinks_and_puts_its_unit_under_at_stated_spaces(
    tmp_path: Path,
) -> None:
    base = in_look(recorded(), "briefing")
    held = base.blocks["result"]
    printed = "12345678901234567890"
    report = base.model_copy(
        update={"blocks": {**base.blocks, "result": held.model_copy(update={"printed": printed})}}
    )
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    [number] = [one for one in boxes if one["text"] == printed and one["page"] == 1]
    assert number["size"] < 92.0
    assert number["width"] <= A4_WIDTH - 68.0 - 176.0 - 24.0 + 0.5
    [unit] = [one for one in boxes if one["text"] == held.unit and one["page"] == 1]
    [per] = [one for one in boxes if one["text"] == held.per and one["page"] == 1]
    assert unit["size"] == pytest.approx(22.0, abs=0.01)
    assert unit["weight"] == "bold"
    assert unit["top"] - number["baseline"] == pytest.approx(12.0, abs=0.3)
    assert per["top"] - unit["baseline"] == pytest.approx(12.0, abs=0.3)


def test_the_briefing_field_spaces_a_number_with_a_comma_and_its_lines(
    tmp_path: Path,
) -> None:
    base = in_look(recorded(), "briefing")
    held = base.blocks["result"]
    report = base.model_copy(
        update={
            "blocks": {
                **base.blocks,
                "result": held.model_copy(update={"printed": "4,158", "unit": None}),
            }
        }
    )
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    boxes = text_boxes(folder, report)

    def at(text: str, size: float) -> dict:
        return next(
            one
            for one in boxes
            if one["page"] == 1
            and one["text"] == text
            and one["size"] == pytest.approx(size, abs=0.05)
        )

    title = at(report.document.title, 46.0)
    description = at(report.document.description, 13.0)
    headline_title = at(held.title.upper(), 9.5)
    number = at("4,158", 92.0)
    per = at(held.per, 12.5)
    fact = at(held.facts[0].label.upper(), 9.5)
    case = at(held.case, 10.5)
    method = at(held.method, 9.5)
    rule_bottom = max(
        shape.bottom
        for shape in shapes
        if shape.fill.lower() in ("#3a5680", "#2d5ca2")
        and abs((shape.bottom - shape.top) - 5.0) <= 0.3
    )
    band = next(
        shape
        for shape in shapes
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= 0.5
    )
    assert title["top"] - rule_bottom == pytest.approx(18.0, abs=0.3)
    assert description["top"] - title["baseline"] == pytest.approx(16.0, abs=0.3)
    assert headline_title["top"] - description["baseline"] == pytest.approx(32.0, abs=0.3)
    assert number["top"] - headline_title["baseline"] == pytest.approx(15.0, abs=0.3)
    assert per["top"] - number["baseline"] == pytest.approx(22.08, abs=0.3)
    assert fact["top"] - per["baseline"] == pytest.approx(10.0, abs=0.3)
    assert case["top"] - fact["baseline"] == pytest.approx(9.0, abs=0.3)
    assert method["top"] - case["baseline"] == pytest.approx(9.0, abs=0.3)
    assert band.bottom - method["baseline"] == pytest.approx(24.0, abs=0.5)


def test_the_briefing_field_spaces_title_to_headline_without_a_description(
    tmp_path: Path,
) -> None:
    base = in_look(recorded(), "briefing")
    report = base.model_copy(
        update={"document": base.document.model_copy(update={"description": ""})}
    )
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    boxes = text_boxes(folder, report)
    held = report.blocks["result"]
    title = next(
        one
        for one in boxes
        if one["page"] == 1
        and one["text"] == report.document.title
        and one["size"] == pytest.approx(46.0, abs=0.05)
    )
    headline_title = next(
        one for one in boxes if one["page"] == 1 and one["text"] == held.title.upper()
    )
    number = next(one for one in boxes if one["page"] == 1 and one["text"] == held.printed)
    rule_bottom = max(
        shape.bottom
        for shape in shapes
        if shape.fill.lower() in ("#3a5680", "#2d5ca2")
        and abs((shape.bottom - shape.top) - 5.0) <= 0.3
    )
    assert not any(one["text"] == base.document.description for one in boxes)
    assert title["top"] - rule_bottom == pytest.approx(18.0, abs=0.3)
    assert headline_title["top"] - title["baseline"] == pytest.approx(32.0, abs=0.3)
    assert number["top"] - headline_title["baseline"] == pytest.approx(15.0, abs=0.3)


def test_the_briefing_title_and_number_are_tracked_and_measured_as_drawn(
    tmp_path: Path,
) -> None:
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    styles = text_styles(folder, report)
    held = report.blocks["result"]
    title = next(
        one
        for one in styles
        if one["page"] == 1
        and one["text"] == report.document.title
        and one["size"] == pytest.approx(46.0, abs=0.05)
    )
    number = next(
        one
        for one in styles
        if one["page"] == 1
        and one["text"] == held.printed
        and one["size"] == pytest.approx(92.0, abs=0.05)
    )
    assert title["tracking"] == "-0.02em"
    assert title["width"] == pytest.approx(266.11, abs=0.1)
    assert number["tracking"] == "-0.03em"
    assert number["width"] == pytest.approx(224.25, abs=0.1)


def test_no_briefing_text_on_page_one_overlaps_another_at_its_descent(
    tmp_path: Path,
) -> None:
    report = in_look(with_cover(recorded()), "briefing")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    page_one = [one for one in boxes if one["page"] == 1]
    for index, first in enumerate(page_one):
        first_box = (
            float(first["x"]),
            float(first["top"]),
            float(first["x"]) + float(first["width"]),
            float(first["baseline"]) + 0.2 * float(first["size"]),
        )
        for second in page_one[index + 1 :]:
            second_box = (
                float(second["x"]),
                float(second["top"]),
                float(second["x"]) + float(second["width"]),
                float(second["baseline"]) + 0.2 * float(second["size"]),
            )
            overlap_x = min(first_box[2], second_box[2]) - max(first_box[0], second_box[0])
            overlap_y = min(first_box[3], second_box[3]) - max(first_box[1], second_box[1])
            assert overlap_x <= 0.05 or overlap_y <= 0.05, (first, second)
    [title] = [one for one in page_one if one["text"] == "Finished widget"]
    [credit] = [one for one in page_one if one["text"] == "Fixture studio"]
    [image] = red_boxes(page_images(folder, report)[0])
    assert title["top"] - (float(image[1]) + float(image[3])) == pytest.approx(9.0, abs=1.5)
    assert credit["top"] - title["baseline"] == pytest.approx(6.0, abs=0.3)


def test_the_briefing_headline_stands_24_points_from_its_image(tmp_path: Path) -> None:
    base = in_look(recorded(), "briefing")
    held = base.blocks["result"]
    printed = "12345678901234567890"
    report = base.model_copy(
        update={"blocks": {**base.blocks, "result": held.model_copy(update={"printed": printed})}}
    )
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    [image] = red_boxes(page_images(folder, report)[0])
    headline_texts = {
        held.title.upper(),
        printed,
        held.unit,
        held.per,
        held.case,
        held.method,
        *[fact.label.upper() for fact in held.facts],
        *[fact.value for fact in held.facts],
    }
    right = max(
        float(one["x"]) + float(one["width"])
        for one in boxes
        if one["page"] == 1 and one["text"] in headline_texts
    )
    assert float(image[0]) - right == pytest.approx(24.0, abs=1.5)


def test_a_briefing_graph_box_has_one_ink_line_at_its_top(tmp_path: Path) -> None:
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    shapes = report_svg_shapes(folder, report)[1]
    boxes = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#ebeef2"
        and shape.left > 30.0
        and shape.right < A4_WIDTH - 30.0
        and shape.bottom - shape.top > 20.0
    ]
    assert boxes
    for box in boxes:
        lines = [
            shape
            for shape in shapes
            if shape.fill.lower() == "#201e29"
            and shape.stroke == "none"
            and abs(shape.left - box.left) <= 0.5
            and abs(shape.right - box.right) <= 0.5
            and abs(shape.top - (box.top - 0.6)) <= 0.6
            and abs((shape.bottom - shape.top) - 1.2) <= 0.4
        ]
        assert len(lines) == 1
        vertical = [
            shape
            for shape in shapes
            if shape.fill.lower() == "#201e29"
            and shape.stroke == "none"
            and (shape.right - shape.left) <= 2.0
            and shape.top >= box.top - 1.0
            and shape.bottom <= box.bottom + 1.0
            and shape.left >= box.left - 1.0
            and shape.right <= box.right + 1.0
        ]
        assert not vertical
        bottom = [
            shape
            for shape in shapes
            if shape.fill.lower() == "#201e29"
            and shape.stroke == "none"
            and abs(shape.top - box.bottom) <= 1.0
            and abs(shape.left - box.left) <= 0.5
            and abs(shape.right - box.right) <= 0.5
        ]
        assert not bottom
        others = [
            shape
            for shape in shapes
            if shape.fill == "none"
            and shape.stroke.lower() == "#201e29"
            and abs(shape.left - box.left) <= 0.5
            and abs(shape.right - box.right) <= 0.5
            and shape.top >= box.top - 1.0
            and shape.bottom <= box.bottom + 1.0
        ]
        assert not others


def test_the_briefing_pages_after_the_first_start_under_its_head_rule(
    tmp_path: Path,
) -> None:
    base = in_look(recorded(), "briefing")
    report = with_settings(base, "briefing", LookSettings(contents=False))
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    pages = report_svg_shapes(folder, report)
    boxes = text_boxes(folder, report)
    heading = next(
        one
        for one in boxes
        if one["page"] == 2
        and one["text"] == "1 Findings"
        and one["size"] == pytest.approx(22.0, abs=0.05)
    )
    band = next(
        shape
        for shape in pages[2]
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= heading["top"] <= shape.bottom
    )
    rule = [
        shape
        for shape in pages[2]
        if shape.fill.lower() in ("#3a5680", "#2d5ca2")
        and abs((shape.bottom - shape.top) - 5.0) <= 0.3
    ]
    assert rule
    rule_top = min(shape.top for shape in rule)
    rule_bottom = max(shape.bottom for shape in rule)
    body = [
        one for one in boxes if one["page"] == 2 and 50.0 < float(one["top"]) < A4_HEIGHT - 100.0
    ]
    first_top = min(float(one["top"]) for one in body)
    assert rule_top == pytest.approx(59.0, abs=0.2)
    assert band.top == pytest.approx(84.0, abs=0.2)
    assert band.top - rule_bottom == pytest.approx(20.0, abs=0.2)
    assert first_top >= 84.0 - 0.5


@pytest.mark.parametrize("description", ["Some description", ""])
def test_the_briefing_section_band_spaces_its_title_description_and_body(
    tmp_path: Path, description: str
) -> None:
    block = NarrativeBlock(id="passage", body="Body text.")
    group = NamedGroup(id="findings", title="Findings", description=description, blocks=[block])
    report = in_look(
        hydrated_of(
            [group],
            {block.id: sentence_narrative(block.id, "Body text.")},
            [source("base")],
            {GWP.id: GWP},
        ),
        "briefing",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    boxes = text_boxes(folder, report)
    heading = next(
        one
        for one in boxes
        if one["text"] == "1 Findings" and one["size"] == pytest.approx(22.0, abs=0.05)
    )
    page = int(heading["page"])
    shapes = report_svg_shapes(folder, report)[page]
    band = next(
        shape
        for shape in shapes
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= heading["top"] <= shape.bottom
    )
    assert heading["top"] - band.top == pytest.approx(12.0, abs=0.3)
    last = heading
    if description != "":
        description_box = next(
            one for one in boxes if one["text"] == description and one["page"] == heading["page"]
        )
        assert description_box["top"] - heading["baseline"] == pytest.approx(9.0, abs=0.3)
        last = description_box
    assert band.bottom - last["baseline"] == pytest.approx(12.0, abs=0.3)
    body = next(
        one for one in boxes if one["text"] == "Body text." and one["page"] == heading["page"]
    )
    assert body["top"] - band.bottom == pytest.approx(14.0, abs=0.3)


def test_the_briefing_section_title_stands_in_a_full_width_tint_band(tmp_path: Path) -> None:
    group = NamedGroup(id="findings", title="Findings", description="Some description", blocks=[])
    report = in_look(hydrated_of([group], {}, [source("base")], {GWP.id: GWP}), "briefing")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    styles = text_styles(folder, report)
    [heading] = [
        one
        for one in styles
        if one["text"] == "1 Findings" and one["size"] == pytest.approx(22.0, abs=0.01)
    ]
    assert heading["size"] == pytest.approx(22.0, abs=0.01)
    assert heading["weight"] == "bold"
    assert fill_hex(heading["fill"]) == "#201e29"
    [description] = [one for one in styles if one["text"] == "Some description"]
    assert description["size"] == pytest.approx(11.0, abs=0.01)
    shapes = report_svg_shapes(folder, report)[heading["page"]]
    bands = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#ebeef2"
        and shape.left <= 0.5
        and shape.right >= A4_WIDTH - 0.5
        and shape.top <= heading["y"] <= shape.bottom
    ]
    assert len(bands) == 1
    assert bands[0].top <= description["y"] <= bands[0].bottom
    assert description["page"] == heading["page"]


def test_a_briefing_report_without_an_opening_draws_its_cover_and_sections_once(
    tmp_path: Path,
) -> None:
    base = in_look(recorded(), "briefing")
    report = base.model_copy(update={"opening": None})
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    styles = text_styles(folder, report)
    assert any(
        one["page"] == 1
        and one["text"] == report.document.title
        and one["size"] == pytest.approx(46.0, abs=0.01)
        for one in styles
    )
    headings = [
        one
        for one in styles
        if one["text"] == "1 Findings" and one["size"] == pytest.approx(22.0, abs=0.01)
    ]
    assert len(headings) == 1
    assert any(
        one["text"] == "Contents" and one["size"] == pytest.approx(22.0, abs=0.01) for one in styles
    )


@pytest.mark.parametrize(("name", "dropped", "cells"), OPENING_VARIANTS)
def test_briefing_openings_with_a_missing_part_stay_inside_the_page(
    tmp_path: Path,
    name: str,
    dropped: tuple[str, ...] | None,
    cells: tuple[str, ...],
) -> None:
    report, images = opening_variant(name, dropped, "briefing")
    folder = typeset_folder(report, LETTERHEAD, images, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert_sheet_opening_clean(folder, report)


@pytest.mark.parametrize("name", ["twenty stages", "listed graph", "negative headline"])
def test_briefing_special_openings_typeset_clean_inside_the_page(tmp_path: Path, name: str) -> None:
    report = sheet_special_opening(name, "briefing")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert_sheet_opening_clean(folder, report)
    words, _ = pdf_words(folder, report)
    text = " ".join(word for *_, word in words).replace("​", "")
    compact = "".join(text.split())
    if name == "negative headline":
        headline = report.blocks["result"]
        for line in (headline.separate, headline.taken):
            expected = "".join(line.replace("CO2", "CO₂").split())
            assert expected in compact
    if name in ("twenty stages", "listed graph"):
        assert "".join(report.blocks["model"].title.split()) in compact


@pytest.mark.parametrize("length", [140, 400])
def test_a_long_briefing_title_stays_inside_the_page(tmp_path: Path, length: int) -> None:
    title = "X" * length
    base = of_a_wide_table()
    report = in_look(
        base.model_copy(update={"document": base.document.model_copy(update={"title": title})}),
        "briefing",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    words, pages = pdf_words(folder, report)
    assert pages >= 2
    sizes = page_sizes(folder, report)
    found = [(page, x1, y1, x2, y2) for page, x1, y1, x2, y2, word in words if "X" in word]
    assert found
    for page, x1, _y1, x2, _y2 in found:
        width = A4_HEIGHT if sizes[page - 1][0] > sizes[page - 1][1] else A4_WIDTH
        assert x1 >= 34.0 - 1.0
        assert x2 <= width - 34.0 + 1.0
    assert any("…" in word for *_, word in words)


def test_every_briefing_text_stands_at_4_5_on_what_is_under_it_including_the_tint(
    tmp_path: Path,
) -> None:
    tints = {
        "#ffe680": "#fffcf2",
        "#cdee62": "#fafdef",
        "#101010": "#e7e7e7",
        "#ffffff": "#ffffff",
        "#3a5680": "#ebeef2",
        "#e4002b": "#fce6ea",
        "#1447b8": "#e8edf8",
    }
    for colour, tint in tints.items():
        report = in_look(recorded(), "briefing")
        letterhead = Letterhead(brand=Brand(primary=colour), logo=None)
        folder = typeset_folder(
            report, letterhead, recorded_images(), tmp_path / colour.removeprefix("#")
        )
        pages = report_svg_shapes(folder, report)
        styles = text_styles(folder, report)
        grounds_seen: set[str] = set()
        for entry in styles:
            x = float(entry["x"])
            y = float(entry["y"])
            under: list[Shape] = []
            for shape in pages[int(entry["page"])]:
                if shape.fill in ("none",) or shape.fill.startswith("url("):
                    continue
                if (
                    shape.left - 0.5 <= x + 0.5 <= shape.right + 0.5
                    and shape.top - 0.5 <= y + 0.5 <= shape.bottom + 0.5
                ):
                    under.append(shape)
            assert under, (colour, entry)
            ground = min(
                under, key=lambda shape: (shape.right - shape.left) * (shape.bottom - shape.top)
            )
            grounds_seen.add(ground.fill.lower())
            ratio = contrast_ratio(fill_hex(entry["fill"]), ground.fill.lower())
            assert ratio >= 4.5, (colour, entry, ground, ratio)
        assert tint in grounds_seen, colour


def test_a_briefing_head_with_a_logo_and_no_name_stays_within_the_page(
    tmp_path: Path,
) -> None:
    letterhead = Letterhead(brand=Brand(name="", primary="#3a5680", accent="#2d5ca2"), logo=png())
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert_sheet_opening_clean(folder, report)
    assert red_boxes(page_images(folder, report)[0])


def test_a_briefing_brand_mark_is_the_logo_and_name_at_the_head_of_every_page(
    tmp_path: Path,
) -> None:
    letterhead = Letterhead(
        brand=Brand(name="Kimel Tech SpA", primary="#3a5680", accent="#2d5ca2"), logo=png()
    )
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    pages = page_images(folder, report)
    assert len(pages) >= 2
    for page in pages:
        assert any(box[0] < 60 and box[1] < 60 for box in red_boxes(page))
    styles = text_styles(folder, report)
    assert [one["page"] for one in styles if one["text"] == "Kimel Tech SpA"] == list(
        range(1, len(pages) + 1)
    )


def head_logo_boxes(page: bytes) -> list[tuple[float, float, float, float]]:
    return [box for box in red_boxes(page) if box[0] < 60 and box[1] < 70]


def svg_image_heights(folder: Path, report: HydratedReport) -> list[list[float]]:
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    return [
        [float(one) for one in re.findall(r'<image[^>]*\bheight="([0-9.]+)"', page.decode())]
        for page in pages
    ]


def test_a_briefing_brand_mark_centres_its_logo_and_name_on_the_line(tmp_path: Path) -> None:
    letterhead = Letterhead(brand=LETTERHEAD.brand, logo=png())
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    pages = page_images(folder, report)
    heights = svg_image_heights(folder, report)
    for page in (1, 2):
        [logo] = head_logo_boxes(pages[page - 1])
        [name] = [one for one in boxes if one["page"] == page and one["text"] == "Kimel Tech SpA"]
        assert min(heights[page - 1]) == pytest.approx(18.0, abs=0.01)
        line_top = min(logo[1], float(name["top"]))
        line_bottom = max(logo[1] + logo[3], float(name["baseline"]))
        middle = (line_top + line_bottom) / 2
        logo_middle = logo[1] + logo[3] / 2
        name_middle = (float(name["top"]) + float(name["baseline"])) / 2
        assert abs(logo_middle - middle) <= 0.5
        assert abs(name_middle - middle) <= 0.5
        assert float(name["x"]) - (logo[0] + logo[2]) == pytest.approx(8.0, abs=0.5)


@pytest.mark.parametrize(
    ("logo", "name"),
    [(True, "Kimel Tech SpA"), (True, ""), (False, "Kimel Tech SpA"), (False, "")],
    ids=["both", "logo alone", "name alone", "neither"],
)
def test_a_briefing_brand_mark_draws_the_cases_of_logo_and_name(
    tmp_path: Path, logo: bool, name: str
) -> None:
    brand = Brand(name=name, primary="#3a5680", accent="#2d5ca2")
    letterhead = Letterhead(brand=brand, logo=png() if logo else None)
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    pages = page_images(folder, report)
    for page in (1, 2):
        assert bool(head_logo_boxes(pages[page - 1])) is logo
        named = [one for one in boxes if one["page"] == page and one["text"] == name]
        assert bool(named) is bool(name)
        marked = [
            one
            for one in boxes
            if one["page"] == page and float(one["x"]) < 120 and float(one["baseline"]) < 70
        ]
        assert bool(marked) is bool(name)


@pytest.mark.parametrize("logo", [True, False], ids=["logo", "no logo"])
def test_a_briefing_brand_mark_ends_a_ninety_letter_name_inside_the_line(
    tmp_path: Path, logo: bool
) -> None:
    name = "K" * 90
    letterhead = Letterhead(
        brand=Brand(name=name, primary="#3a5680", accent="#2d5ca2"),
        logo=png() if logo else None,
    )
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    pages = page_images(folder, report)
    for page, right_text in ((1, report.about), (2, "Widget study")):
        marks = head_logo_boxes(pages[page - 1])
        [right] = [
            one
            for one in boxes
            if one["page"] == page and one["text"] == right_text and float(one["baseline"]) < 100
        ]
        [brand] = [
            one
            for one in boxes
            if one["page"] == page and one["text"].startswith("K") and one["text"].endswith("…")
        ]
        if logo:
            assert len(marks) == 1
            assert float(brand["x"]) - (marks[0][0] + marks[0][2]) == pytest.approx(8.0, abs=0.5)
        else:
            assert marks == []
        assert float(brand["x"]) + float(brand["width"]) <= float(right["x"]) - 0.5
        assert float(brand["x"]) >= 34.0
        assert float(brand["x"]) + float(brand["width"]) <= A4_WIDTH - 34.0 + 0.5


def briefing_head_report() -> HydratedReport:
    base = recorded()
    return in_look(
        base.model_copy(
            update={
                "about": "method " * 28 + "last",
                "document": base.document.model_copy(update={"title": "X" * 140}),
            }
        ),
        "briefing",
    )


@pytest.mark.parametrize("logo", [True, False], ids=["logo", "no logo"])
def test_the_briefing_head_keeps_the_brand_s_name_beside_a_long_title(
    tmp_path: Path, logo: bool
) -> None:
    letterhead = Letterhead(brand=LETTERHEAD.brand, logo=png() if logo else None)
    report = briefing_head_report()
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    words, _ = pdf_words(folder, report)
    for page in (1, 2):
        named = [
            one
            for one in boxes
            if one["page"] == page and one["text"] == "Kimel Tech SpA" and float(one["top"]) < 60.0
        ]
        assert len(named) == 1
        head = [one for one in boxes if one["page"] == page and float(one["top"]) < 60.0]
        name_right = float(named[0]["x"]) + float(named[0]["width"])
        body_right = A4_WIDTH - 34.0
        beside = [one for one in head if one["text"] != "Kimel Tech SpA"]
        if page == 1:
            about_words = sorted(
                (
                    (x1, y1, x2)
                    for found_page, x1, y1, x2, _y2, word in words
                    if found_page == 1 and word in {"method", "last"} and y1 < 70.0
                ),
                key=lambda one: one[1],
            )
            assert about_words
            lines: list[list[tuple[float, float, float]]] = []
            for word in about_words:
                if not lines or abs(lines[-1][0][1] - word[1]) > 2.0:
                    lines.append([word])
                else:
                    lines[-1].append(word)
            assert len(lines) >= 2
            for line in lines:
                assert min(word[0] for word in line) >= name_right + 12.0 - 0.05
                assert max(word[2] for word in line) <= body_right + 0.5
        else:
            [running] = beside
            assert running["text"].endswith("…")
            assert float(running["x"]) >= name_right + 12.0 - 0.05
            assert abs(float(running["x"]) + float(running["width"]) - body_right) <= 1.0
        for index, first in enumerate(head):
            first_box = (
                float(first["x"]),
                float(first["top"]),
                float(first["x"]) + float(first["width"]),
                float(first["baseline"]) + 0.2 * float(first["size"]),
            )
            for second in head[index + 1 :]:
                second_box = (
                    float(second["x"]),
                    float(second["top"]),
                    float(second["x"]) + float(second["width"]),
                    float(second["baseline"]) + 0.2 * float(second["size"]),
                )
                overlap_x = min(first_box[2], second_box[2]) - max(first_box[0], second_box[0])
                overlap_y = min(first_box[3], second_box[3]) - max(first_box[1], second_box[1])
                assert overlap_x <= 0.05 or overlap_y <= 0.05


@pytest.mark.parametrize("logo", [True, False], ids=["logo", "no logo"])
def test_the_briefing_head_ends_a_long_name_at_half_its_line(tmp_path: Path, logo: bool) -> None:
    letterhead = Letterhead(
        brand=Brand(name="K" * 90, primary="#3a5680", accent="#2d5ca2"),
        logo=png() if logo else None,
    )
    report = briefing_head_report()
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    for page in (1, 2):
        [brand] = [
            one
            for one in boxes
            if one["page"] == page
            and float(one["top"]) < 60.0
            and one["text"].startswith("K")
            and one["text"].endswith("…")
        ]
        assert float(brand["x"]) + float(brand["width"]) <= A4_WIDTH / 2 + 0.5
    words, _ = pdf_words(folder, report)
    assert any(page == 1 and word == "last" for page, *_, word in words)


def test_the_briefing_foot_gives_a_long_about_half_the_line(tmp_path: Path) -> None:
    report = briefing_head_report()
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    boxes = text_boxes(folder, report)
    for page in (1, 2):
        foot = [one for one in boxes if one["page"] == page and float(one["top"]) > A4_HEIGHT - 100]
        [about] = [one for one in foot if one["text"].startswith("method ")]
        [title] = [one for one in foot if one["text"].startswith("X")]
        assert about["text"].endswith("…")
        assert float(about["width"]) <= (A4_WIDTH - 68.0) / 2 + 0.5
        assert float(title["width"]) >= 120.0


def test_a_briefing_head_with_no_name_and_no_logo_draws_the_rule_and_the_about(
    tmp_path: Path,
) -> None:
    letterhead = Letterhead(brand=Brand(name="", primary="#3a5680", accent="#2d5ca2"), logo=None)
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    assert_sheet_opening_clean(folder, report)
    style_folder = typeset_folder(report, letterhead, recorded_images(), tmp_path / "style")
    styles = text_styles(style_folder, report)
    assert any(
        one["page"] == 1 and one["text"] == report.about and one["size"] == pytest.approx(8.5)
        for one in styles
    )
    shapes = report_svg_shapes(folder, report)[1]
    for fill, width in (("#3a5680", 38.0), ("#2d5ca2", 18.0)):
        assert any(
            shape.fill.lower() == fill
            and abs((shape.right - shape.left) - width) <= 0.3
            and abs((shape.bottom - shape.top) - 5.0) <= 0.3
            for shape in shapes
        )


def test_the_briefing_chart_style_sets_its_marks_tracks_and_captions(tmp_path: Path) -> None:
    report = in_look(recorded(), "briefing")
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    source = folder / "style.typ"
    source.write_text(
        '#import "look.typ": chart-style\n'
        '#let data = json("report.json")\n'
        "#context [#metadata((\n"
        "  bar: chart-style(data).bar.to-hex(),\n"
        "  rise: chart-style(data).rise.to-hex(),\n"
        "  fall: chart-style(data).fall.to-hex(),\n"
        "  track: chart-style(data).track.to-hex(),\n"
        "  ink: chart-style(data).ink.to-hex(),\n"
        "  muted: chart-style(data).muted.to-hex(),\n"
        "  rule: chart-style(data).rule.to-hex(),\n"
        "  caption-above: chart-style(data).caption-above,\n"
        "  caption-font: chart-style(data).caption-title-font,\n"
        "  caption-size: chart-style(data).caption-title-size.pt(),\n"
        "  caption-weight: chart-style(data).caption-title-weight,\n"
        "  header-weight: chart-style(data).header-weight,\n"
        "  room: chart-style(data).room.pt(),\n"
        "  body-width: chart-style(data).body-width.pt(),\n"
        ")) <style>]\n",
        encoding="utf-8",
    )
    answer = typst.query(
        str(source), "<style>", field="value", format="json", **bound(folder, report)
    )
    assert isinstance(answer, str)
    [style] = json.loads(answer)
    assert style["bar"] == "#3a5680"
    assert style["rise"] == "#3a5680"
    assert style["fall"] == "#201e29"
    assert style["track"] == "#ebeef2"
    assert style["ink"] == "#201e29"
    assert style["muted"] == "#56525f"
    assert style["rule"] == "#cfccd8"
    assert style["caption-above"] is True
    assert style["caption-font"] == "Lato"
    assert style["caption-size"] == pytest.approx(17.0)
    assert style["caption-weight"] == "bold"
    assert style["header-weight"] == "bold"
    assert style["room"] == pytest.approx(A4_HEIGHT - 160.0, abs=0.1)
    assert style["body-width"] == pytest.approx(A4_WIDTH - 68.0, abs=0.1)
    source_text = (folder / "look.typ").read_text(encoding="utf-8")
    assert (
        "room: paper-of(data).height - margin-of(data).top - margin-of(data).bottom," in source_text
    )


COPPER_RING_PARTS = [
    ("Suministro eléctrico", 1.555),
    ("Extracción minera", 1.506),
    ("Concentración", 0.6471),
    ("Fundición", 0.4575),
    ("Electrorrefinación", 0.1965),
    ("Transporte de concentrado", 0.09763),
    ("Suministro de agua", 0.006594),
]
COPPER_RING_TOTAL = 4.466324


def ring_report(
    parts: Sequence[tuple[str, float]],
    total: float,
    language: Language = "es",
    order: StageOrder = "chain",
    *,
    separate: Sequence[tuple[str, float]] = (),
    avoided_label: str | None = None,
    avoided: Sequence[tuple[str, float]] = (),
    digits: int = 4,
    width: BlockWidth = "full",
) -> HydratedReport:
    block = ContributionBlock(
        id="parts",
        alias="mix",
        method_id=GWP.id,
        by="stage",
        order=order,
        digits=digits,
        width=width,
    )
    fields = (
        {} if avoided_label is None else {"avoided_label": avoided_label, "separates_avoided": True}
    )
    held = source("mix", **fields)
    split = StageSplit(
        counted=[stage_part(name, amount, total) for name, amount in parts],
        separate=[
            StagePart(stage=name, score=amount, fraction=None, processes=[])
            for name, amount in separate
        ],
        total=total,
        avoided=[avoided_entry(name, avoided_label or "", amount) for name, amount in avoided],
        counted_avoided=[],
    )
    table = contribution_table(block, held, split, GWP, language)
    return hydrated_of(
        group_of([block]), {"parts": table}, [held], {GWP.id: GWP}, language=language
    )


def process_report(language: Language = "en") -> HydratedReport:
    block = ContributionBlock(id="parts", alias="mix", method_id=GWP.id, by="process")
    held = source("mix")
    table = contribution_table(block, held, by_process([2.0, 2.0]), GWP, language)
    return hydrated_of(
        group_of([block]), {"parts": table}, [held], {GWP.id: GWP}, language=language
    )


def glulam_report() -> HydratedReport:
    label = "Avoided products"
    return ring_report(
        [("first", 3.0), ("second", 1.0)],
        4.0,
        "en",
        separate=[(label, -163.66)],
        avoided_label=label,
        avoided=[("a", -163.66)],
        digits=5,
    )


def briefing_chart_svg(
    folder: Path,
    report: HydratedReport,
    block_id: str,
    width: float = 511,
    ring: bool = True,
) -> str:
    block = report.blocks[block_id]
    (folder / "block.json").write_text(json.dumps(block.model_dump(mode="json")), encoding="utf-8")
    style = "chart-style(data)" if ring else "(chart-style(data) + (ring: false))"
    source = folder / f"ring-chart-{block_id}-{int(width)}-{int(ring)}.typ"
    source.write_text(
        f"#set page(width: {width}pt, margin: 0pt)\n"
        '#import "draw.typ": bars-of\n'
        '#import "look.typ": chart-style\n'
        '#let data = json("report.json")\n'
        '#let block = json("block.json")\n'
        '#set text(font: "Lato")\n'
        f"#bars-of(data, block, false, style: {style})\n",
        encoding="utf-8",
    )
    svg = typst.Compiler(str(source), **bound(folder, report)).compile(format="svg")
    assert isinstance(svg, bytes)
    return svg.decode("utf-8")


def path_subpaths(commands: str) -> list[list[tuple[float, float]]]:
    subpaths: list[list[tuple[float, float]]] = []
    points: list[tuple[float, float]] = []
    drawn = False
    x = y = 0.0
    for command, inner in re.findall(r"([MLHVCZmlhvcz])([^MLHVCZmlhvcz]*)", commands):
        numbers = [float(one) for one in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", inner)]
        upper = command.upper()
        relative = command.islower()
        if upper == "Z":
            if points:
                points.append(points[0])
            continue
        if upper == "M":
            if drawn and points:
                subpaths.append(points)
            x = numbers[-2] + (x if relative else 0.0)
            y = numbers[-1] + (y if relative else 0.0)
            points = [(x, y)]
            drawn = False
            continue
        if not points:
            points = [(x, y)]
        if upper == "H":
            x = numbers[-1] + (x if relative else 0.0)
        elif upper == "V":
            y = numbers[-1] + (y if relative else 0.0)
        else:
            x = numbers[-2] + (x if relative else 0.0)
            y = numbers[-1] + (y if relative else 0.0)
        points.append((x, y))
        drawn = True
    if drawn and points:
        subpaths.append(points)
    return subpaths


def svg_paths(svg: str) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    identity = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

    def walk(node: ElementTree.Element, held: tuple[float, ...]) -> None:
        tag = node.tag.rpartition("}")[2]
        if tag in ("defs", "symbol", "pattern", "clipPath", "use"):
            return
        held = _joined(held, _matrix(node.get("transform", "")))
        if tag == "path":
            for subpath in path_subpaths(node.get("d", "")):
                placed = [
                    (held[0] * x + held[2] * y + held[4], held[1] * x + held[3] * y + held[5])
                    for x, y in subpath
                ]
                found.append(
                    {
                        "fill": node.get("fill", "none"),
                        "stroke": node.get("stroke", "none"),
                        "stroke-width": float(node.get("stroke-width", "0") or 0.0),
                        "points": placed,
                        "commands": node.get("d", ""),
                        "matrix": held,
                    }
                )
        for child in node:
            walk(child, held)

    walk(ElementTree.fromstring(svg), identity)
    return found


def ring_slice_paths(svg: str) -> list[dict[str, object]]:
    return [
        path
        for path in svg_paths(svg)
        if str(path["stroke"]).lower() == "#ffffff"
        and abs(float(path["stroke-width"]) - 1.2) < 0.05
    ]


def path_line_segments(commands: str) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    current = (0.0, 0.0)
    start = (0.0, 0.0)
    for command, inner in re.findall(r"([MLHVCZmlhvcz])([^MLHVCZmlhvcz]*)", commands):
        numbers = [float(one) for one in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", inner)]
        upper = command.upper()
        relative = command.islower()
        if upper == "M":
            x = numbers[-2] + (current[0] if relative else 0.0)
            y = numbers[-1] + (current[1] if relative else 0.0)
            current = (x, y)
            start = current
        elif upper in ("L", "H", "V"):
            if upper == "L":
                x = numbers[-2] + (current[0] if relative else 0.0)
                y = numbers[-1] + (current[1] if relative else 0.0)
            elif upper == "H":
                x = numbers[-1] + (current[0] if relative else 0.0)
                y = current[1]
            else:
                x = current[0]
                y = numbers[-1] + (current[1] if relative else 0.0)
            nxt = (x, y)
            segments.append((current, nxt))
            current = nxt
        elif upper == "C":
            for at in range(0, len(numbers), 6):
                part = numbers[at : at + 6]
                current = (
                    part[-2] + (current[0] if relative else 0.0),
                    part[-1] + (current[1] if relative else 0.0),
                )
        elif upper == "Z":
            segments.append((current, start))
            current = start
    return segments


def ring_arc_turns(path: dict[str, object], centre: tuple[float, float], outer: float) -> float:
    cx, cy = centre
    points = list(path["points"])
    angles = [
        math.atan2(x - cx, -(y - cy)) % (2 * math.pi)
        for x, y in points
        if math.hypot(x - cx, y - cy) >= outer * 0.95
    ]
    start = angles[0]
    spans = []
    for angle in angles:
        delta = (angle - start) % (2 * math.pi)
        if delta > 2 * math.pi - 1e-3:
            delta = 0.0
        spans.append(delta)
    return max(spans) / (2 * math.pi)


def ring_page_paths(svg: str) -> tuple[tuple[float, float], float, list[dict[str, object]]]:
    paths = ring_slice_paths(svg)
    points = [point for path in paths for point in path["points"]]
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    rough = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    furthest = max(math.hypot(x - rough[0], y - rough[1]) for x, y in points)
    rim = [(x, y) for x, y in points if math.hypot(x - rough[0], y - rough[1]) >= furthest * 0.75]
    matrix = np.array([[2 * x, 2 * y, 1.0] for x, y in rim])
    target = np.array([x * x + y * y for x, y in rim])
    cx, cy, offset = np.linalg.lstsq(matrix, target, rcond=None)[0]
    centre = (float(cx), float(cy))
    outer = math.sqrt(float(offset) + centre[0] ** 2 + centre[1] ** 2)
    return centre, outer, paths


def test_the_copper_ring_draws_two_strong_arcs_of_their_turn_and_its_centre_words(
    tmp_path: Path,
) -> None:
    report = in_look(ring_report(COPPER_RING_PARTS, COPPER_RING_TOTAL, "es"), "briefing")
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert ring.printed == "68,54 %"
    assert ring.note == "del total"
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "chart")
    svg = briefing_chart_svg(folder, report, "parts", 511)
    centre, outer, paths = ring_page_paths(svg)
    assert len(paths) == 7
    spans = [ring_arc_turns(path, centre, outer) for path in paths]
    assert sum(spans) == pytest.approx(1.0, abs=0.005)
    fills = Counter(str(path["fill"]).lower() for path in paths)
    assert fills == {"#3a5680": 1, "#201e29": 1, "#cfccd8": 5}
    assert not any(str(path["fill"]).lower() == "#ebeef2" for path in svg_paths(svg))
    expected = {"#3a5680": 0.3482, "#201e29": 0.3372}
    for path, span in zip(paths, spans, strict=True):
        fill = str(path["fill"]).lower()
        if fill in expected:
            assert span == pytest.approx(expected[fill], abs=0.005)
    full = typeset_folder(report, LETTERHEAD, {}, tmp_path / "full")
    compiled = typst.Compiler(str(full / "report.typ"), **bound(full, report)).compile(format="svg")
    pages = compiled if isinstance(compiled, list) else [compiled]
    ring_page = next(
        (
            index
            for index, page in enumerate(pages, start=1)
            if ring_slice_paths(page.decode("utf-8"))
        ),
        None,
    )
    assert ring_page is not None
    centre, _, paths = ring_page_paths(pages[ring_page - 1].decode("utf-8"))
    assert len(paths) == 7
    styles = text_styles(full, report)
    printed = [one for one in styles if one["text"] == "68,54 %" and one["page"] == ring_page]
    notes = [one for one in styles if one["text"] == "del total" and one["page"] == ring_page]
    assert len(printed) == 1 and len(notes) == 1
    assert printed[0]["size"] == pytest.approx(24.0, abs=0.05)
    assert printed[0]["weight"] == "bold"
    assert notes[0]["size"] == pytest.approx(9.5, abs=0.05)
    assert fill_hex(notes[0]["fill"]) == "#56525f"
    for entry in (printed[0], notes[0]):
        assert float(entry["x"]) + float(entry["width"]) / 2 == pytest.approx(centre[0], abs=1.5)
    assert float(printed[0]["y"]) < float(notes[0]["y"])


def test_every_ring_slice_border_is_straight_and_lies_on_its_ray(tmp_path: Path) -> None:
    report = in_look(ring_report(COPPER_RING_PARTS, COPPER_RING_TOTAL, "es"), "briefing")
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    svg = briefing_chart_svg(folder, report, "parts", 511)
    centre, outer, paths = ring_page_paths(svg)
    inner = outer * 0.62

    def placed(point: tuple[float, float], matrix: tuple[float, ...]) -> tuple[float, float]:
        x, y = point
        return (
            matrix[0] * x + matrix[2] * y + matrix[4],
            matrix[1] * x + matrix[3] * y + matrix[5],
        )

    def radius(point: tuple[float, float]) -> float:
        return math.hypot(point[0] - centre[0], point[1] - centre[1])

    def ray_distance(point: tuple[float, float], turns: float) -> float:
        angle = turns * 2 * math.pi
        dx, dy = math.sin(angle), -math.cos(angle)
        vx, vy = point[0] - centre[0], point[1] - centre[1]
        return abs(vx * dy - vy * dx)

    assert len(paths) == len(ring.slices) == 7
    for piece, path in zip(ring.slices, paths, strict=True):
        matrix = path["matrix"]
        assert isinstance(matrix, tuple)
        segments = [
            (placed(a, matrix), placed(b, matrix))
            for a, b in path_line_segments(str(path["commands"]))
        ]
        borders = [
            (a, b)
            for a, b in segments
            if (
                abs(radius(a) - outer) < 0.5
                and abs(radius(b) - inner) < 0.5
                or abs(radius(b) - outer) < 0.5
                and abs(radius(a) - inner) < 0.5
            )
        ]
        assert len(borders) == 2, piece.key
        middle = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in borders]
        on_start = [ray_distance(point, piece.start) <= 0.1 for point in middle]
        on_end = [ray_distance(point, piece.end) <= 0.1 for point in middle]
        assert (on_start[0] and on_end[1]) or (on_end[0] and on_start[1]), piece.key


@pytest.mark.parametrize("order", ["chain", "ranked"])
@pytest.mark.parametrize("language", ["en", "es"])
def test_the_ring_rows_print_every_name_figure_and_share_once_in_block_order(
    tmp_path: Path, order: StageOrder, language: Language
) -> None:
    report = in_look(ring_report(COPPER_RING_PARTS, COPPER_RING_TOTAL, language, order), "briefing")
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert ring.printed == ("68,54 %" if language == "es" else "68.54 %")
    assert ring.note == ("del total" if language == "es" else "of the total")
    panel = chart.panels[0]
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    svg = briefing_chart_svg(folder, report, "parts", 511)
    centre, outer, paths = ring_page_paths(svg)
    assert len(paths) == 7
    ring_right = centre[0] + outer
    styles = text_styles(folder, report)
    texts = [one["text"] for one in styles]
    for bar in panel.bars:
        for value in (bar.label, bar.printed, bar.share):
            assert texts.count(value) == 1, (order, language, value, texts.count(value))
    labels = [next(one for one in styles if one["text"] == bar.label) for bar in panel.bars]
    assert all(float(one["x"]) > ring_right for one in labels)
    ordered = sorted(labels, key=lambda one: float(one["y"]))
    assert [one["text"] for one in ordered] == [bar.label for bar in panel.bars]


def test_the_briefing_ring_rows_space_and_weight_their_figures_shares_and_total(
    tmp_path: Path,
) -> None:
    report = in_look(ring_report([("small", 20.0), ("large", 80.0)], 100.0, "en"), "briefing")
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    ring_page = next(
        index for index, page in enumerate(pages, start=1) if ring_slice_paths(page.decode("utf-8"))
    )
    page_svg = pages[ring_page - 1].decode("utf-8")
    shapes = drawn_shapes(page_svg)
    centre, outer, _ = ring_page_paths(page_svg)
    ring_right = centre[0] + outer
    boxes = text_boxes(folder, report)
    right = [one for one in boxes if one["page"] == ring_page and float(one["x"]) > ring_right]

    def box(text: str) -> dict:
        return next(one for one in right if one["text"] == text)

    weights = {"large": "bold", "small": "regular"}
    for bar in panel.bars:
        name = box(bar.label)
        figure = box(bar.printed)
        share = box(bar.share)
        assert name["weight"] == weights[bar.label]
        assert share["weight"] == weights[bar.label]
        assert figure["weight"] == "bold"
        assert share["x"] - (figure["x"] + figure["width"]) == pytest.approx(14.0, abs=0.3)

    [disc] = [
        shape
        for shape in shapes
        if shape.fill.lower() == "#3a5680"
        and shape.left > ring_right
        and abs((shape.right - shape.left) - 14.0) <= 0.5
        and abs((shape.bottom - shape.top) - 14.0) <= 0.5
    ]
    [line] = [
        shape
        for shape in shapes
        if shape.fill.lower() == "none"
        and shape.stroke.lower() == "#cfccd8"
        and shape.left > ring_right
    ]
    total = box(report.words.total)
    assert line.top - disc.bottom == pytest.approx(6.0, abs=0.5)
    assert total["top"] - line.bottom == pytest.approx(10.0, abs=0.5)


def test_a_briefing_ring_row_numbers_its_stage_by_its_place(tmp_path: Path) -> None:
    base = ring_report([("small", 20.0), ("large", 80.0)], 100.0, "en")
    table = base.blocks["parts"]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    changed = chart.model_copy(
        update={
            "ring": ring.model_copy(
                update={"slices": [piece.model_copy(update={"number": 9}) for piece in ring.slices]}
            )
        }
    )
    report = in_look(
        base.model_copy(
            update={
                "blocks": {
                    **base.blocks,
                    "parts": table.model_copy(update={"drawn": [changed]}),
                }
            }
        ),
        "briefing",
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    ring_page = next(
        index for index, page in enumerate(pages, start=1) if ring_slice_paths(page.decode("utf-8"))
    )
    page_svg = pages[ring_page - 1].decode("utf-8")
    centre, outer, _ = ring_page_paths(page_svg)
    ring_right = centre[0] + outer
    styles = text_styles(folder, report)
    numbers = sorted(
        one["text"]
        for one in styles
        if one["page"] == ring_page
        and float(one["x"]) > ring_right
        and one["text"] in {"1", "2", "9"}
    )
    assert numbers == ["1", "2"]


def test_the_avoided_products_stand_after_the_total_and_in_no_slice(tmp_path: Path) -> None:
    report = in_look(glulam_report(), "briefing")
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert [piece.key for piece in ring.slices] == ["first", "second"]
    assert "avoided_products" not in [piece.key for piece in ring.slices]
    assert ring.printed == "75.00 %"
    assert ring.note == "of the total"
    [apart] = chart.panels[0].separate
    assert apart.share == ""
    assert apart.printed == "−163.66"
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "chart")
    svg = briefing_chart_svg(folder, report, "parts", 511)
    paths = ring_slice_paths(svg)
    assert len(paths) == 2
    full = typeset_folder(report, LETTERHEAD, {}, tmp_path / "full")
    compiled = typst.Compiler(str(full / "report.typ"), **bound(full, report)).compile(format="svg")
    pages = compiled if isinstance(compiled, list) else [compiled]
    styles = text_styles(full, report)
    total = next(one for one in styles if one["text"] == report.words.total)
    separate = next(one for one in styles if one["text"] == apart.label)
    amounts = [one for one in styles if one["text"] == apart.printed]
    assert len(amounts) == 1
    assert float(separate["y"]) > float(total["y"])
    assert float(amounts[0]["y"]) > float(total["y"])
    percent = [one for one in styles if one["text"].endswith("%")]
    assert len(percent) == 1 + len(chart.panels[0].bars)
    total_page = pages[int(total["page"]) - 1].decode("utf-8")
    lines = [
        path
        for path in svg_paths(total_page)
        if str(path["stroke"]).lower() == "#cfccd8" and str(path["fill"]).lower() == "none"
    ]
    assert lines
    line_top = max(max(y for _, y in path["points"]) for path in lines)
    assert float(total["y"]) > line_top
    assert float(total["y"]) - line_top < 20.0


@pytest.mark.parametrize("name", ["half width", "total below zero", "by process"])
def test_half_width_below_zero_and_by_process_draw_the_bars_unchanged(
    tmp_path: Path, name: str
) -> None:
    if name == "half width":
        report = ring_report(COPPER_RING_PARTS, COPPER_RING_TOTAL, "es", width="half")
        width = 247.0
        holds_ring = True
    elif name == "total below zero":
        report = ring_report([("use", 2.0), ("credit", -2.836)], -0.836, "en")
        width = 511.0
        holds_ring = False
    else:
        report = process_report("es")
        width = 511.0
        holds_ring = False
    held = in_look(report, "briefing")
    [chart] = held.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    assert (chart.ring is not None) is holds_ring
    folder = typeset_folder(held, LETTERHEAD, {}, tmp_path / "work")
    normal = briefing_chart_svg(folder, held, "parts", width, ring=True)
    forced = briefing_chart_svg(folder, held, "parts", width, ring=False)
    assert normal == forced
    assert ring_slice_paths(normal) == []
    assert "#3a5680" in normal


@pytest.mark.parametrize("colour", SEVEN_CELL_COLOURS)
def test_every_number_on_a_ring_slice_or_disc_stands_at_4_5_on_it(
    tmp_path: Path, colour: str
) -> None:
    parts = [(f"stage {index}", 1.0) for index in range(6)]
    report = in_look(ring_report(parts, 6.0, "en"), "briefing")
    letterhead = Letterhead(brand=Brand(primary=colour), logo=None)
    folder = typeset_folder(report, letterhead, {}, tmp_path / "work")
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    ring_page = next(
        (
            index
            for index, page in enumerate(pages, start=1)
            if ring_slice_paths(page.decode("utf-8"))
        ),
        None,
    )
    assert ring_page is not None
    page_svg = pages[ring_page - 1].decode("utf-8")
    slices = ring_slice_paths(page_svg)
    assert len(slices) == 6
    strengths = Counter(str(path["fill"]).lower() for path in slices)
    assert sorted(strengths.values()) == [1, 1, 1, 3]
    strong_fills = {fill for fill, count in strengths.items() if count == 1}
    grounds: list[tuple[float, float, float, float, str]] = []
    for path in svg_paths(page_svg):
        fill = str(path["fill"]).lower()
        if fill == "none" or fill.startswith("url("):
            continue
        points = list(path["points"])
        if not points:
            continue
        xs = [x for x, _ in points]
        ys = [y for _, y in points]
        grounds.append((min(xs), min(ys), max(xs), max(ys), fill))
    styles = text_styles(folder, report)
    digits = [
        one
        for one in styles
        if one["page"] == ring_page and one["text"] in {"1", "2", "3", "4", "5", "6"}
    ]
    assert digits
    covered: set[str] = set()
    for entry in digits:
        x = float(entry["x"])
        y = float(entry["y"])
        under = [
            shape
            for shape in grounds
            if shape[0] - 0.5 <= x + 0.5 <= shape[2] + 0.5
            and shape[1] - 0.5 <= y + 0.5 <= shape[3] + 0.5
        ]
        assert under, (colour, entry)
        ground = min(under, key=lambda shape: (shape[2] - shape[0]) * (shape[3] - shape[1]))
        ratio = contrast_ratio(fill_hex(entry["fill"]), ground[4])
        assert ratio >= 4.5, (colour, entry, ground, ratio)
        covered.add(ground[4])
    assert strong_fills <= covered


def test_twenty_stages_a_ninety_letter_name_on_letter_with_wide_margins_stay_clean(
    tmp_path: Path,
) -> None:

    parts = [("a" * 90, 20.0)] + [(f"stage {index}", 1.0) for index in range(19)]
    base = ring_report(parts, 39.0, "en")
    report = with_settings(base, "briefing", LookSettings(margins="wide", paper="letter"))
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    pdf, warnings = typst.compile_with_warnings(str(folder / "report.typ"), **bound(folder, report))
    assert warnings == [] and pdf.startswith(b"%PDF-")
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    ring_pages = [
        index for index, page in enumerate(pages, start=1) if ring_slice_paths(page.decode("utf-8"))
    ]
    assert len(ring_pages) == 1
    assert len(ring_slice_paths(pages[ring_pages[0] - 1].decode("utf-8"))) == 20
    words, _ = pdf_words(folder, report)
    for page, x1, y1, x2, y2, word in words:
        assert x1 >= -0.1 and x2 <= 612.1, (page, word, x1, x2)
        assert y1 >= -0.1 and y2 <= 792.1, (page, word, y1, y2)
    by_page: dict[int, list[tuple[float, float, float, float, str]]] = {}
    for page, x1, y1, x2, y2, word in words:
        by_page.setdefault(page, []).append((x1, y1, x2, y2, word))
    for page_words in by_page.values():
        for index, first in enumerate(page_words):
            for second in page_words[index + 1 :]:
                overlap_x = min(first[2], second[2]) - max(first[0], second[0])
                overlap_y = min(first[3], second[3]) - max(first[1], second[1])
                assert overlap_x <= 0.05 or overlap_y <= 0.05, (first, second)


OTHER_LOOKS = ("declaration", "editorial", "plain", "sheet", "technical")

RING_CONTRIBUTION_BYTES = {
    "copper": {
        "declaration": "3b5deb4578568f968b9709e90cf22627d72d4437abe9cda6c9627abb2305676d",
        "editorial": "99ab87d18fa38d17ef76c07c18a5a559226f1ab54f7ad2798b51c9f9588a1a24",
        "plain": "9ca024103abf788940a8a66b6780f3b93b526134a82b2c6449e52f9178744f9f",
        "sheet": "f886e1b38ea2d7ed1901984baf75377deb98a9cbc73b28cdd8a6b2afce44d28a",
        "technical": "a8b4f8857d5bc6be1b3219f6357889b5a71df24e05d04b4958d4bea17d833452",
    },
    "glulam": {
        "declaration": "931e76c025a717cdccb194a07dea84294e5bc160724549a098b43c85dacf2f48",
        "editorial": "b1c2e771475434ab44df71af3da43fee1c0eecbfb13de21fa517ca99a3483718",
        "plain": "b71e92dfa61bdfcf90b6313eb387d62799e62d80e2690e06389b09af3fb3a018",
        "sheet": "df07674854e457d74217247e869ebbafc66612ddc125fa86e0376c08a2479802",
        "technical": "e899d0ba51c2f8f964781963e24519b02843705a410bedcc6c8beb2a5083176d",
    },
    "below zero": {
        "declaration": "5c774225eb29335b60a9cea433ce8291ad71b5cafc9f193c79b2006e886e745b",
        "editorial": "409ac3e0f140ae861647ce960510a0571f298796a96d23ce385c150869542ce8",
        "plain": "88c2540eb66845aba9254ecff25414145333a639c921942ff1c129af4115727c",
        "sheet": "bc2f8b4b0cd46c6e7f25e8a39c9fa279a7fd5e943c805ca3451333f4df95ddb7",
        "technical": "13afe82d7abcc3cf91b380bd60b3bdcee8fbcef1c375aaef94088df891a5001c",
    },
    "process": {
        "declaration": "0318e81d0300522ae27f3de230f8a69a1c000b612a0e042cd2e7aa7f94732d8c",
        "editorial": "d47cb18732b0e92fa33be5636d1e6fdb2bdef887e055b0a4ace3a809b84204c8",
        "plain": "342efd6da86cb030c4df9ad272c309fd2a0b5423fa5cdac45afed07791f39fca",
        "sheet": "d1f25d50a9097660c828a7d0a675fd20d1ab03613d5f4e6fecb81057b67c171a",
        "technical": "bcf774d9ea45c42db98e20be07d15e9a659e7b3e9e0b21bf895d5b7c6e38cdab",
    },
    "credit": {
        "declaration": "c4c927d1a19182e32fa1fbe3388bf2a76aab6ba5ded5cb8828f3b255cfe9452e",
        "editorial": "a50dfd8ae905cb7b45d6d57a2dec21f40b71f6d3a9864ddedfaeaa99bafde125",
        "plain": "79321e70695df458def36191aff71d26a3aa8e921b7bc05f6e3ff380dbad85e5",
        "sheet": "204f25dd5c47f19bb8ad84f772fb775d759a67dd26adf923e5a108cf7c57c6b5",
        "technical": "20af3269c0399b1c74f9ac0190313638ac4975b7c9b6dbbdcf42a4b9b4d8d3dd",
    },
    "separate": {
        "declaration": "fe6a78b13d26da14c32d2a386a1f25470cfae4f74588c7003739cc12837e22fb",
        "editorial": "90d8ae24d7b98f12df22420c36e0d107bd6bca51b4eed55171b04c022739e575",
        "plain": "26c87f3e23089367f92536af5f6123dca5b5aa12d17c4e4710c5d136298056ea",
        "sheet": "d2c4577808f1702d2b58e8971e63c1bb75e653f0d55b179937ea8c886c7ae94f",
        "technical": "61dc0229b7c0abb3dac7da58f8de1ebbf1b09782b0e57aace495ac10b184a5a5",
    },
    "positive": {
        "declaration": "13261e3c8ab75e1a3ce87e8a3d508de0f9234c3fd2091ece2585c043953cc3e4",
        "editorial": "18809620f68148336488b771b41a01328aa515dc95a91d269a9a5ae951096e5f",
        "plain": "3860a8d708d6bb259488ab0f5be0eb6e3d42d624494edc601dda9beee4213acc",
        "sheet": "a22dc9b50637af76ba0378a4d59a9fe22995d530cfe54bb46acff10aee598201",
        "technical": "271f2b02a2be503747826384f83776ffe6334e58512f722526259a6a05985ee7",
    },
    "recorded": {
        "declaration": "7d4f4e9292a9bbe8eca0578750125d62429f0345c969e3dbcf1d69d434158f13",
        "editorial": "124e5350e340fbcb8b077f34cc725b527c28f18215199846975f1517a80140b2",
        "plain": "acc3adb39716a2fb9f5a6261b98c94fb46ef03fc4b994e439c4301685a376039",
        "sheet": "a98cdfc4925a4df4f199932f4bc311a0a3523be8fecc9a42cb28944ed640d7ca",
        "technical": "73968d3fd184e103da127b318d49976334bea74fd8132153821328453b9c8732",
    },
}


def test_the_briefing_with_no_logo_keeps_its_bytes_over_recorded() -> None:
    pdf = typeset_report(in_look(recorded(), "briefing"), LETTERHEAD, recorded_images())
    assert (
        hashlib.sha256(pdf).hexdigest()
        == "1abaf04de3ee2575fc2d4a63ff32daadfff7805c04f686f323d9ea8f1a39234a"
    )


def ring_contribution_reports() -> dict[str, tuple[HydratedReport, dict[str, bytes]]]:
    return {
        "copper": (ring_report(COPPER_RING_PARTS, COPPER_RING_TOTAL, "es"), {}),
        "glulam": (glulam_report(), {}),
        "below zero": (ring_report([("use", 2.0), ("credit", -2.836)], -0.836, "en"), {}),
        "process": (process_report("es"), {}),
        "credit": (of_a_credit_chart(), {}),
        "separate": (of_a_separate_chart(), {}),
        "positive": (of_a_positive_chart(), {}),
        "recorded": (recorded(), recorded_images()),
    }


@pytest.mark.parametrize("name", list(RING_CONTRIBUTION_BYTES))
def test_the_five_other_looks_keep_their_bytes_over_every_contribution_in_the_file(
    name: str,
) -> None:
    report, images = ring_contribution_reports()[name]
    for look in OTHER_LOOKS:
        pdf = typeset_report(in_look(report, look), LETTERHEAD, images)
        assert hashlib.sha256(pdf).hexdigest() == RING_CONTRIBUTION_BYTES[name][look]


@pytest.mark.parametrize(
    ("look", "expected"),
    [
        ("briefing", True),
        ("declaration", False),
        ("editorial", False),
        ("plain", False),
        ("sheet", False),
        ("technical", False),
    ],
)
def test_chart_style_states_whether_a_ring_is_drawn(
    tmp_path: Path, look: str, expected: bool
) -> None:
    report = in_look(recorded(), look)
    folder = typeset_folder(report, LETTERHEAD, recorded_images(), tmp_path / "work")
    source = folder / "ring-style.typ"
    source.write_text(
        '#import "draw.typ": chart-style as base-chart-style\n'
        '#import "look.typ": chart-style\n'
        '#let data = json("report.json")\n'
        "#context [#metadata((base: base-chart-style(data).ring, "
        "look: chart-style(data).ring)) <style>]\n",
        encoding="utf-8",
    )
    answer = typst.query(
        str(source), "<style>", field="value", format="json", **bound(folder, report)
    )
    assert isinstance(answer, str)
    [held] = json.loads(answer)
    assert held == {"base": False, "look": expected}


@pytest.mark.parametrize(("width", "diameter"), [(511.0, 170.0), (400.0, 136.0)])
def test_the_ring_takes_34_percent_of_the_width_at_most_170_points(
    tmp_path: Path, width: float, diameter: float
) -> None:
    report = in_look(ring_report(COPPER_RING_PARTS, COPPER_RING_TOTAL, "es"), "briefing")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / str(int(width)))
    svg = briefing_chart_svg(folder, report, "parts", width)
    paths = ring_slice_paths(svg)
    assert len(paths) == 7
    for path in paths:
        assert str(path["stroke"]).lower() == "#ffffff"
        assert float(path["stroke-width"]) == pytest.approx(1.2, abs=0.05)
    centre, outer, _ = ring_page_paths(svg)
    assert outer * 2 == pytest.approx(diameter, abs=0.5)
    points = [point for path in paths for point in path["points"]]
    xs = [x for x, _ in points]
    assert min(xs) == pytest.approx(0.0, abs=0.5)
    inner = min(math.hypot(x - centre[0], y - centre[1]) for x, y in points)
    assert inner == pytest.approx(outer * 0.62, abs=0.5)


@pytest.mark.parametrize(("rest", "short", "numbers"), [(18, True, 1), (14, False, 2)])
def test_a_strong_slice_carries_its_number_on_its_arc_only_longer_than_14_points(
    tmp_path: Path, rest: int, short: bool, numbers: int
) -> None:
    parts = [("alpha", 24.9), ("beta", 24.9)] + [
        (f"stage {index}", 50.2 / rest) for index in range(rest)
    ]
    report = in_look(ring_report(parts, 100.0, "en"), "briefing")
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    ring = chart.ring
    assert isinstance(ring, Ring)
    assert sum(piece.strong for piece in ring.slices) == 3
    third = ring.slices[2]
    assert third.strong
    outer = 170.0 / 2
    arc_length = (third.end - third.start) * 2 * math.pi * outer * 0.81
    assert (arc_length < 14.0) is short
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    styles = text_styles(folder, report)
    page = next(one["page"] for one in styles if one["text"] == ring.note)
    texts = [one["text"] for one in styles if one["page"] == page]
    assert texts.count("1") == 2
    assert texts.count("2") == 2
    assert texts.count("3") == numbers


def test_the_ring_rows_number_strong_stages_in_white_or_ink_on_their_slice_colours(
    tmp_path: Path,
) -> None:
    parts = [(f"stage {index}", 1.0) for index in range(6)]
    report = in_look(ring_report(parts, 6.0, "en"), "briefing")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    ring_page = next(
        (
            index
            for index, page in enumerate(pages, start=1)
            if ring_slice_paths(page.decode("utf-8"))
        ),
        None,
    )
    assert ring_page is not None
    page_svg = pages[ring_page - 1].decode("utf-8")
    centre, outer, paths = ring_page_paths(page_svg)
    assert len(paths) == 6
    assert Counter(str(path["fill"]).lower() for path in paths) == {
        "#cfccd8": 3,
        "#3a5680": 1,
        "#201e29": 1,
        "#a6b3c6": 1,
    }
    grounds: list[tuple[float, float, float, float, str]] = []
    for path in svg_paths(page_svg):
        fill = str(path["fill"]).lower()
        if fill == "none" or fill.startswith("url("):
            continue
        points = list(path["points"])
        if not points:
            continue
        xs = [x for x, _ in points]
        ys = [y for _, y in points]
        grounds.append((min(xs), min(ys), max(xs), max(ys), fill))
    styles = text_styles(folder, report)
    ring_right = centre[0] + outer
    rows = {
        one["text"]: one
        for one in styles
        if one["page"] == ring_page
        and one["text"] in {"1", "2", "3", "4", "5", "6"}
        and float(one["x"]) > ring_right
    }
    assert set(rows) == {"1", "2", "3", "4", "5", "6"}
    expected = {
        "1": ("#3a5680", "#ffffff"),
        "2": ("#201e29", "#ffffff"),
        "3": ("#a6b3c6", "#201e29"),
        "4": ("#ffffff", "#56525f"),
        "5": ("#ffffff", "#56525f"),
        "6": ("#ffffff", "#56525f"),
    }
    for digit, (disc, ink) in expected.items():
        entry = rows[digit]
        x = float(entry["x"])
        y = float(entry["y"])
        under = [
            shape
            for shape in grounds
            if shape[0] - 0.5 <= x + 0.5 <= shape[2] + 0.5
            and shape[1] - 0.5 <= y + 0.5 <= shape[3] + 0.5
        ]
        assert under
        ground = min(under, key=lambda shape: (shape[2] - shape[0]) * (shape[3] - shape[1]))
        assert ground[4] == disc, digit
        assert fill_hex(entry["fill"]) == ink, digit
    slices = {
        one["text"]: one
        for one in styles
        if one["page"] == ring_page
        and one["text"] in {"1", "2", "3"}
        and float(one["x"]) < ring_right
    }
    assert set(slices) == {"1", "2", "3"}
    slice_expected = {
        "1": ("#3a5680", "#ffffff"),
        "2": ("#201e29", "#ffffff"),
        "3": ("#a6b3c6", "#201e29"),
    }
    for digit, (face, ink) in slice_expected.items():
        entry = slices[digit]
        x = float(entry["x"])
        y = float(entry["y"])
        under = [
            shape
            for shape in grounds
            if shape[0] - 0.5 <= x + 0.5 <= shape[2] + 0.5
            and shape[1] - 0.5 <= y + 0.5 <= shape[3] + 0.5
        ]
        assert under
        ground = min(under, key=lambda shape: (shape[2] - shape[0]) * (shape[3] - shape[1]))
        assert ground[4] == face, digit
        assert fill_hex(entry["fill"]) == ink, digit


def test_a_ring_chart_taller_than_its_room_breaks_by_its_rows_with_the_ring_first(
    tmp_path: Path,
) -> None:
    parts = [(f"stage {index}", 1.0 + index * 0.1) for index in range(45)]
    report = in_look(ring_report(parts, sum(value for _, value in parts), "en"), "briefing")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    compiled = typst.Compiler(str(folder / "report.typ"), **bound(folder, report)).compile(
        format="svg"
    )
    pages = compiled if isinstance(compiled, list) else [compiled]
    ring_pages = [
        index for index, page in enumerate(pages, start=1) if ring_slice_paths(page.decode("utf-8"))
    ]
    assert len(ring_pages) == 1
    assert len(pages) > 1
    styles = text_styles(folder, report)
    row_pages = {int(one["page"]) for one in styles if one["text"].startswith("stage ")}
    assert len(row_pages) > 1
    assert min(row_pages) == ring_pages[0]
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    for bar in chart.panels[0].bars:
        label = [one for one in styles if one["text"] == bar.label]
        figure = [one for one in styles if one["text"] == bar.printed]
        assert len(label) == 1 and len(figure) == 1, bar.label
        assert int(label[0]["page"]) == int(figure[0]["page"]), bar.label
    first = next(one for one in styles if one["text"] == chart.panels[0].bars[0].label)
    assert int(first["page"]) == ring_pages[0]


def test_a_separate_row_prints_its_amount_and_never_a_share(tmp_path: Path) -> None:
    report = in_look(glulam_report(), "briefing")
    table = report.blocks["parts"]
    [chart] = table.drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    [apart] = panel.separate
    changed = chart.model_copy(
        update={
            "panels": [
                panel.model_copy(update={"separate": [apart.model_copy(update={"share": "99 %"})]})
            ]
        }
    )
    report = report.model_copy(
        update={"blocks": {**report.blocks, "parts": table.model_copy(update={"drawn": [changed]})}}
    )
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    styles = text_styles(folder, report)
    texts = [one["text"] for one in styles]
    assert "99 %" not in texts
    assert texts.count(apart.printed) == 1


def test_a_briefing_ring_row_reported_separately_carries_no_number(
    tmp_path: Path,
) -> None:
    report = in_look(glulam_report(), "briefing")
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    boxes = text_boxes(folder, report)
    counted = sorted(
        (box for box in boxes if box["text"] in {"first", "second"}),
        key=lambda one: one["baseline"],
    )
    assert [box["text"] for box in counted] == ["first", "second"]
    separate = next(box for box in boxes if box["text"] == "Avoided products (reported separately)")
    assert separate["page"] == counted[0]["page"] == counted[1]["page"]
    name_left = min(box["x"] for box in counted)
    numbers = sorted(
        (
            box
            for box in boxes
            if box["page"] == counted[0]["page"]
            and box["text"].isdigit()
            and name_left - 22.0 <= box["x"] < name_left
        ),
        key=lambda one: one["baseline"],
    )
    assert [box["text"] for box in numbers] == ["1", "2"]
    for label, number in zip(counted, numbers, strict=True):
        assert abs(number["baseline"] - label["baseline"]) <= 0.5
    assert not any(
        box["page"] == separate["page"]
        and box["x"] < name_left - 0.5
        and abs(box["baseline"] - separate["baseline"]) <= 0.5
        for box in boxes
    )


@pytest.mark.parametrize(
    ("settings", "width", "margin"),
    [
        (LookSettings(), A4_WIDTH, 34.0),
        (LookSettings(margins="wide", paper="letter"), 612.0, 34.0 + 5 * 72 / 25.4),
    ],
    ids=["a4", "letter-wide"],
)
def test_every_briefing_ring_share_ends_at_the_body_edge_on_a4_and_letter(
    tmp_path: Path, settings: LookSettings, width: float, margin: float
) -> None:
    parts = [("a" * 90, 20.0), ("Beta", 10.0), ("Gamma", 6.0), ("Delta", 4.0)]
    report = with_settings(ring_report(parts, 40.0, "en"), "briefing", settings)
    [chart] = report.blocks["parts"].drawn
    assert isinstance(chart, BarsChart)
    [panel] = chart.panels
    folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / "work")
    words, _ = pdf_words(folder, report)
    boxes = text_boxes(folder, report)
    shares = [box for box in boxes if box["text"] in {bar.share for bar in panel.bars}]
    assert len(shares) == len(panel.bars)
    for share in shares:
        assert share["x"] + share["width"] == pytest.approx(width - margin, abs=0.5)
    page = shares[0]["page"]
    [figure] = [entry for entry in words if entry[0] == page and entry[5] == panel.bars[0].printed]
    names = [
        entry
        for entry in words
        if entry[0] == page
        and len(entry[5].replace("\u200b", "")) >= 10
        and set(entry[5].replace("\u200b", "")) == {"a"}
    ]
    assert names
    for name in names:
        assert name[3] < figure[1], (name, figure)


def test_the_briefing_cover_fields_keep_14_points_from_the_graph(tmp_path: Path) -> None:
    base = copper_opening("es", True)
    keys = chained("s", 17)
    graph = a_graph(keys, chain_arrows(keys) + [(keys[-1], keys[0])], keys[-1])
    assert stage_layout(graph).form == "listed"
    held = graph_report(graph, "en").blocks["model"]
    gaps: list[float] = []
    moved: list[int] = []
    for lines in range(0, 6):
        description = "\n".join(["una línea de descripción"] * lines)
        report = in_look(
            base.model_copy(
                update={
                    "blocks": {**base.blocks, "model": held},
                    "document": base.document.model_copy(update={"description": description}),
                }
            ),
            "briefing",
        )
        folder = typeset_folder(report, LETTERHEAD, {"shot": png()}, tmp_path / str(lines))
        words, _ = pdf_words(folder, report)
        gap = cover_fields_gap(words, 1, "s16")
        if gap is not None:
            assert gap >= 14.0, (lines, gap)
            gaps.append(gap)
        else:
            assert any(entry[0] == 2 and entry[5] == "s16" for entry in words)
            moved.append(lines)
    assert min(gaps) <= 30.0
    assert moved


def test_a_briefing_section_band_is_never_the_last_thing_on_its_page(
    tmp_path: Path,
) -> None:
    heading_pages: list[int] = []
    for lines in range(25, 52):
        body = "\n".join(f"line {index}" for index in range(lines))
        first = NarrativeBlock(id="one", title="One", body=body)
        second = NarrativeBlock(id="two", title="Two", body="Following text.")
        groups = [
            NamedGroup(id="first", title="First", blocks=[first]),
            NamedGroup(id="second", title="Second", blocks=[second]),
        ]
        report = hydrated_of(
            groups,
            {
                "one": sentence_narrative("one", body),
                "two": sentence_narrative("two", "Following text."),
            },
            [source("base")],
            {GWP.id: GWP},
            settings=LookSettings(contents=False),
        )
        report = in_look(report, "briefing")
        folder = typeset_folder(report, LETTERHEAD, {}, tmp_path / str(lines))
        styles = text_styles(folder, report)
        [band] = [
            entry
            for entry in styles
            if entry["text"] == "2 Second" and entry["size"] == pytest.approx(22.0, abs=0.05)
        ]
        [line] = [entry for entry in styles if entry["text"] == "Following text."]
        assert band["page"] == line["page"], lines
        heading_pages.append(band["page"])
    assert len(heading_pages) >= 24
    assert min(heading_pages) == 2
    assert max(heading_pages) >= 3
