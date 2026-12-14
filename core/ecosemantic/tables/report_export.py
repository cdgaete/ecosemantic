"""A hydrated report as one self-contained document: a PDF typeset in the look it names, a workbook
for a spreadsheet and JSON for a machine.

Every export is deterministic: the workbook's parts are dated 1980 and written in one order, the
JSON sorts its keys, and the PDF is compiled by the typesetter from the report's own data. The
figures an export prints are the ones hydration answered, so a number reads the same in the PDF,
in the workbook and in the JSON.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never

from ecosemantic.compute.reports import (
    HydratedGate,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    SectionItem,
    TableColumn,
)
from ecosemantic.errors import Invalid, build_label
from ecosemantic.model.refs import slug
from ecosemantic.ports.reports import ReportFormat
from ecosemantic.tables.typeset import Letterhead, typeset_report
from ecosemantic.tables.xlsx import Sheet, write_xlsx

REPORT_SCHEMA = 1
MEDIA_TYPES: dict[ReportFormat, str] = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
}
OVERVIEW = "Overview"
SOURCES = "Sources"
CHECKS = "Checks"
ROW = "row"
NOTE = "note"
NO_DATABASE = "no database"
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


@dataclass(frozen=True)
class ReportFile:
    """One export of a report: the bytes it holds, the file name it takes and the media type a
    server answers it as."""

    content: bytes
    filename: str
    media_type: str


def _database(source: HydratedSource) -> str:
    """The background database a source was read on, `no database` where it names none."""
    return NO_DATABASE if source.database is None else source.database.name


def _build(source: HydratedSource) -> str:
    """The build a source's database was read at, `no build` where it names none."""
    return build_label(None if source.database is None else source.database.fingerprint)


def _header(column: TableColumn, label: str) -> str:
    """A column's header as one export heads it: the label that export reads the column by, and
    its unit in brackets where the column states one."""
    return label if column.unit is None else f"{label} [{column.unit}]"


def _items(hydrated: HydratedReport) -> dict[str, SectionItem]:
    """Each block of the report as the section item it is read by, keyed by the block's id."""
    return {item.id: item for section in hydrated.sections for item in section.items}


def _item(items: dict[str, SectionItem], block_id: str) -> SectionItem:
    """The section item a block is read by, refused where the report numbers no such block."""
    if block_id not in items:
        raise Invalid(f"the report reads no block {block_id} in a section")
    return items[block_id]


def _sheet_name(item: SectionItem) -> str:
    """The name a table's sheet takes: the number it is read by and its caption, or its caption
    alone where the report numbers it nowhere."""
    return item.caption if item.number is None else f"{item.number} {item.caption}"


def _table_sheet(table: HydratedTable, item: SectionItem) -> Sheet:
    """One hydrated table as a sheet, named by the number and caption the report reads it by: a
    header naming each column by its short label and unit, one row per row of the table with its
    label first, and the footnote the report states its figures by."""
    rows = [[row.label, *row.cells] for row in table.rows]
    if item.footnote is not None:
        rows.append([NOTE, item.footnote])
    return Sheet(
        name=_sheet_name(item),
        columns=[ROW, *(_header(column, column.short_label) for column in table.columns)],
        rows=rows,
    )


def _sources_sheet(sources: Sequence[HydratedSource]) -> Sheet:
    """Each source the report pins, the hash it was read at, the database and build it came from,
    and what of it a reader needs to tell one source from another."""
    return Sheet(
        name=SOURCES,
        columns=list(SOURCE_FIELDS),
        rows=[
            [
                source.alias,
                source.label,
                source.name,
                str(source.product_system_id),
                source.content_hash,
                "yes" if source.current else "no",
                source.state,
                _database(source),
                _build(source),
                source.quantity,
                source.unit,
                source.role,
                source.variant,
            ]
            for source in sources
        ],
    )


def _checks_sheet(gates: Sequence[HydratedGate]) -> Sheet:
    """Every check those gates ran, the gate it belongs to and what it found."""
    return Sheet(
        name=CHECKS,
        columns=["gate", "check", "outcome", "detail"],
        rows=[
            [gate.id, finding.check, finding.outcome, finding.detail]
            for gate in gates
            for finding in gate.findings
        ],
    )


def export_report_xlsx(hydrated: HydratedReport) -> bytes:
    """The report as a workbook: an overview of its title, description, about line and seq, its
    sources, one sheet per hydrated table in group order named by the number and caption it is
    read by, and the checks its gates ran."""
    blocks = [hydrated.blocks[block.id] for block in hydrated.document.blocks()]
    tables = [block for block in blocks if isinstance(block, HydratedTable)]
    gates = [block for block in blocks if isinstance(block, HydratedGate)]
    document = hydrated.document
    items = _items(hydrated)
    overview = Sheet(
        name=OVERVIEW,
        columns=["title", "description", "about", "seq"],
        rows=[[document.title, document.description, hydrated.about, float(hydrated.seq)]],
    )
    sheets = [
        overview,
        _sources_sheet(hydrated.sources),
        *(_table_sheet(table, _item(items, table.id)) for table in tables),
        _checks_sheet(gates),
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
    hydrated: HydratedReport, format: ReportFormat, letterhead: Letterhead | None
) -> ReportFile:
    """One export of this report: its bytes, its file name and the media type it is served as. A
    PDF is typeset in the look the report names, under the letterhead an exporter is handed."""
    if format == "pdf":
        if letterhead is None:
            raise Invalid("a PDF export is typeset under a brand; it is handed no letterhead")
        content = typeset_report(hydrated, letterhead)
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
