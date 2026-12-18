from __future__ import annotations

import io
import json
import uuid
import xml.etree.ElementTree as ElementTree
import zipfile
from datetime import UTC, datetime
from typing import get_args

import pytest

from ecosemantic.compute.presentation import about_of, report_methods, sections_of
from ecosemantic.compute.reports import (
    GateFinding,
    HydratedBlock,
    HydratedGate,
    HydratedNarrative,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    NarrativeCheck,
    TableColumn,
    TableRow,
    TextPart,
    look_state,
    report_check,
)
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.errors import Invalid, NotFound, build_label
from ecosemantic.model.entities import Actor, Method
from ecosemantic.ports.brand import Brand
from ecosemantic.ports.reports import (
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    NamedGroup,
    NarrativeBlock,
    ReportDocument,
    ReportFormat,
    ReportLogEntry,
    RollupBlock,
    SourceRef,
    SourceTableBlock,
)
from ecosemantic.tables.report_export import (
    MEDIA_TYPES,
    REPORT_SCHEMA,
    export_report_json,
    export_report_xlsx,
    render_report,
    report_filename,
)
from ecosemantic.tables.typeset import Letterhead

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
                outcome="fail",
                detail="a pins a hash the system has moved past",
            )
        ],
        notices=["Checked against the pinned hashes."],
    )
    check = NarrativeCheck(
        rendered=None,
        terms={},
        missing=["score:mix:a: the values hold no such figure"],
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
        check=check,
        parts=[TextPart(text="The score moved.")],
        moved=[],
    )
    return {"mix": comparison, "roll": rollup, "pinned": pinned, "gate": gate, "prose": prose}


def hydrated() -> HydratedReport:
    held_document = document()
    blocks = held()
    sources = [source()]
    return HydratedReport(
        document=held_document,
        look=look_state(held_document.look, ["declaration", "plain", "technical"]),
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
        sections=sections_of(held_document, blocks, {"a": source()}, {}),
        about=about_of(held_document, sources, {}),
        check=report_check(held_document, 2, sources, blocks),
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
    return HydratedReport(
        document=held_document,
        look=look_state(held_document.look, ["declaration", "plain", "technical"]),
        seq=3,
        log=[],
        sources=sources,
        blocks=blocks,
        values={},
        figures=[],
        methods=report_methods(held_document, methods),
        sections=sections_of(held_document, blocks, {"a": source()}, methods),
        about=about_of(held_document, sources, methods),
        check=report_check(held_document, 3, sources, blocks),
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
        written = render_report(hydrated(), format, None if format != "pdf" else LETTERHEAD)
        assert written.media_type == MEDIA_TYPES[format]
        assert written.filename == f"study-of-b-2.{format}"
        assert written.content
    assert set(MEDIA_TYPES) == set(get_args(ReportFormat))
    assert MEDIA_TYPES["json"] == "application/json"
    assert MEDIA_TYPES["xlsx"].endswith("spreadsheetml.sheet")


def test_the_pdf_export_is_the_typesetter_s_bytes() -> None:
    written = render_report(hydrated(), "pdf", LETTERHEAD)
    assert written.content.startswith(b"%PDF-")
    assert written.media_type == "application/pdf"
    assert written.filename == "study-of-b-2.pdf"


def test_a_pdf_export_handed_no_letterhead_is_refused() -> None:
    with pytest.raises(Invalid, match="letterhead"):
        render_report(hydrated(), "pdf", None)


def test_the_pdf_export_of_a_report_whose_look_is_held_not_names_the_looks_held() -> None:
    report = hydrated()
    sepia = report.model_copy(
        update={"document": report.document.model_copy(update={"look": "sepia"})}
    )
    with pytest.raises(NotFound) as raised:
        render_report(sepia, "pdf", LETTERHEAD)
    assert str(raised.value) == "no look sepia; this server holds declaration, plain, technical"


def test_two_exports_of_one_report_are_byte_identical() -> None:
    for format in MEDIA_TYPES:
        letterhead = None if format != "pdf" else LETTERHEAD
        assert (
            render_report(hydrated(), format, letterhead).content
            == render_report(hydrated(), format, letterhead).content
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
        ]
        assert sheet_texts(book, 1) == [
            ["title", "description", "about", "seq"],
            ['Study of <b>&"', "Two systems, one score.", report.about, "2.0"],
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
        ]


def test_a_table_sheet_heads_each_column_by_its_short_label_and_unit() -> None:
    report = contribution_hydrated()
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_texts(book, 3)[0] == ["row", "Water use [m3]", "share"]
        assert sheet_texts(book, 3)[1] == ["Watering", "12.5", "100.0"]


def test_a_table_sheet_ends_with_the_note_row_the_report_footnotes_it_by() -> None:
    report = contribution_hydrated()
    footnote = report.sections[1].items[0].footnote
    assert footnote is not None
    assert FIXTURE_DATABASE.name in footnote
    with zipfile.ZipFile(io.BytesIO(export_report_xlsx(report))) as book:
        assert sheet_texts(book, 3)[-1] == ["note", footnote]


def test_a_table_sheet_the_report_footnotes_nowhere_ends_with_its_last_row() -> None:
    report = contribution_hydrated()
    bare = report.sources[0].model_copy(update={"database": None})
    sections = sections_of(report.document, report.blocks, {"a": bare}, {})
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


def test_the_json_export_carries_a_gate_and_what_a_table_could_not_read() -> None:
    written = json.loads(export_report_json(hydrated()))["report"]["blocks"]
    assert written["gate"]["findings"][0]["detail"] == "a pins a hash the system has moved past"
    assert written["gate"]["notices"] == ["Checked against the pinned hashes."]
    assert written["pinned"]["reason"] == "b is system_missing"
    assert written["prose"]["check"]["open_points"] == ["the score at 8 is typed, not cited"]
