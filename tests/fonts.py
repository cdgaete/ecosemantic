"""The font tables the tests read: the character map, and the advance each character takes."""

from __future__ import annotations

import struct
from pathlib import Path

UNICODE = 0
WINDOWS_UNICODE = 1
WINDOWS_FULL = 10
FORMAT_4 = 4
FORMAT_12 = 12


def table_offset(data: bytes, tag: bytes) -> int:
    """Where the font's table of this tag starts."""
    tables = struct.unpack(">H", data[4:6])[0]
    for index in range(tables):
        at = 12 + 16 * index
        name, _, offset, _ = struct.unpack(">4sIII", data[at : at + 16])
        if name == tag:
            return offset
    raise AssertionError(f"the font holds no {tag.decode()} table")


def glyphs(font: Path) -> dict[int, int]:
    """Each character code the font maps to its glyph, read from the format 4 and format 12
    subtables of its cmap table that name a Unicode mapping."""
    data = font.read_bytes()
    cmap = table_offset(data, b"cmap")
    records = struct.unpack(">H", data[cmap + 2 : cmap + 4])[0]
    found: dict[int, int] = {}
    for index in range(records):
        at = cmap + 4 + 8 * index
        platform, encoding, offset = struct.unpack(">HHI", data[at : at + 8])
        if platform == UNICODE or (platform == 3 and encoding in (WINDOWS_UNICODE, WINDOWS_FULL)):
            found.update(subtable(data, cmap + offset))
    return found


def character_map(font: Path) -> set[int]:
    """Every character code the font maps."""
    return set(glyphs(font))


def advances(font: Path) -> dict[int, float]:
    """Each character's advance in em, read from the font's head, hhea and hmtx tables."""
    data = font.read_bytes()
    head = table_offset(data, b"head")
    units = struct.unpack(">H", data[head + 18 : head + 20])[0]
    hhea = table_offset(data, b"hhea")
    metrics = struct.unpack(">H", data[hhea + 34 : hhea + 36])[0]
    hmtx = table_offset(data, b"hmtx")
    return {
        code: struct.unpack(">H", data[hmtx + 4 * min(glyph, metrics - 1) :][:2])[0] / units
        for code, glyph in glyphs(font).items()
    }


def subtable(data: bytes, table: int) -> dict[int, int]:
    """Each character code one cmap subtable maps to its glyph."""
    form = struct.unpack(">H", data[table : table + 2])[0]
    if form == FORMAT_4:
        return format_4(data, table)
    if form == FORMAT_12:
        return format_12(data, table)
    raise AssertionError(f"the font holds a format {form} subtable, not a 4 or a 12")


def format_4(data: bytes, table: int) -> dict[int, int]:
    """Each character code a format 4 segment mapping maps, the glyph it leaves at 0 left out: the
    offsets of a segment's range count from that segment's own entry in the offsets array."""
    segments = struct.unpack(">H", data[table + 6 : table + 8])[0] // 2
    ends_at = table + 14
    starts_at = ends_at + 2 * segments + 2
    deltas_at = starts_at + 2 * segments
    offsets_at = deltas_at + 2 * segments
    ends = struct.unpack(f">{segments}H", data[ends_at : ends_at + 2 * segments])
    starts = struct.unpack(f">{segments}H", data[starts_at : starts_at + 2 * segments])
    deltas = struct.unpack(f">{segments}h", data[deltas_at : deltas_at + 2 * segments])
    offsets = struct.unpack(f">{segments}H", data[offsets_at : offsets_at + 2 * segments])
    found: dict[int, int] = {}
    for index, (start, end, delta, offset) in enumerate(
        zip(starts, ends, deltas, offsets, strict=True)
    ):
        if start == 0xFFFF:
            continue
        for code in range(start, end + 1):
            if offset == 0:
                glyph = (code + delta) & 0xFFFF
            else:
                at = offsets_at + 2 * index + offset + 2 * (code - start)
                glyph = struct.unpack(">H", data[at : at + 2])[0]
                if glyph != 0:
                    glyph = (glyph + delta) & 0xFFFF
            if glyph != 0:
                found[code] = glyph
    return found


def format_12(data: bytes, table: int) -> dict[int, int]:
    """Each character code a format 12 group mapping maps to its glyph."""
    groups = struct.unpack(">I", data[table + 12 : table + 16])[0]
    found: dict[int, int] = {}
    for index in range(groups):
        at = table + 16 + 12 * index
        start, end, first = struct.unpack(">III", data[at : at + 12])
        for code in range(start, end + 1):
            found[code] = first + code - start
    return found
