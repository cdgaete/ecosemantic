"""A hydrated report as one self-contained document: a PDF typeset in the look it names, a workbook
for a spreadsheet and JSON for a machine.

Every export is deterministic: the workbook's parts are dated 1980 and written in one order, the
JSON sorts its keys, and the PDF is compiled by the typesetter from the report's own data. The
figures an export prints are the ones hydration answered, so a number reads the same in the PDF,
in the workbook and in the JSON.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import assert_never

from ecosemantic.compute.presentation import GAP_KEYS, whole_of
from ecosemantic.compute.reports import (
    HydratedGate,
    HydratedGraph,
    HydratedHeadline,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    IncompleteBlock,
    SectionItem,
    TableColumn,
    reading_of,
    separate_names,
)
from ecosemantic.compute.stage_graph import StageGraph
from ecosemantic.compute.words import WordKey, said
from ecosemantic.errors import Invalid, build_label
from ecosemantic.model.refs import slug
from ecosemantic.ports.reports import Language, ReportFormat
from ecosemantic.tables.typeset import Letterhead, typeset_report
from ecosemantic.tables.xlsx import Sheet, write_xlsx

REPORT_SCHEMA = 2
MEDIA_TYPES: dict[ReportFormat, str] = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
}
SOURCE_FIELDS = (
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
)
SOURCE_HEADINGS: dict[str, WordKey] = {
    "alias": "workbook_source_alias",
    "label": "workbook_source_label",
    "system": "workbook_source_system",
    "product_system_id": "workbook_source_product_system_id",
    "content_hash": "workbook_source_content_hash",
    "current": "workbook_source_current",
    "state": "workbook_source_state",
    "database": "workbook_source_database",
    "build": "workbook_source_build",
    "quantity": "workbook_source_quantity",
    "unit": "workbook_source_unit",
    "role": "workbook_source_role",
    "variant": "workbook_source_variant",
}


@dataclass(frozen=True)
class ReportFile:
    """One export of a report: the bytes it holds, the file name it takes and the media type a
    server answers it as."""

    content: bytes
    filename: str
    media_type: str


def _database(source: HydratedSource, language: Language) -> str:
    """The background database a source was read on, `no database` where it names none."""
    return (
        said("workbook_no_database", language) if source.database is None else source.database.name
    )


def _build(source: HydratedSource) -> str:
    """The build a source's database was read at, `no build` where it names none."""
    return build_label(None if source.database is None else source.database.fingerprint)


def _header(column: TableColumn, label: str) -> str:
    """A column's header as one export heads it: the label that export reads the column by, and
    its unit in brackets where the column states one."""
    return label if column.unit is None else f"{label} [{column.unit}]"


def _items(hydrated: HydratedReport) -> dict[str, SectionItem]:
    """Each block of the report as the section item it is read by, the opening's first, keyed by
    the block's id."""
    whole = whole_of(hydrated.opening, hydrated.sections)
    return {item.id: item for section in whole for item in section.items}


def _item(items: dict[str, SectionItem], block_id: str) -> SectionItem:
    """The section item a block is read by, refused where the report numbers no such block."""
    if block_id not in items:
        raise Invalid(f"the report reads no block {block_id} in a section")
    return items[block_id]


def _sheet_name(item: SectionItem) -> str:
    """The name a table's sheet takes: the number it is read by and its caption, or its caption
    alone where the report numbers it nowhere."""
    return reading_of(item)


def _table_sheet(table: HydratedTable, item: SectionItem, language: Language) -> Sheet:
    """One hydrated table as a sheet, named by the number and caption the report reads it by: a
    header naming each column by its short label and unit, one row per row of the table with its
    label first, the footnote the report states its figures by and each note under the table in
    the order the report prints them."""
    rows = [[row.label, *row.cells] for row in table.rows]
    if item.footnote is not None:
        rows.append([said("workbook_note", language), item.footnote])
    for note in table.notes:
        rows.append([said("workbook_note", language), note])
    return Sheet(
        name=_sheet_name(item),
        columns=[
            said("workbook_row", language),
            *(_header(column, column.short_label) for column in table.columns),
        ],
        rows=rows,
    )


def _headline_sheet(headline: HydratedHeadline, item: SectionItem, language: Language) -> Sheet:
    """One hydrated headline as a sheet of one row, named by the number and caption the report
    reads it by: its result, its unit, what it is per, the stages reported separately and the
    amounts below zero where it states them, its case, its method, and each fact under its own
    label."""
    columns = [
        said("workbook_result", language),
        said("workbook_unit", language),
        said("workbook_per", language),
    ]
    values: list[float | str | None] = [
        headline.value,
        headline.unit,
        headline.per,
    ]
    if headline.separate != "":
        columns.append(said("workbook_separate", language))
        values.append(headline.separate)
    if headline.taken != "":
        columns.append(said("workbook_taken", language))
        values.append(headline.taken)
    columns.extend(
        [
            said("workbook_case", language),
            said("workbook_method", language),
            *(fact.label for fact in headline.facts),
        ]
    )
    values.extend([headline.case, headline.method, *(fact.value for fact in headline.facts)])
    return Sheet(
        name=_sheet_name(item),
        columns=columns,
        rows=[values],
    )


def _graph_sheets(stage_graph: StageGraph, item: SectionItem, language: Language) -> list[Sheet]:
    """One model graph as two sheets, named by the number and caption the report reads it by: a
    row per stage stating its amount and its share of the total where it prints one, and a row per
    arrow stating the stage that supplies and the stage it supplies."""
    stages = Sheet(
        name=_sheet_name(item),
        columns=[
            said("workbook_stage", language),
            f"{said('workbook_amount', language)} [{stage_graph.unit}]",
            f"{said('workbook_share', language)} [%]",
        ],
        rows=[
            [
                node.label,
                node.score,
                None if node.share is None else 100 * node.share,
            ]
            for node in stage_graph.nodes
        ],
    )
    labels = {node.key: node.label for node in stage_graph.nodes}
    arrows = Sheet(
        name=f"{_sheet_name(item)} · {said('workbook_arrows', language)}",
        columns=[said("workbook_from", language), said("workbook_to", language)],
        rows=[[labels[arrow.provider], labels[arrow.consumer]] for arrow in stage_graph.arrows],
    )
    return [stages, arrows]


def _sources_sheet(sources: Sequence[HydratedSource], language: Language) -> Sheet:
    """Each source the report pins, the hash it was read at, the database and build it came from,
    what of it a reader needs to tell one source from another, and the parts it reports separately
    where any source states them."""
    show_separate = any(separate_names(source) for source in sources)
    columns = [said(SOURCE_HEADINGS[field], language) for field in SOURCE_FIELDS]
    if show_separate:
        columns.append(said("workbook_separate", language))
    rows: list[list[float | str | None]] = []
    for source in sources:
        row: list[float | str | None] = [
            source.alias,
            source.label,
            source.name,
            str(source.product_system_id),
            source.content_hash,
            said("yes", language) if source.current else said("no", language),
            source.state,
            _database(source, language),
            _build(source),
            source.quantity,
            source.unit,
            source.role,
            source.variant,
        ]
        if show_separate:
            row.append(", ".join(separate_names(source)))
        rows.append(row)
    return Sheet(
        name=said("workbook_sources", language),
        columns=columns,
        rows=rows,
    )


def _checks_sheet(gates: Sequence[HydratedGate], language: Language) -> Sheet:
    """Every check those gates ran, the gate it belongs to and what it found."""
    return Sheet(
        name=said("workbook_checks", language),
        columns=[
            said("workbook_gate", language),
            said("workbook_check", language),
            said("workbook_outcome", language),
            said("workbook_detail", language),
        ],
        rows=[
            [gate.id, finding.check, finding.outcome, finding.detail]
            for gate in gates
            for finding in gate.findings
        ],
    )


def _section_of(hydrated: HydratedReport, block_id: str) -> str:
    """The number and title the section a block sits in is read by, its title alone where that
    section is the opening, refused where the report reads no such block in a section."""
    for section in whole_of(hydrated.opening, hydrated.sections):
        if any(item.id == block_id for item in section.items):
            return section.title if section.number is None else f"{section.number} {section.title}"
    raise Invalid(f"the report reads no block {block_id} in a section")


def _incomplete_sheet(hydrated: HydratedReport, language: Language) -> Sheet:
    """Each block of the report that draws no figure or no prose, with the section it sits in,
    the state it was read in, the causes it names and the reason the engine holds."""
    return Sheet(
        name=said("workbook_incomplete", language),
        columns=[
            said("workbook_block", language),
            said("workbook_section", language),
            said("workbook_state", language),
            said("workbook_causes", language),
            said("workbook_reason", language),
        ],
        rows=[
            [
                entry.block_id,
                _section_of(hydrated, entry.block_id),
                entry.state,
                ", ".join(entry.causes),
                _incomplete_reason(entry, language),
            ]
            for entry in hydrated.check.incomplete
        ],
    )


def _incomplete_reason(entry: IncompleteBlock, language: Language) -> str:
    """What the workbook prints for a block that draws nothing: the reader's line where its
    cause is an unanswered prompt, and the engine's reason otherwise."""
    if "prompt_unanswered" in entry.causes:
        return said(GAP_KEYS["prompt_unanswered"], language)
    return entry.reason


def export_report_xlsx(hydrated: HydratedReport) -> bytes:
    """The report as a workbook: an overview of its title, description, about line, seq and whether
    it passes, its sources, one sheet per hydrated table, one row per hydrated headline and the
    stages and the arrows of each model graph in group order named by the number and caption it is
    read by, the checks its gates ran, and one sheet listing each block that draws no figure or no
    prose, its header alone where the report is complete."""
    blocks = [hydrated.blocks[block.id] for block in hydrated.document.blocks()]
    tables = [block for block in blocks if isinstance(block, HydratedTable)]
    headlines = [block for block in blocks if isinstance(block, HydratedHeadline)]
    graphs = [block for block in blocks if isinstance(block, HydratedGraph)]
    gates = [block for block in blocks if isinstance(block, HydratedGate)]
    document = hydrated.document
    language = document.language
    items = _items(hydrated)
    overview = Sheet(
        name=said("workbook_overview", language),
        columns=[
            said("workbook_title", language),
            said("workbook_description", language),
            said("workbook_about", language),
            said("workbook_seq", language),
            said("workbook_passed", language),
        ],
        rows=[
            [
                document.title,
                document.description,
                hydrated.about,
                float(hydrated.seq),
                said("yes", language) if hydrated.check.passed else said("no", language),
            ]
        ],
    )
    sheets = [
        overview,
        _sources_sheet(hydrated.sources, language),
        *(_table_sheet(table, _item(items, table.id), language) for table in tables),
        *(
            _headline_sheet(headline, _item(items, headline.id), language)
            for headline in headlines
            if headline.value is not None
        ),
        *(
            sheet
            for graph in graphs
            if graph.graph is not None
            for sheet in _graph_sheets(graph.graph, _item(items, graph.id), language)
        ),
        _checks_sheet(gates, language),
        _incomplete_sheet(hydrated, language),
    ]
    return write_xlsx(sheets)


def export_report_json(hydrated: HydratedReport) -> str:
    """The report and every figure its blocks answered as one JSON document, its keys sorted and
    the schema it was written at stated first; the log stays in the engine."""
    return (
        json.dumps(
            {
                "schema": REPORT_SCHEMA,
                "report": hydrated.model_dump(mode="json", exclude={"log"}),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def report_filename(hydrated: HydratedReport, format: ReportFormat) -> str:
    """The file name an export takes: the report's title as a slug and the seq it was read at."""
    return f"{slug(hydrated.document.title, '-')}-{hydrated.seq}.{format}"


def render_report(
    hydrated: HydratedReport,
    format: ReportFormat,
    letterhead: Letterhead | None,
    images: Mapping[str, bytes],
) -> ReportFile:
    """One export of this report: its bytes, its file name and the media type it is served as. A
    PDF is typeset in the look the report names, under the letterhead an exporter is handed and
    with the bytes of each image the report holds, keyed by the id of the block that reads it."""
    if format == "pdf":
        if letterhead is None:
            raise Invalid("a PDF export is typeset under a brand; it is handed no letterhead")
        content = typeset_report(hydrated, letterhead, images)
    elif format == "json":
        content = export_report_json(hydrated).encode("utf-8")
    elif format == "xlsx":
        content = export_report_xlsx(hydrated)
    else:
        assert_never(format)
    return ReportFile(
        content=content,
        filename=report_filename(hydrated, format),
        media_type=MEDIA_TYPES[format],
    )
