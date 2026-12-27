from __future__ import annotations

import io
import json
import uuid
import xml.etree.ElementTree as ElementTree
import zipfile
from datetime import UTC, datetime
from typing import get_args

import pytest

from ecosemantic.compute.headline import headline_of
from ecosemantic.compute.narrative import verify_narrative
from ecosemantic.compute.parameter_table import parameter_rows
from ecosemantic.compute.presentation import (
    GAP_LINES,
    about_of,
    charted,
    draft_of,
    opening_of,
    report_methods,
    sections_of,
    whole_of,
)
from ecosemantic.compute.reports import (
    GateFinding,
    HydratedBlock,
    HydratedGate,
    HydratedGraph,
    HydratedHeadline,
    HydratedNarrative,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    NarrativeCheck,
    TableColumn,
    TableRow,
    TextPart,
    graph_of,
    look_state,
    report_check,
    table_values,
)
from ecosemantic.compute.stage_graph import StageGraph, stage_graph
from ecosemantic.compute.stage_layout import stage_layout
from ecosemantic.compute.stage_matrix import matrix_table as _matrix_table
from ecosemantic.compute.stages import StagePart, StageSplit
from ecosemantic.compute.titles import title_of, with_printed_titles
from ecosemantic.compute.words import report_words
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.errors import Invalid, NotFound, build_label
from ecosemantic.model.entities import Actor, Method, Parameter, ProductSystem
from ecosemantic.model.refs import DemandItem, ForegroundRef
from ecosemantic.ports.brand import Brand
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NamedGroup,
    NarrativeBlock,
    ParameterTableBlock,
    ReportDocument,
    ReportFormat,
    ReportLogEntry,
    ResultFact,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
)
from ecosemantic.ports.types import Score
from ecosemantic.tables.report_export import (
    MEDIA_TYPES,
    REPORT_SCHEMA,
    export_report_json,
    export_report_xlsx,
    render_report,
    report_filename,
)
from ecosemantic.tables.typeset import Letterhead
from tests.compute.test_reports import GWP as REPORT_GWP
from tests.compute.test_reports import (
    _legacy_split,
    attribution_table,
    contribution_table,
    titles_of,
)
from tests.compute.test_reports import source as report_source
from tests.compute.test_reports import stage_part as report_stage_part
from tests.compute.test_reports import staged as report_staged
from tests.compute.test_stage_graph import copper
from tests.compute.test_stage_graph import staged as copper_split


def split_separate(parts: list[StagePart], total: float, apart: list[str]) -> StageSplit:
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


def matrix_table(block, source, splits, methods, language):
    converted = {
        method_id: value if isinstance(value, StageSplit) else _legacy_split(value, source)
        for method_id, value in splits.items()
    }
    return _matrix_table(block, source, converted, methods, language)


MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
SYSTEM = uuid.uuid5(uuid.NAMESPACE_DNS, "a")
HASH = "9c1d" + "0" * 60
GWP = "m_gwp"
LETTERHEAD = Letterhead(brand=Brand(name="Kimel Tech SpA"), logo=None)
WATER = Method.of(
    (
        FIXTURE_DATABASE.name,
        "EF v3.1",
        "water use",
        "user deprivation potential (deprivation-weighted water consumption)",
    ),
    "m3",
    direction=None,
    caveat=None,
)


def source(**fields: object) -> HydratedSource:
    held = {
        "alias": "a",
        "label": "a",
        "product_system_id": SYSTEM,
        "content_hash": HASH,
        "short_hash": f"{HASH[:6]}…{HASH[-4:]}",
        "variant": None,
        "quantity": 2.0,
        "role": "baseline",
        "metadata": {},
        "name": "Alpha",
        "current_hash": HASH,
        "current": True,
        "unit": "kg",
        "reference_product": "widget",
        "database": FIXTURE_DATABASE,
        "state": "ok",
        "reason": None,
        "reported_separately": None,
        "avoided": [],
        "avoided_label": None,
        "stages_out": [],
        "counted": [],
        "counts_avoided": False,
        "separates_avoided": False,
        "decided": True,
    }
    return HydratedSource(**(held | fields))


def document() -> ReportDocument:
    return ReportDocument(
        id=uuid.UUID(int=3),
        title='Study of <b>&"',
        description="Two systems, one score.",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[
            NamedGroup(
                id="compare",
                title="Comparison",
                blocks=[ComparisonBlock(id="mix", title="Scores", aliases=["a"], method_ids=[GWP])],
            ),
            NamedGroup(
                id="rest",
                title="Rest",
                description="What the report found.",
                blocks=[
                    RollupBlock(
                        id="roll", title="Roll-up", aliases=["a"], method_id=GWP, by="source"
                    ),
                    SourceTableBlock(id="pinned", title="Pinned sources"),
                    GateBlock(id="gate", title="Gate", checks=["source_states"]),
                    NarrativeBlock(id="prose", title="Prose", body="The score moved."),
                ],
            ),
        ],
    )


def held() -> dict[str, object]:
    comparison = HydratedTable(
        kind="comparison_matrix",
        id="mix",
        title="Scores",
        state="ok",
        columns=[TableColumn(key=GWP, label="GWP100", short_label="GWP100", unit="kg CO2-Eq")],
        rows=[
            TableRow(key="a", label="a", cells=[12.5], printed=["12.5"]),
            TableRow(key="b", label="b", cells=[None], printed=[""]),
        ],
    )
    rollup = HydratedTable(
        kind="portfolio_rollup",
        id="roll",
        title="Roll-up",
        state="ok",
        method_id=GWP,
        total=12.5,
        columns=[
            TableColumn(key="score", label="score", short_label="score", unit="kg CO2-Eq"),
            TableColumn(key="share", label="share", short_label="share", unit="%"),
        ],
        rows=[TableRow(key="a", label="a", cells=[12.5, 25.0], printed=["12.5", "25.0%"])],
    )
    pinned = HydratedTable(
        kind="source_table",
        id="pinned",
        title="Pinned sources",
        state="partial",
        causes=["source_unread"],
        reason="b is system_missing",
        columns=[
            TableColumn(key="system", label="system", short_label="system"),
            TableColumn(key="quantity", label="quantity", short_label="quantity", unit="kg"),
        ],
        rows=[TableRow(key="a", label="a", cells=["Alpha", 2.0], printed=["Alpha", "2.00"])],
    )
    gate = HydratedGate(
        kind="compliance_gate",
        id="gate",
        title="Gate",
        passed=False,
        findings=[
            GateFinding(
                check="source_states",
                check_label="Source states",
                outcome="fail",
                outcome_label="fails",
                detail="a pins a hash the system has moved past",
            )
        ],
        notices=["Checked against the pinned hashes."],
    )
    check = NarrativeCheck(
        rendered=None,
        terms={},
        missing=["score:mix:a: the values hold no such figure"],
        causes=["figure_missing"],
        bare_numbers=[],
        claim_errors=[],
        staleness="broken",
        moved=[],
        moved_sources=[],
        open_points=["the score at 8 is typed, not cited"],
    )
    prose = HydratedNarrative(
        kind="narrative",
        id="prose",
        title="Prose",
        prompt="",
        check=check,
        parts=[TextPart(text="The score moved.")],
        moved=[],
    )
    return {"mix": comparison, "roll": rollup, "pinned": pinned, "gate": gate, "prose": prose}


def hydrated() -> HydratedReport:
    held_document = document()
    blocks = held()
    sources = [source()]
    sections = sections_of(
        held_document, blocks, {"a": source()}, {}, "en", titles_of(held_document)
    )
    check = report_check(held_document, 2, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=2,
        log=[
            ReportLogEntry(
                seq=1,
                timestamp=datetime(2026, 1, 1, tzinfo=UTC),
                actor=Actor(kind="person", name="carlos"),
                message="created the report",
            )
        ],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {}, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def citing_hydrated(resolved: bool = True) -> HydratedReport:
    """A report whose one chart's title cites its own total, resolved or unresolved."""
    raw = (
        "Where the footprint goes {{total:roll}}"
        if resolved
        else "Where the footprint goes {{total:nope}}"
    )
    block = RollupBlock(id="roll", title=raw, aliases=["a", "b"], method_id=GWP, by="source")
    held_document = ReportDocument(
        id=uuid.UUID(int=8),
        title="Citing study",
        description="One chart citing its total.",
        sources=[
            SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH),
            SourceRef(alias="b", product_system_id=SYSTEM, content_hash=HASH),
        ],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[block])],
    )
    sources = [source(), source(alias="b", label="b")]
    table = HydratedTable(
        kind="portfolio_rollup",
        id="roll",
        title="",
        state="ok",
        method_id=GWP,
        total=12.5,
        columns=[
            TableColumn(key="score", label="score", short_label="score", unit="kg CO2-Eq"),
            TableColumn(key="share", label="share", short_label="share", unit="%"),
        ],
        rows=[
            TableRow(
                key="a", label="a", cells=[8.0, 64.0], printed=["8.00", "64.0%"], terms=[None, None]
            ),
            TableRow(
                key="b", label="b", cells=[4.5, 36.0], printed=["4.50", "36.0%"], terms=[None, None]
            ),
        ],
    )
    values = table_values(block, table, {GWP: REPORT_GWP}, {one.alias: one for one in sources})
    titles = {block.id: title_of(raw, values, None, {}, {}, "en")}
    read = with_printed_titles(held_document, titles)
    blocks: dict[str, HydratedBlock] = {
        block.id: charted(
            read.block(block.id)[1],
            table.model_copy(update={"title": read.block(block.id)[1].title}),
            {one.alias: one for one in sources},
            "en",
        )
    }
    sections = sections_of(
        read, blocks, {one.alias: one for one in sources}, {}, "en", titles=titles
    )
    check = report_check(read, 2, sources, blocks, titles, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words("en"),
        look=look_state(held_document, ["declaration", "editorial", "plain", "sheet", "technical"]),
        seq=2,
        log=[],
        sources=sources,
        blocks=blocks,
        values=values,
        figures=[],
        methods=report_methods(read, {}),
        sections=sections,
        opening=None,
        about=about_of(read, sources, {}, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def contribution_hydrated() -> HydratedReport:
    """A report whose second section holds a contribution that states no title."""
    blocks: dict[str, HydratedBlock] = {
        "gate": HydratedGate(
            kind="compliance_gate",
            id="gate",
            title="Consistency check",
            passed=True,
            findings=[],
            notices=[],
        ),
        "by_process": HydratedTable(
            kind="contribution",
            id="by_process",
            title="",
            state="ok",
            method_id=WATER.id,
            columns=[
                TableColumn(
                    key="score",
                    label="Water use, deprivation-weighted",
                    short_label="Water use",
                    unit="m3",
                ),
                TableColumn(key="share", label="share of the total", short_label="share"),
            ],
            rows=[
                TableRow(
                    key="process-1",
                    label="Watering",
                    cells=[12.5, 100.0],
                    printed=["12.5", "100.0%"],
                )
            ],
        ),
    }
    held_document = ReportDocument(
        id=uuid.UUID(int=4),
        title="Water study",
        description="One score, by process.",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[
            NamedGroup(
                id="summary",
                title="Summary",
                blocks=[GateBlock(id="gate", title="check", checks=["source_states"])],
            ),
            NamedGroup(
                id="reading",
                title="Reading the score",
                blocks=[
                    ContributionBlock(id="by_process", alias="a", method_id=WATER.id, by="process")
                ],
            ),
        ],
    )
    sources = [source()]
    methods = {WATER.id: WATER}
    sections = sections_of(
        held_document, blocks, {"a": source()}, methods, "en", titles_of(held_document)
    )
    check = report_check(held_document, 3, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=3,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, methods),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, methods, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def credit_contribution_hydrated(apart: list[str] | None = None) -> HydratedReport:
    """A report whose one section holds a contribution whose stages include a credit."""
    block = ContributionBlock(id="by_stage", alias="a", method_id=REPORT_GWP.id, by="stage")
    sources = [report_source("a", apart=apart or [])]
    table = contribution_table(
        block,
        sources[0],
        report_staged(
            2.0,
            [
                report_stage_part("mining", 3.0, 2.0),
                report_stage_part("use", 1.0, 2.0),
                report_stage_part("end", -2.0, 2.0),
            ],
            method=REPORT_GWP,
        ),
        REPORT_GWP,
        "en",
    )
    blocks: dict[str, HydratedBlock] = {block.id: table}
    held_document = ReportDocument(
        id=uuid.UUID(int=5),
        title="Credit study",
        description="Stages with a credit.",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[NamedGroup(id="reading", title="Reading", blocks=[block])],
    )
    methods = {REPORT_GWP.id: REPORT_GWP}
    sections = sections_of(
        held_document, blocks, {"a": sources[0]}, methods, "en", titles_of(held_document)
    )
    check = report_check(held_document, 3, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=3,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, methods),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, methods, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def sheet_titles(book: zipfile.ZipFile) -> list[str | None]:
    """The name each sheet of a workbook takes, in the order it holds them."""
    root = ElementTree.fromstring(book.read("xl/workbook.xml"))
    return [sheet.get("name") for sheet in root.iter(f"{MAIN}sheet")]


def sheet_texts(book: zipfile.ZipFile, sheet: int) -> list[list[str | None]]:
    """Each row of one worksheet as the text of every cell it holds."""
    root = ElementTree.fromstring(book.read(f"xl/worksheets/sheet{sheet}.xml"))
    written: list[list[str | None]] = []
    for row in root.iter(f"{MAIN}row"):
        texts: list[str | None] = []
        for cell in row.findall(f"{MAIN}c"):
            value = cell.find(f"{MAIN}v")
            inline = cell.find(f"{MAIN}is")
            if value is not None:
                texts.append(value.text)
            elif inline is not None:
                texts.append("".join(run.text or "" for run in inline.iter(f"{MAIN}t")))
            else:
                texts.append(None)
        written.append(texts)
    return written


def test_render_report_answers_the_media_type_and_file_name_of_each_format() -> None:
    for format in MEDIA_TYPES:
        written = render_report(hydrated(), format, None if format != "pdf" else LETTERHEAD, {})
        assert written.media_type == MEDIA_TYPES[format]
        assert written.filename == f"study-of-b-2.{format}"
        assert written.content
    assert set(MEDIA_TYPES) == set(get_args(ReportFormat))
    assert MEDIA_TYPES["json"] == "application/json"
    assert MEDIA_TYPES["xlsx"].endswith("spreadsheetml.sheet")


def test_the_pdf_export_is_the_typesetter_s_bytes() -> None:
    written = render_report(hydrated(), "pdf", LETTERHEAD, {})
    assert written.content.startswith(b"%PDF-")
    assert written.media_type == "application/pdf"
    assert written.filename == "study-of-b-2.pdf"


def test_a_pdf_export_handed_no_letterhead_is_refused() -> None:
    with pytest.raises(Invalid, match="letterhead"):
        render_report(hydrated(), "pdf", None, {})


def test_the_pdf_export_of_a_report_whose_look_is_held_not_names_the_looks_held() -> None:
    report = hydrated()
    document = report.document.model_copy(update={"look": "sepia"})
    sepia = report.model_copy(
        update={
            "document": document,
            "look": look_state(
                document,
                ["briefing", "declaration", "editorial", "plain", "sheet", "technical"],
            ),
        }
    )
    with pytest.raises(NotFound) as raised:
        render_report(sepia, "pdf", LETTERHEAD, {})
    assert str(raised.value) == (
        "no look sepia; this server holds briefing, declaration, editorial, plain, sheet, technical"
    )


def test_two_exports_of_one_report_are_byte_identical() -> None:
    for format in MEDIA_TYPES:
        letterhead = None if format != "pdf" else LETTERHEAD
        assert (
            render_report(hydrated(), format, letterhead, {}).content
            == render_report(hydrated(), format, letterhead, {}).content
        )


def test_the_file_name_slugs_the_title_and_the_export_states_its_schema() -> None:
    report = hydrated()
    assert report_filename(report, "json") == "study-of-b-2.json"
    assert export_report_json(report).startswith('{\n  "report": {\n')
    assert f'"schema": {REPORT_SCHEMA}\n' in export_report_json(report)
    assert export_report_json(report).endswith("\n")


def test_the_json_export_leaves_the_log_in_the_engine() -> None:
    report = hydrated()
    written = json.loads(export_report_json(report))
    assert [entry.seq for entry in report.log] == [1]
    assert written["schema"] == REPORT_SCHEMA
    assert "log" not in written["report"]
    assert written["report"]["about"] == report.about
    assert [section["number"] for section in written["report"]["sections"]] == ["1", "2"]
    assert written["report"]["sections"][1]["items"][0]["number"] == "2.1"


def test_the_workbook_and_the_json_carry_the_same_figures() -> None:
    report = hydrated()
    assert "12.5" in export_report_json(report)
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert ["a", "12.5"] in sheet_texts(book, 3)
        assert ["a", "12.5", "25.0"] in sheet_texts(book, 4)


def test_the_workbook_names_its_overview_its_sources_its_tables_and_its_checks() -> None:
    report = hydrated()
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_titles(book) == [
            "Overview",
            "Sources",
            "1.1 Scores",
            "2.1 Roll-up",
            "2.2 Pinned sources",
            "Checks",
            "Incomplete",
        ]
        assert sheet_texts(book, 1) == [
            ["title", "description", "about", "seq", "passed"],
            ['Study of <b>&"', "Two systems, one score.", report.about, "2.0", "no"],
        ]
        assert sheet_texts(book, 3) == [
            ["row", "GWP100 [kg CO2-Eq]"],
            ["a", "12.5"],
            ["b"],
            ["note", FIXTURE_DATABASE.name],
        ]
        assert sheet_texts(book, 6) == [
            ["gate", "check", "outcome", "detail"],
            ["gate", "source_states", "fail", "a pins a hash the system has moved past"],
        ]


def test_a_spanish_workbook_names_its_sheets_in_spanish() -> None:
    english = hydrated()
    document = english.document.model_copy(update={"language": "es"})
    sections = sections_of(document, english.blocks, {"a": source()}, {}, "es", titles_of(document))
    check = report_check(document, english.seq, english.sources, english.blocks, {}, [], items={})
    report = english.model_copy(
        update={
            "document": document,
            "sections": sections,
            "about": about_of(document, english.sources, {}, "es"),
            "draft": draft_of(sections, english.blocks, check, "es"),
            "check": check,
            "words": report_words("es"),
        }
    )
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        titles = sheet_titles(book)
        assert titles[0] == "Resumen"
        assert titles[1] == "Fuentes"
        assert titles[-2] == "Comprobaciones"
        assert titles[-1] == "Incompleto"
        assert sheet_texts(book, 1)[0] == [
            "título",
            "descripción",
            "acerca de",
            "secuencia",
            "superado",
        ]
        assert sheet_texts(book, 2)[0][:3] == ["alias", "etiqueta", "sistema"]


def test_the_workbook_names_an_untitled_contribution_by_its_number_and_caption() -> None:
    report = contribution_hydrated()
    item = report.sections[1].items[0]
    assert item.caption == "Water use of a, by process"
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_titles(book) == [
            "Overview",
            "Sources",
            "2.1 Water use of a, by process",
            "Checks",
            "Incomplete",
        ]


def test_the_workbook_names_an_appendix_sheet_by_its_letter() -> None:
    report = hydrated()
    document = report.document.model_copy(update={"settings": LookSettings(appendix="rest")})
    sections = sections_of(document, report.blocks, {"a": source()}, {}, "en", titles_of(document))
    appendix = report.model_copy(update={"document": document, "sections": sections})
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(appendix))) as book:
        assert sheet_titles(book) == [
            "Overview",
            "Sources",
            "1.1 Scores",
            "A.1 Roll-up",
            "A.2 Pinned sources",
            "Checks",
            "Incomplete",
        ]


def test_a_table_sheet_heads_each_column_by_its_short_label_and_unit() -> None:
    report = contribution_hydrated()
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_texts(book, 3)[0] == ["row", "Water use [m3]", "share"]
        assert sheet_texts(book, 3)[1] == ["Watering", "12.5", "100.0"]


def test_the_workbook_keeps_the_share_column_of_a_contribution_with_a_credit() -> None:
    report = credit_contribution_hydrated()
    table = report.blocks["by_stage"]
    assert isinstance(table, HydratedTable)
    assert table.unprinted == ["share"]
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        rows = sheet_texts(book, 3)
        assert rows[0] == ["row", "Climate change: fossil, GWP100 [kg CO2-Eq]", "Own share [%]"]
        assert rows[1] == [table.rows[0].label, "3.0", "150.0"]
        assert rows[3] == [table.rows[2].label, "-2.0", "-100.0"]


def test_a_table_sheet_holds_a_separate_row_with_its_label_and_amount() -> None:
    report = credit_contribution_hydrated(apart=["end"])
    table = report.blocks["by_stage"]
    assert isinstance(table, HydratedTable)
    assert table.rows[-1].separate
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        rows = sheet_texts(book, 3)
        assert [table.rows[-1].label, "-2.0"] in rows


def test_a_table_sheet_ends_with_the_note_row_the_report_footnotes_it_by() -> None:
    report = contribution_hydrated()
    footnote = report.sections[1].items[0].footnote
    assert footnote is not None
    assert FIXTURE_DATABASE.name in footnote
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_texts(book, 3)[-1] == ["note", footnote]


def test_a_table_sheet_writes_each_note_under_the_footnote_in_the_report_s_order() -> None:
    report = hydrated()
    table = report.blocks["mix"]
    assert isinstance(table, HydratedTable)
    notes = ["first note", "second note"]
    updated = report.model_copy(
        update={"blocks": {**report.blocks, "mix": table.model_copy(update={"notes": notes})}}
    )
    footnote = report.sections[0].items[0].footnote
    assert footnote is not None
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(updated))) as book:
        rows = sheet_texts(book, 3)
    assert rows[-3:] == [
        ["note", footnote],
        ["note", "first note"],
        ["note", "second note"],
    ]


def test_a_table_sheet_the_report_footnotes_nowhere_ends_with_its_last_row() -> None:
    report = contribution_hydrated()
    bare = report.sources[0].model_copy(update={"database": None})
    sections = sections_of(
        report.document, report.blocks, {"a": bare}, {}, "en", titles_of(report.document)
    )
    assert sections[1].items[0].footnote is None
    stripped = report.model_copy(update={"sources": [bare], "sections": sections})
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(stripped))) as book:
        assert sheet_texts(book, 3)[-1] == ["Watering", "12.5", "100.0"]


def test_a_table_the_report_reads_in_no_section_is_refused() -> None:
    report = contribution_hydrated().model_copy(update={"sections": []})
    with pytest.raises(Invalid, match="the report reads no block by_process in a section"):
        export_report_xlsx(report)


def test_the_sources_sheet_states_each_source_its_database_and_its_build() -> None:
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(hydrated()))) as book:
        assert sheet_texts(book, 2) == [
            [
                "alias",
                "label",
                "system",
                "product_system_id",
                "content_hash",
                "current",
                "state",
                "database",
                "build",
                "quantity",
                "unit",
                "role",
                "variant",
            ],
            [
                "a",
                "a",
                "Alpha",
                str(SYSTEM),
                HASH,
                "yes",
                "ok",
                FIXTURE_DATABASE.name,
                build_label(FIXTURE_DATABASE.fingerprint),
                "2.0",
                "kg",
                "baseline",
            ],
        ]


def test_the_sources_sheet_reads_a_source_as_its_quantity_and_unit() -> None:
    held = source(quantity=1.0, unit="kg")
    report = hydrated().model_copy(update={"sources": [held]})
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        header, row = sheet_texts(book, 2)
    assert row[header.index("quantity")] == "1.0"
    assert row[header.index("unit")] == "kg"


def test_the_sources_sheet_adds_a_separate_column_only_where_sources_have_one() -> None:
    apart = source(alias="a", variant="v1", stages_out=["D"])
    plain = source(alias="b", variant="v2")
    report = hydrated().model_copy(update={"sources": [apart, plain]})
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        header, first, second = sheet_texts(book, 2)
    assert header[-1:] == ["reported separately"]
    assert first[header.index("reported separately")] == "D"
    assert second[header.index("reported separately")] == ""


def test_the_json_export_carries_a_gate_and_what_a_table_could_not_read() -> None:
    written = json.loads(export_report_json(hydrated()))["report"]["blocks"]
    assert written["gate"]["findings"][0]["detail"] == "a pins a hash the system has moved past"
    assert written["gate"]["notices"] == ["Checked against the pinned hashes."]
    assert written["pinned"]["reason"] == "b is system_missing"
    assert written["prose"]["check"]["open_points"] == ["the score at 8 is typed, not cited"]


RUN = uuid.UUID(int=11)
NO_RUN = "the store lists no run 10848e6d-f719-4ad2-bb01-75e880b002b2"


def unavailable_hydrated() -> HydratedReport:
    """A report whose only section holds a Monte Carlo that reads a run the store does not hold."""
    spread = SensitivityBlock(id="mc", alias="a", mode="monte_carlo", run_id=RUN)
    blocks: dict[str, HydratedBlock] = {
        "mc": HydratedTable(
            kind="sensitivity",
            id="mc",
            title="Monte Carlo spread",
            state="unavailable",
            causes=["run_missing"],
            reason=NO_RUN,
        )
    }
    held_document = ReportDocument(
        id=uuid.UUID(int=5),
        title="Spreads",
        description="One spread.",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[NamedGroup(id="uncertainty", title="Uncertainty", blocks=[spread])],
    )
    sources = [source()]
    sections = sections_of(
        held_document, blocks, {"a": source()}, {}, "en", titles_of(held_document)
    )
    check = report_check(held_document, 4, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=4,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {}, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def test_the_workbook_lists_each_block_that_draws_nothing_with_its_section() -> None:
    report = unavailable_hydrated()
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        titles = sheet_titles(book)
        assert titles[-1] == "Incomplete"
        assert sheet_texts(book, len(titles)) == [
            ["block", "section", "state", "causes", "reason"],
            ["mc", "1 Uncertainty", "unavailable", "run_missing", NO_RUN],
        ]
        assert sheet_texts(book, 1) == [
            ["title", "description", "about", "seq", "passed"],
            ["Spreads", "One spread.", report.about, "4.0", "no"],
        ]


def test_the_workbook_of_a_complete_report_lists_no_block_and_states_it_passed() -> None:
    report = contribution_hydrated()
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        titles = sheet_titles(book)
        assert titles[-1] == "Incomplete"
        assert sheet_texts(book, len(titles)) == [["block", "section", "state", "causes", "reason"]]
        assert sheet_texts(book, 1)[1][-1] == "yes"


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_workbook_lists_a_prompt_with_its_reader_line_and_not_its_words(
    language: Language,
) -> None:
    prompt = "Write the findings about the mix."
    block = NarrativeBlock(id="prose", prompt=prompt)
    check = verify_narrative(block, {}, {}, {})
    prose = HydratedNarrative(
        kind="narrative",
        id="prose",
        title="",
        prompt=prompt,
        check=check,
        runs=None,
        parts=[],
        moved=[],
    )
    held_document = ReportDocument(
        id=uuid.UUID(int=5),
        title="Prompt",
        language=language,
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[block])],
    )
    sources = [source()]
    blocks: dict[str, HydratedBlock] = {"prose": prose}
    sections = sections_of(
        held_document, blocks, {"a": source()}, {}, language, titles_of(held_document)
    )
    items = {item.id: item for section in sections for item in section.items}
    report_check_value = report_check(held_document, 4, sources, blocks, {}, [], items=items)
    report = HydratedReport(
        document=held_document,
        words=report_words(language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=4,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {}, language),
        check=report_check_value,
        draft=draft_of(sections, blocks, report_check_value, language),
    )
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        titles = sheet_titles(book)
        rows = sheet_texts(book, len(titles))
    line = (
        "This text is not written yet." if language == "en" else "Este texto aún no está escrito."
    )
    assert rows[-1][-1] == line
    assert prompt not in " ".join(cell or "" for row in rows for cell in row)


def test_the_json_export_is_schema_two_and_carries_the_check_and_each_items_gap() -> None:
    written = json.loads(export_report_json(unavailable_hydrated()))
    assert written["schema"] == 2
    assert written["report"]["check"]["incomplete"] == [
        {
            "block_id": "mc",
            "kind": "sensitivity",
            "state": "unavailable",
            "causes": ["run_missing"],
            "reason": NO_RUN,
        }
    ]
    [section] = written["report"]["sections"]
    assert [item["gap"] for item in section["items"]] == [GAP_LINES["run_missing"]]


def opening_hydrated() -> HydratedReport:
    """A report whose opening holds an answered table and one that draws nothing, and whose only
    section holds a gate."""
    blocks: dict[str, HydratedBlock] = {
        "mix": held()["mix"],
        "spread": HydratedTable(
            kind="sensitivity",
            id="spread",
            title="Monte Carlo spread",
            state="unavailable",
            causes=["run_missing"],
            reason=NO_RUN,
        ),
        "gate": held()["gate"],
    }
    document = ReportDocument(
        id=uuid.UUID(int=6),
        title="Opening study",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[
            NamedGroup(
                id="front",
                title="Page 1",
                place="opening",
                blocks=[
                    ComparisonBlock(id="mix", title="Scores", aliases=["a"], method_ids=[GWP]),
                    SensitivityBlock(id="spread", alias="a", mode="monte_carlo", run_id=RUN),
                ],
            ),
            NamedGroup(
                id="checks",
                title="Checks",
                blocks=[GateBlock(id="gate", title="Gate", checks=["source_states"])],
            ),
        ],
    )
    sources = [source()]
    opening = opening_of(document, blocks, {"a": source()}, {}, "en", titles_of(document))
    assert opening is not None
    sections = sections_of(document, blocks, {"a": source()}, {}, "en", titles_of(document))
    check = report_check(document, 5, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=document,
        words=report_words(document.language),
        look=look_state(document, ["declaration", "plain", "technical"]),
        seq=5,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(document, {}),
        opening=opening,
        sections=sections,
        about=about_of(document, sources, {}, "en"),
        check=check,
        draft=draft_of(whole_of(opening, sections), blocks, check, "en"),
    )


def test_whole_of_reads_the_opening_before_the_sections() -> None:
    report = opening_hydrated()
    assert [section.id for section in whole_of(report.opening, report.sections)] == [
        "front",
        "checks",
    ]


def test_the_workbook_names_an_opening_table_by_its_caption_alone() -> None:
    report = opening_hydrated()
    assert report.opening is not None
    [scores, _spread] = report.opening.items
    assert (scores.number, scores.caption) == (None, "Scores")
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_titles(book) == [
            "Overview",
            "Sources",
            "Scores",
            "Monte Carlo spread of a",
            "Checks",
            "Incomplete",
        ]


def test_the_workbook_lists_a_block_of_the_opening_under_its_title_alone() -> None:
    report = opening_hydrated()
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        titles = sheet_titles(book)
        assert sheet_texts(book, len(titles)) == [
            ["block", "section", "state", "causes", "reason"],
            ["spread", "Page 1", "unavailable", "run_missing", NO_RUN],
        ]


def headline_hydrated() -> HydratedReport:
    """A report whose one section holds a headline result naming a per key and a fact."""
    headline = KeyResultBlock(
        id="result",
        title="Result",
        alias="a",
        method_id=WATER.id,
        per="declared_unit",
        facts=[ResultFact(label="System boundary", key="system_boundary")],
    )
    answered = headline_of(
        headline,
        answered_source(),
        [DemandItem(ref=ForegroundRef(code="refining"), amount=1.0)],
        Score(value=4.466684873780768, unit=WATER.unit, method_id=WATER.id),
        WATER,
        "en",
        split_separate(
            report_staged(
                4.466684873780768,
                [report_stage_part("A", 4.466684873780768, 4.466684873780768)],
            ).stages
            or [],
            4.466684873780768,
            [],
        ),
    )
    held_document = ReportDocument(
        id=uuid.UUID(int=7),
        title="Headline study",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[headline])],
    )
    sources = [answered_source()]
    blocks: dict[str, HydratedBlock] = {"result": answered}
    sections = sections_of(
        held_document,
        blocks,
        {"a": answered_source()},
        {WATER.id: WATER},
        "en",
        titles_of(held_document),
    )
    check = report_check(held_document, 2, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=2,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {WATER.id: WATER}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {WATER.id: WATER}, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def answered_source() -> HydratedSource:
    """The source a headline reads, stating the two metadata keys its block names."""
    return source(metadata={"declared_unit": "one kilogram of copper", "system_boundary": "gate"})


def test_the_workbook_gives_a_headline_a_sheet_of_one_row() -> None:
    report = headline_hydrated()
    assert report.check.passed
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_titles(book) == ["Overview", "Sources", "Result", "Checks", "Incomplete"]
        assert sheet_texts(book, 3) == [
            ["result", "unit", "per", "case", "method", "System boundary"],
            [
                "8.933369747561535",
                "m3",
                "per 2 × one kilogram of copper",
                "a",
                "EF v3.1: Water use",
                "gate",
            ],
        ]


def test_the_workbook_headline_sheet_holds_the_separate_line() -> None:
    report = headline_hydrated()
    line = "Reported separately: D (-2.00 m3)."
    answered = report.blocks["result"]
    assert isinstance(answered, HydratedHeadline)
    updated = answered.model_copy(update={"separate": line})
    report = report.model_copy(update={"blocks": {**report.blocks, "result": updated}})
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        rows = sheet_texts(book, 3)
        assert line in rows[1]


def test_the_workbook_headline_sheet_holds_the_taken_line_after_the_separate_line() -> None:
    report = headline_hydrated()
    apart = "Reported separately: D (-2.00 m3)."
    taken = "This total counts amounts below zero: E (-4.00 m3)."
    answered = report.blocks["result"]
    assert isinstance(answered, HydratedHeadline)
    updated = answered.model_copy(update={"separate": apart, "taken": taken})
    report = report.model_copy(update={"blocks": {**report.blocks, "result": updated}})
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        rows = sheet_texts(book, 3)
        assert rows[0] == [
            "result",
            "unit",
            "per",
            "reported separately",
            "Counted below zero",
            "case",
            "method",
            "System boundary",
        ]
        assert [rows[1][3], rows[1][4]] == [apart, taken]


def test_the_workbook_headline_sheet_holds_the_taken_line_without_a_separate_line() -> None:
    report = headline_hydrated()
    taken = "This total counts amounts below zero: E (-4.00 m3)."
    answered = report.blocks["result"]
    assert isinstance(answered, HydratedHeadline)
    updated = answered.model_copy(update={"taken": taken})
    spanish = report.document.model_copy(update={"language": "es"})
    report = report.model_copy(
        update={"document": spanish, "blocks": {**report.blocks, "result": updated}}
    )
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        rows = sheet_texts(book, 3)
        assert rows[0] == [
            "resultado",
            "unidad",
            "por",
            "Contado bajo cero",
            "caso",
            "método",
            "System boundary",
        ]
        assert rows[1][3] == taken


def test_the_workbook_headline_sheet_holds_the_separate_line_only_where_it_has_it() -> None:
    report = headline_hydrated()
    answered = report.blocks["result"]
    assert isinstance(answered, HydratedHeadline)
    updated = answered.model_copy(update={"separate": "Reported separately: D."})
    blocks = report.model_copy(update={"blocks": {**report.blocks, "result": updated}})
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(blocks))) as book:
        rows = sheet_texts(book, 3)
        assert rows[0] == [
            "result",
            "unit",
            "per",
            "reported separately",
            "case",
            "method",
            "System boundary",
        ]
        assert rows[1][3] == "Reported separately: D."
    spanish = report.document.model_copy(update={"language": "es"})
    translated = report.model_copy(
        update={"document": spanish, "blocks": {**report.blocks, "result": updated}}
    )
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(translated))) as book:
        rows = sheet_texts(book, 3)
        assert rows[0][3] == "informado por separado"


def graph_report(
    graph: StageGraph, language: Language = "en", split: StageSplit | None = None
) -> HydratedReport:
    """A report whose one section holds this graph as a model_graph block."""
    block = ModelGraphBlock(id="model", title="The model", alias="a", method_id=GWP)
    held = source(quantity=1.0)
    held_split = (
        StageSplit(counted=[], separate=[], total=graph.total, avoided=[], counted_avoided=[])
        if split is None
        else split
    )
    answered = graph_of(block, graph, held_split, 1.0, language)
    held_document = ReportDocument(
        id=uuid.UUID(int=8),
        title="Model study",
        language=language,
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[block])],
    )
    sources = [held]
    blocks: dict[str, HydratedBlock] = {"model": answered}
    sections = sections_of(
        held_document, blocks, {"a": held}, {}, language, titles_of(held_document)
    )
    check = report_check(held_document, 2, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=2,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {}, "en"),
        check=check,
        draft=None,
    )


def no_total_hydrated() -> HydratedReport:
    """A report whose one bar chart table states no total."""
    block = RollupBlock(
        id="roll", title="Where it goes", aliases=["a", "b"], method_id=GWP, by="source"
    )
    held_document = ReportDocument(
        id=uuid.UUID(int=8),
        title="No total study",
        language="en",
        sources=[
            SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH),
            SourceRef(alias="b", product_system_id=SYSTEM, content_hash=HASH),
        ],
        groups=[NamedGroup(id="findings", title="Findings", blocks=[block])],
    )
    sources = [report_source(alias="a", label="a"), report_source(alias="b", label="b")]
    table = HydratedTable(
        kind="portfolio_rollup",
        id="roll",
        title="",
        state="ok",
        method_id=GWP,
        total=None,
        columns=[
            TableColumn(key="score", label="score", short_label="score", unit="kg CO2-Eq"),
            TableColumn(key="share", label="share", short_label="share", unit="%"),
        ],
        rows=[
            TableRow(
                key="a", label="a", cells=[2.0, 50.0], printed=["2.00", "50.0%"], terms=[None, None]
            ),
            TableRow(
                key="b", label="b", cells=[2.0, 50.0], printed=["2.00", "50.0%"], terms=[None, None]
            ),
        ],
    )
    blocks: dict[str, HydratedBlock] = {
        "roll": charted(block, table, {"a": sources[0], "b": sources[1]}, "en")
    }
    titles = titles_of(held_document)
    sections = sections_of(
        held_document, blocks, {"a": sources[0], "b": sources[1]}, {}, "en", titles=titles
    )
    check = report_check(held_document, 2, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words("en"),
        look=look_state(held_document, ["declaration", "editorial", "plain", "sheet", "technical"]),
        seq=2,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {}, "en"),
        check=check,
        draft=None,
    )


def test_the_workbook_prints_no_total_for_a_table_whose_total_is_null() -> None:
    report = no_total_hydrated()
    held = report.blocks["roll"]
    assert isinstance(held, HydratedTable)
    assert held.total is None
    assert held.drawn and held.drawn[0].form == "bars" and held.drawn[0].total == ""
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        for number in range(1, len(sheet_titles(book)) + 1):
            rows = sheet_texts(book, number)
            assert all("Total" not in str(cell) for row in rows for cell in row)


def of_a_drawn_graph() -> HydratedReport:
    """The copper model as its seven stages and ten arrows."""
    result = copper_split()
    assert result.stages is not None
    split = split_separate(result.stages, result.total.value, [])
    graph = stage_graph(copper(), {}, split, result.total.unit, 1.0, "en")
    assert graph is not None and stage_layout(graph).form == "drawn"
    return graph_report(graph, split=split)


def test_the_workbook_gives_a_model_graph_a_sheet_of_stages_and_one_of_arrows() -> None:
    report = of_a_drawn_graph()
    held = report.blocks["model"]
    assert held.form == "graph" and held.graph is not None
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_titles(book) == [
            "Overview",
            "Sources",
            "1.1 The model",
            "1.1 The model \u00b7 Arrows",
            "Checks",
            "Incomplete",
        ]
        stages = sheet_texts(book, 3)
        assert stages[0] == ["Stage", "Amount [kg CO2-Eq]", "Share [%]"]
        assert len(stages) == len(held.graph.nodes) + 1
        for row, node in zip(stages[1:], held.graph.nodes, strict=True):
            assert row[0] == node.label
            assert row[1] == str(node.score)
            assert row[2] == str(100 * node.share)
        labels = {node.key: node.label for node in held.graph.nodes}
        assert sheet_texts(book, 4) == [
            ["From", "To"],
            *[[labels[arrow.provider], labels[arrow.consumer]] for arrow in held.graph.arrows],
        ]
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(graph_report(held.graph, "es")))) as book:
        assert sheet_texts(book, 4)[0] == ["De", "A"]


def answered_nothing_hydrated() -> HydratedReport:
    """A report whose one section holds a model graph and a headline that each answer no
    figure."""
    blocks: dict[str, HydratedBlock] = {
        "model": HydratedGraph(
            kind="model_graph",
            id="model",
            title="The model",
            state="unavailable",
            causes=["no_stages"],
            reason="a states no life_cycle_stage",
        ),
        "result": HydratedHeadline(
            kind="key_result",
            id="result",
            title="Result",
            state="unavailable",
            causes=["score_missing"],
            reason="the engine answered no score for a:m_gwp",
        ),
    }
    held_document = ReportDocument(
        id=uuid.UUID(int=9),
        title="Gaps",
        description="Two blocks that answer nothing.",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[
            NamedGroup(
                id="findings",
                title="Findings",
                blocks=[
                    ModelGraphBlock(id="model", title="The model", alias="a", method_id=GWP),
                    KeyResultBlock(id="result", title="Result", alias="a", method_id=WATER.id),
                ],
            )
        ],
    )
    sources = [source()]
    sections = sections_of(
        held_document, blocks, {"a": source()}, {}, "en", titles_of(held_document)
    )
    check = report_check(held_document, 3, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=3,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {}, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def test_the_workbook_writes_no_sheet_for_a_graph_or_a_headline_that_answers_nothing() -> None:
    report = answered_nothing_hydrated()
    assert [entry.block_id for entry in report.check.incomplete] == ["model", "result"]
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_titles(book) == ["Overview", "Sources", "Checks", "Incomplete"]


def attribution_hydrated(same: bool = False) -> HydratedReport:
    """A report whose one section holds an attribution of two cases by stage."""
    block = AttributionBlock(
        id="attribution",
        title="What changes",
        base_alias="a",
        other_alias="b",
        method_id=REPORT_GWP.id,
        by="stage",
        digits=4,
    )
    base = report_source("a", label="Base")
    other = report_source("b", label="Low grade")
    base_split = report_staged(
        3.0,
        [
            report_stage_part("mining", 2.0, 3.0),
            report_stage_part("use", 1.0, 3.0),
        ],
        method=REPORT_GWP,
    )
    other_split = (
        base_split
        if same
        else report_staged(
            4.0,
            [
                report_stage_part("mining", 2.75, 4.0),
                report_stage_part("use", 1.25, 4.0),
            ],
            method=REPORT_GWP,
        )
    )
    table = attribution_table(block, base, other, base_split, other_split, REPORT_GWP, "en")
    held = charted(block, table, {"a": base, "b": other}, "en")
    held_document = ReportDocument(
        id=uuid.UUID(int=10),
        title="Attributed study",
        description="What a case changes.",
        sources=[
            SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH),
            SourceRef(alias="b", product_system_id=SYSTEM, content_hash=HASH),
        ],
        groups=[NamedGroup(id="reading", title="Reading", blocks=[block])],
    )
    sources = [base, other]
    blocks: dict[str, HydratedBlock] = {block.id: held}
    methods = {REPORT_GWP.id: REPORT_GWP}
    sections = sections_of(
        held_document, blocks, {"a": base, "b": other}, methods, "en", titles_of(held_document)
    )
    check = report_check(held_document, 3, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=3,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, methods),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, methods, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def test_the_workbook_and_the_json_carry_an_attribution_s_waterfall_with_every_column() -> None:
    report = attribution_hydrated()
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_titles(book) == [
            "Overview",
            "Sources",
            "1.1 What changes",
            "Checks",
            "Incomplete",
        ]
        sheet = sheet_texts(book, 3)
        assert sheet[0] == [
            "row",
            f"Change [{REPORT_GWP.unit}]",
            "Part of the change [%]",
            f"Running total [{REPORT_GWP.unit}]",
        ]
        assert len(sheet[1]) == 4
    exported = json.loads(export_report_json(report))
    [chart] = exported["report"]["blocks"]["attribution"]["drawn"]
    assert chart["form"] == "waterfall"


def test_the_workbook_writes_the_share_column_even_where_it_is_unprinted() -> None:
    report = attribution_hydrated(same=True)
    held = report.blocks["attribution"]
    assert held.unprinted == ["share"]
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        sheet = sheet_texts(book, 3)
        assert "Part of the change [%]" in sheet[0]


def test_a_citing_title_prints_in_the_sheet_names_cut_to_their_length() -> None:
    report = citing_hydrated()
    caption = report.blocks["roll"].title
    assert caption == "Where the footprint goes 12.5 kg CO2-Eq"
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        titles = sheet_titles(book)
        assert titles[2] == ("1.1 " + caption)[:31]
        assert all("{{" not in (name or "") for name in titles)
        cells = [
            cell
            for sheet in range(1, len(titles) + 1)
            for row in sheet_texts(book, sheet)
            for cell in row
            if cell is not None
        ]
        assert not any("{{" in cell for cell in cells)


def test_an_unresolved_title_keeps_braces_out_of_the_workbook_and_names_its_reason() -> None:
    report = citing_hydrated(resolved=False)
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        titles = sheet_titles(book)
        assert titles[2] == "1.1 m_gwp by source"
        assert all("{{" not in (name or "") for name in titles)
        rows = sheet_texts(book, len(titles))
        assert rows == [
            ["block", "section", "state", "causes", "reason"],
            [
                "roll",
                "1 Findings",
                "ok",
                "figure_missing",
                "total:nope: the report holds no value for total:nope",
            ],
        ]
        cells = [
            cell
            for sheet in range(1, len(titles) + 1)
            for row in sheet_texts(book, sheet)
            for cell in row
            if cell is not None
        ]
        assert not any("{{" in cell for cell in cells)


def test_the_json_export_keeps_the_raw_title_only_inside_the_document() -> None:
    for resolved in (True, False):
        report = citing_hydrated(resolved=resolved)
        raw = report.document.groups[0].blocks[0].title
        assert "{{" in raw
        written = json.loads(export_report_json(report))["report"]
        assert written["document"]["groups"][0]["blocks"][0]["title"] == raw
        rest = {key: value for key, value in written.items() if key != "document"}
        assert "{{" not in json.dumps(rest)
        assert json.dumps(written).count(raw) == 1
        assert written["blocks"]["roll"]["title"] == report.blocks["roll"].title


def stage_matrix_hydrated() -> HydratedReport:
    block = StageMatrixBlock(
        id="matrix",
        title="Results",
        alias="a",
        method_ids=[REPORT_GWP.id],
        stages=["A", "B", "C", "Z"],
    )
    result = report_staged(
        6.0,
        [
            report_stage_part("A", 1.0, 6.0),
            report_stage_part("B", 2.0, 6.0),
            report_stage_part("C", 3.0, 6.0),
        ],
        REPORT_GWP,
    )
    table = matrix_table(
        block, source(), {REPORT_GWP.id: result}, {REPORT_GWP.id: REPORT_GWP}, "en"
    )
    held_document = ReportDocument(
        id=uuid.UUID(int=6),
        title="Matrix study",
        description="One table of stages.",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[NamedGroup(id="reading", title="Reading", blocks=[block])],
    )
    blocks: dict[str, HydratedBlock] = {"matrix": table}
    sources = [source()]
    methods = {REPORT_GWP.id: REPORT_GWP}
    sections = sections_of(
        held_document, blocks, {"a": source()}, methods, "en", titles_of(held_document)
    )
    check = report_check(held_document, 4, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=4,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, methods),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, methods, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def test_the_workbook_holds_stage_matrix_figures_as_numbers_and_words_as_words() -> None:
    report = stage_matrix_hydrated()
    table = report.blocks["matrix"]
    assert isinstance(table, HydratedTable)
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        root = ElementTree.fromstring(book.read("xl/worksheets/sheet3.xml"))
        rows = list(root.iter(f"{MAIN}row"))
        assert sheet_texts(book, 3)[0] == [
            "row",
            "Unit",
            "A",
            "B",
            "C",
            "Z",
            "Total",
        ]
        cells = rows[1].findall(f"{MAIN}c")
        assert all(cell.find(f"{MAIN}is") is not None for cell in (cells[0], cells[1], cells[5]))
        for cell in (cells[2], cells[3], cells[4], cells[6]):
            assert cell.find(f"{MAIN}v") is not None and cell.find(f"{MAIN}is") is None
        assert sheet_texts(book, 3)[1][1] == REPORT_GWP.unit
        assert sheet_texts(book, 3)[1][5] == "not declared"
        assert float(cells[2].findtext(f"{MAIN}v")) == pytest.approx(table.rows[0].cells[1])


def parameter_table_hydrated() -> HydratedReport:
    parameters = [
        Parameter(name="ore_grade", value=0.5, unit="kg/kg", description="Ley del mineral."),
        Parameter(name="doubled", formula="ore_grade * 2", unit="kg/kg"),
    ]
    system = ProductSystem(
        id=SYSTEM,
        name="Copper",
        database=FIXTURE_DATABASE,
        parameters=parameters,
    )
    block = ParameterTableBlock(id="params", title="Parameters", alias="a")
    table = parameter_rows(block, source(), system, {"ore_grade": 0.5, "doubled": 1.0}, "en")
    held_document = ReportDocument(
        id=uuid.UUID(int=7),
        title="Parameter study",
        description="One table of parameters.",
        sources=[SourceRef(alias="a", product_system_id=SYSTEM, content_hash=HASH)],
        groups=[NamedGroup(id="reading", title="Reading", blocks=[block])],
    )
    blocks: dict[str, HydratedBlock] = {"params": table}
    sources = [source()]
    sections = sections_of(
        held_document, blocks, {"a": source()}, {}, "en", titles_of(held_document)
    )
    check = report_check(held_document, 4, sources, blocks, {}, [], items={})
    return HydratedReport(
        document=held_document,
        words=report_words(held_document.language),
        look=look_state(held_document, ["declaration", "plain", "technical"]),
        seq=4,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, {}),
        sections=sections,
        opening=None,
        about=about_of(held_document, sources, {}, "en"),
        check=check,
        draft=draft_of(sections, blocks, check, "en"),
    )


def test_the_workbook_holds_parameter_values_as_numbers_and_words_as_words() -> None:
    report = parameter_table_hydrated()
    table = report.blocks["params"]
    assert isinstance(table, HydratedTable)
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_texts(book, 3)[0] == [
            "row",
            "What it is",
            "Value",
            "Unit",
            "Spread",
            "Cases",
        ]
        root = ElementTree.fromstring(book.read("xl/worksheets/sheet3.xml"))
        rows = [row for row in root.iter(f"{MAIN}row") if len(row.findall(f"{MAIN}c")) == 6]
        value_cells = [row.findall(f"{MAIN}c")[2] for row in rows[1:]]
        assert all(
            cell.find(f"{MAIN}v") is not None and cell.find(f"{MAIN}is") is None
            for cell in value_cells
        )
        assert float(value_cells[0].findtext(f"{MAIN}v")) == pytest.approx(0.5)
        assert float(value_cells[1].findtext(f"{MAIN}v")) == pytest.approx(1.0)
        assert sheet_texts(book, 3)[1][1] == "Ley del mineral"
        assert sheet_texts(book, 3)[1][4] == "fixed"
        assert sheet_texts(book, 3)[2][4] == "calculated"
