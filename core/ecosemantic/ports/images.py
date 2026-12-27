"""The bytes of a product image: the kind its first bytes name, the size its header states, and
the limits a report holds one within."""

from __future__ import annotations

import hashlib
import re
import struct
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ecosemantic.errors import Invalid

ImageKind = Literal["png", "jpeg"]
IMAGE_MEDIA: dict[ImageKind, str] = {"png": "image/png", "jpeg": "image/jpeg"}
IMAGE_SUFFIXES: dict[ImageKind, str] = {"png": "png", "jpeg": "jpg"}
REPORT_IMAGE_BYTES = 10_000_000
REPORT_IMAGE_PIXELS = 50_000_000
PNG_HEAD = bytes([137, 80, 78, 71, 13, 10, 26, 10])
JPEG_HEAD = bytes([255, 216, 255])
SHA256 = re.compile(r"[0-9a-f]{64}")
PNG_TYPE_AT = 12
PNG_SIZE_AT = 16
JPEG_FRAMES = frozenset(
    [0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF]
)
JPEG_EXIF = 0xE1
JPEG_SCAN = 0xDA
JPEG_END = 0xD9
EXIF_HEAD = b"Exif" + bytes(2)
ORIENTATION_TAG = 0x0112
TURNED = frozenset([5, 6, 7, 8])


class ReportImage(BaseModel):
    """An image a report holds: the kind its first bytes name, its SHA-256, and the width and
    height it shows at, turned where its EXIF orientation turns it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ImageKind
    sha256: str
    width: int
    height: int


def image_kind(content: bytes, what: str) -> ImageKind:
    """The kind of image the content's first bytes name, Invalid naming `what` for bytes that are
    neither a PNG nor a JPEG."""
    if content.startswith(PNG_HEAD):
        return "png"
    if content.startswith(JPEG_HEAD):
        return "jpeg"
    raise Invalid(f"{what} of {content[:8]!r} is neither a PNG nor a JPEG")


def image_file(kind: ImageKind, sha256: str) -> str:
    """The name an image is held under: its SHA-256 and the suffix its kind takes."""
    return f"{sha256}.{IMAGE_SUFFIXES[kind]}"


def _png_size(content: bytes) -> tuple[int, int]:
    """The width and height a PNG's IHDR chunk states, Invalid for a header that ends before it."""
    if len(content) < PNG_SIZE_AT + 8 or content[PNG_TYPE_AT:PNG_SIZE_AT] != b"IHDR":
        raise Invalid("a PNG of no IHDR chunk at its head states no size")
    width, height = struct.unpack(">II", content[PNG_SIZE_AT : PNG_SIZE_AT + 8])
    if width == 0 or height == 0:
        raise Invalid(f"a PNG of {width} by {height} pixels holds no picture")
    return width, height


def _orientation(block: bytes) -> int:
    """The orientation an EXIF block states, and 1 where it states none: an EXIF block this reads
    no orientation from leaves the picture as its frame draws it."""
    if not block.startswith(EXIF_HEAD):
        return 1
    tiff = block[len(EXIF_HEAD) :]
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if order is None or len(tiff) < 8:
        return 1
    if struct.unpack(f"{order}H", tiff[2:4])[0] != 42:
        return 1
    first = struct.unpack(f"{order}I", tiff[4:8])[0]
    if first + 2 > len(tiff):
        return 1
    entries = struct.unpack(f"{order}H", tiff[first : first + 2])[0]
    for index in range(entries):
        at = first + 2 + index * 12
        if at + 12 > len(tiff):
            return 1
        tag, kind, count = struct.unpack(f"{order}HHI", tiff[at : at + 8])
        if tag == ORIENTATION_TAG and kind == 3 and count == 1:
            return struct.unpack(f"{order}H", tiff[at + 8 : at + 10])[0]
    return 1


def _jpeg_frame(content: bytes) -> tuple[int, int, int]:
    """The width, height and EXIF orientation a JPEG states before its scan begins, Invalid where
    its header ends before a frame states a size."""
    at = 2
    found: tuple[int, int] | None = None
    orientation = 1
    while at + 4 <= len(content):
        if content[at] != 0xFF:
            raise Invalid(f"a JPEG of no marker at byte {at} states no size")
        marker = content[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if marker in (JPEG_SCAN, JPEG_END):
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            at += 2
            continue
        length = struct.unpack(">H", content[at + 2 : at + 4])[0]
        if length < 2:
            raise Invalid(f"a JPEG segment at byte {at} states no length")
        block = content[at + 4 : at + 2 + length]
        if marker in JPEG_FRAMES and found is None:
            if len(block) < 5:
                raise Invalid("a JPEG frame ends before it states a size")
            height, width = struct.unpack(">HH", block[1:5])
            found = (width, height)
        elif marker == JPEG_EXIF and orientation == 1:
            orientation = _orientation(block)
        at += 2 + length
    if found is None:
        raise Invalid("a JPEG header ends before a frame states a size")
    return found[0], found[1], orientation


def image_size(content: bytes) -> tuple[int, int]:
    """The width and height an image shows at, read from a PNG's header or a JPEG's frame and
    turned where the JPEG's EXIF orientation turns it."""
    if image_kind(content, "an image") == "png":
        return _png_size(content)
    width, height, orientation = _jpeg_frame(content)
    return (height, width) if orientation in TURNED else (width, height)


def report_image(content: bytes) -> ReportImage:
    """The record of an image a report holds, Invalid past the bytes or the pixels a report image
    holds, naming the number the content states and the limit it stands past."""
    kind = image_kind(content, "a report image")
    if len(content) > REPORT_IMAGE_BYTES:
        raise Invalid(
            f"a report image of {len(content)} bytes is longer than the {REPORT_IMAGE_BYTES} bytes "
            "a report image holds"
        )
    width, height = image_size(content)
    if width * height > REPORT_IMAGE_PIXELS:
        raise Invalid(
            f"a report image of {width} by {height} pixels is {width * height} pixels, past the "
            f"{REPORT_IMAGE_PIXELS} pixels a report image holds"
        )
    return ReportImage(
        kind=kind,
        sha256=hashlib.sha256(content).hexdigest(),
        width=width,
        height=height,
    )
