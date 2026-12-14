from __future__ import annotations

import io
import xml.etree.ElementTree as ElementTree
import zipfile

from ecosemantic.tables.xlsx import Sheet, sheet_names, write_xlsx

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def text(cell: ElementTree.Element) -> str | None:
    """The text a cell holds: its value, or the runs of an inline string joined, and None for a
    cell that states neither."""
    value = cell.find(f"{MAIN}v")
    if value is not None:
        return value.text
    inline = cell.find(f"{MAIN}is")
    if inline is None:
        return None
    return "".join(run.text or "" for run in inline.iter(f"{MAIN}t"))


def rows(book: zipfile.ZipFile, sheet: int) -> list[list[ElementTree.Element]]:
    """The cells of each row of one worksheet, as the sheet writes them."""
    root = ElementTree.fromstring(book.read(f"xl/worksheets/sheet{sheet}.xml"))
    return [row.findall(f"{MAIN}c") for row in root.iter(f"{MAIN}row")]


def test_sheet_names_cut_replace_and_deduplicate() -> None:
    assert sheet_names(["Results", "a[b]c:d*e?f/g\\h", "", "x" * 40, "Results", "Results"]) == [
        "Results",
        "a_b_c_d_e_f_g_h",
        "Sheet",
        "x" * 31,
        "Results (2)",
        "Results (3)",
    ]
    # the suffix stands inside the 31 characters a name may hold
    assert sheet_names(["y" * 40, "y" * 40]) == ["y" * 31, "y" * 27 + " (2)"]
    assert sheet_names(["Sheet", ""]) == ["Sheet", "Sheet (2)"]


def test_a_written_workbook_holds_its_parts_in_one_order() -> None:
    sheets = [
        Sheet(name="Overview", columns=["title", "seq"], rows=[["Study", 2.5]]),
        Sheet(name="Sources", columns=["alias"], rows=[["a"]]),
    ]
    with zipfile.ZipFile(io.BytesIO(write_xlsx(sheets))) as book:
        assert book.namelist() == [
            "[Content_Types].xml",
            "_rels/.rels",
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
            "xl/styles.xml",
            "xl/worksheets/sheet1.xml",
            "xl/worksheets/sheet2.xml",
        ]
        assert {entry.date_time for entry in book.infolist()} == {FIXED_TIME}
        assert {entry.compress_type for entry in book.infolist()} == {zipfile.ZIP_DEFLATED}
        workbook = ElementTree.fromstring(book.read("xl/workbook.xml"))
        assert [sheet.get("name") for sheet in workbook.iter(f"{MAIN}sheet")] == [
            "Overview",
            "Sources",
        ]


def test_a_worksheet_freezes_its_header_and_states_each_cell() -> None:
    sheets = [Sheet(name="Overview", columns=["title", "seq"], rows=[["Study", 2.5], [None, None]])]
    with zipfile.ZipFile(io.BytesIO(write_xlsx(sheets))) as book:
        root = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
        pane = root.find(f"{MAIN}sheetViews/{MAIN}sheetView/{MAIN}pane")
        assert pane is not None
        assert pane.attrib == {
            "ySplit": "1",
            "topLeftCell": "A2",
            "activePane": "bottomLeft",
            "state": "frozen",
        }
        written = rows(book, 1)
        assert [
            [(cell.get("r"), cell.get("s"), text(cell)) for cell in row] for row in written
        ] == [
            [("A1", "2", "title"), ("B1", "2", "seq")],
            [("A2", "0", "Study"), ("B2", "1", "2.5")],
            [],
        ]


def test_the_number_style_of_the_workbook_is_the_one_a_float_names() -> None:
    sheets = [Sheet(name="Overview", columns=["seq"], rows=[[2.5]])]
    with zipfile.ZipFile(io.BytesIO(write_xlsx(sheets))) as book:
        styles = ElementTree.fromstring(book.read("xl/styles.xml"))
        number = styles.find(f"{MAIN}numFmts/{MAIN}numFmt")
        assert number is not None
        assert (number.get("numFmtId"), number.get("formatCode")) == ("164", "0.000E+00")
        formats = styles.findall(f"{MAIN}cellXfs/{MAIN}xf")
        assert formats[0].get("numFmtId") == "0"
        assert formats[1].get("numFmtId") == "164"
        assert formats[2].get("applyFont") == "1"
        assert [[cell.get("s") for cell in row] for row in rows(book, 1)] == [["2"], ["1"]]


def test_a_workbook_written_twice_is_byte_identical() -> None:
    sheets = [Sheet(name="Overview", columns=["title", "seq"], rows=[["Study", 2.5], ["", None]])]
    assert write_xlsx(sheets) == write_xlsx(sheets)


def test_a_repeated_sheet_name_is_suffixed_in_the_workbook() -> None:
    sheets = [
        Sheet(name="Sources", columns=["alias"], rows=[["a"]]),
        Sheet(name="Sources", columns=["alias"], rows=[["b"]]),
    ]
    with zipfile.ZipFile(io.BytesIO(write_xlsx(sheets))) as book:
        workbook = ElementTree.fromstring(book.read("xl/workbook.xml"))
        assert [sheet.get("name") for sheet in workbook.iter(f"{MAIN}sheet")] == [
            "Sources",
            "Sources (2)",
        ]
