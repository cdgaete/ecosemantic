"""Writing sheets as an .xlsx workbook with the standard library alone.

A workbook is a zip of the parts an Office workbook holds: the content types, the package's
relationships, the workbook and its relationships, the styles and one worksheet per sheet. Every
part is written in one fixed order and dated 1980, so a write of one workbook is byte for byte the
same each time. A sheet's first row states its columns in a bold header, a number is written in
the cell style that states the workbook's number format, a string is an inline string, and a cell
whose value is None is no cell at all.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence
from xml.sax.saxutils import escape

from pydantic import BaseModel

NAME_LENGTH = 31
DEFAULT_NAME = "Sheet"
REFUSED_IN_NAMES = "[]:*?/\\"
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
NUMBER_FORMAT_ID = 164
NUMBER_FORMAT_CODE = "0.000E+00"
PLAIN = 0
NUMBER = 1
HEADER = 2
DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
DOCUMENT_TYPE = f"{DOCUMENT}/officeDocument"
STYLES_TYPE = f"{DOCUMENT}/styles"
WORKSHEET_TYPE = f"{DOCUMENT}/worksheet"
PACKAGE_TYPE = "application/vnd.openxmlformats-package.relationships+xml"
WORKBOOK_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
STYLES_CONTENT = "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"
WORKSHEET_CONTENT = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
QUOTED = {'"': "&quot;"}
CONTENT_TYPES_NAME = "[Content_Types].xml"
ROOT_RELS_NAME = "_rels/.rels"
WORKBOOK_NAME = "xl/workbook.xml"
WORKBOOK_RELS_NAME = "xl/_rels/workbook.xml.rels"
STYLES_NAME = "xl/styles.xml"
SHEET_NAME = "xl/worksheets/sheet{index}.xml"


class Sheet(BaseModel):
    """One sheet of a workbook: the name it takes, the columns its first row states and the cells
    of every row beneath that header, a float as a number and a string as text."""

    name: str
    columns: list[str]
    rows: list[list[float | str | None]]


def _replaced(name: str) -> str:
    """A sheet name with each character a workbook refuses in a name replaced by `_`."""
    return "".join("_" if character in REFUSED_IN_NAMES else character for character in name)


def sheet_names(names: Sequence[str]) -> list[str]:
    """The name each sheet takes: every refused character replaced, the text cut to 31
    characters, `Sheet` where a name holds no character, and ` (2)`, ` (3)` after a
    name already taken, the suffix counted inside the 31 characters."""
    taken: list[str] = []
    for name in names:
        base = _replaced(name)[:NAME_LENGTH] or DEFAULT_NAME
        candidate = base
        count = 1
        while candidate in taken:
            count += 1
            suffix = f" ({count})"
            candidate = f"{base[: NAME_LENGTH - len(suffix)]}{suffix}"
        taken.append(candidate)
    return taken


def _letters(index: int) -> str:
    """The letters a column is named by: A, B, ... Z, AA, AB, ..."""
    letters = ""
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = f"{chr(ord('A') + remainder)}{letters}"
    return letters


def _row_xml(number: int, values: Sequence[float | str | None], style: int) -> str:
    """One row: each cell at its reference, a float in the number style and a string in the style
    this row states, and no cell where the row holds nothing."""
    cells: list[str] = []
    for column, value in enumerate(values, start=1):
        if value is None:
            continue
        reference = f"{_letters(column)}{number}"
        if isinstance(value, str):
            text = escape(value)
            cells.append(f'<c r="{reference}" s="{style}" t="inlineStr"><is><t>{text}</t></is></c>')
        else:
            cells.append(f'<c r="{reference}" s="{NUMBER}"><v>{value!r}</v></c>')
    return f'<row r="{number}">{"".join(cells)}</row>'


def _sheet_xml(sheet: Sheet) -> str:
    """One worksheet: its header row frozen above the rows that carry its figures."""
    rows = [_row_xml(1, sheet.columns, HEADER)]
    rows.extend(_row_xml(number, cells, PLAIN) for number, cells in enumerate(sheet.rows, start=2))
    pane = (
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>'
    )
    return (
        f'{DECLARATION}<worksheet xmlns="{MAIN}">'
        f'<sheetViews><sheetView workbookViewId="0">{pane}</sheetView></sheetViews>'
        f"<sheetData>{''.join(rows)}</sheetData>"
        "</worksheet>"
    )


def _content_types(names: Sequence[str]) -> str:
    """The content types of every part a workbook holds."""
    worksheets = "".join(
        f'<Override PartName="/{SHEET_NAME.format(index=index)}" '
        f'ContentType="{WORKSHEET_CONTENT}"/>'
        for index in range(1, len(names) + 1)
    )
    return (
        f'{DECLARATION}<Types xmlns="{CONTENT_TYPES}">'
        f'<Default Extension="rels" ContentType="{PACKAGE_TYPE}"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/{WORKBOOK_NAME}" ContentType="{WORKBOOK_TYPE}"/>'
        f'<Override PartName="/{STYLES_NAME}" ContentType="{STYLES_CONTENT}"/>'
        f"{worksheets}</Types>"
    )


def _root_rels() -> str:
    """The package's one relationship: the workbook it holds."""
    return (
        f'{DECLARATION}<Relationships xmlns="{PACKAGE}">'
        f'<Relationship Id="rId1" Type="{DOCUMENT_TYPE}" Target="{WORKBOOK_NAME}"/>'
        "</Relationships>"
    )


def _workbook(names: Sequence[str]) -> str:
    """The workbook naming each sheet it holds."""
    sheets = "".join(
        f'<sheet name="{escape(name, QUOTED)}" sheetId="{index}" r:id="rId{index}"/>'
        for index, name in enumerate(names, start=1)
    )
    return (
        f'{DECLARATION}<workbook xmlns="{MAIN}" xmlns:r="{DOCUMENT}">'
        f"<sheets>{sheets}</sheets></workbook>"
    )


def _workbook_rels(names: Sequence[str]) -> str:
    """The workbook's relationships: one per worksheet, then its styles."""
    worksheets = "".join(
        f'<Relationship Id="rId{index}" Type="{WORKSHEET_TYPE}" '
        f'Target="worksheets/sheet{index}.xml"/>'
        for index in range(1, len(names) + 1)
    )
    styles = f'<Relationship Id="rId{len(names) + 1}" Type="{STYLES_TYPE}" Target="styles.xml"/>'
    return f'{DECLARATION}<Relationships xmlns="{PACKAGE}">{worksheets}{styles}</Relationships>'


def _styles() -> str:
    """The three cell styles: plain text, the number format, and the bold header."""
    fonts = (
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    )
    fills = (
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
    )
    return (
        f'{DECLARATION}<styleSheet xmlns="{MAIN}">'
        '<numFmts count="1">'
        f'<numFmt numFmtId="{NUMBER_FORMAT_ID}" formatCode="{NUMBER_FORMAT_CODE}"/>'
        "</numFmts>"
        f"{fonts}{fills}"
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        "</cellStyleXfs>"
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        f'<xf numFmtId="{NUMBER_FORMAT_ID}" fontId="0" fillId="0" borderId="0" xfId="0"'
        ' applyNumberFormat="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )


def write_xlsx(sheets: Sequence[Sheet]) -> bytes:
    """A workbook holding these sheets: one zip whose parts stand in a fixed order, each dated
    1980 so two writes of one workbook are byte for byte the same."""
    names = sheet_names([sheet.name for sheet in sheets])
    parts = [
        (CONTENT_TYPES_NAME, _content_types(names)),
        (ROOT_RELS_NAME, _root_rels()),
        (WORKBOOK_NAME, _workbook(names)),
        (WORKBOOK_RELS_NAME, _workbook_rels(names)),
        (STYLES_NAME, _styles()),
    ]
    parts.extend(
        (SHEET_NAME.format(index=index), _sheet_xml(sheet))
        for index, sheet in enumerate(sheets, start=1)
    )
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, text in parts:
            entry = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, text.encode("utf-8"))
    return stream.getvalue()
