"""The bytes of a product image: the kind its first bytes name, the size its header states, and
the limits a report holds one within."""

from __future__ import annotations

import hashlib
import struct
import zlib

import pytest

from ecosemantic.errors import Invalid
from ecosemantic.ports.images import (
    IMAGE_MEDIA,
    IMAGE_SUFFIXES,
    REPORT_IMAGE_BYTES,
    REPORT_IMAGE_PIXELS,
    ReportImage,
    image_file,
    image_kind,
    image_size,
    report_image,
)

PNG_HEAD = bytes([137, 80, 78, 71, 13, 10, 26, 10])
JPEG_HEAD = bytes([255, 216, 255])
GIF = b"GIF89a" + bytes(16)
SHOT = "a" * 64
JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb0043000302020302020303030304030304050805050404050a070706080c0a0c0c0b0a0b0b0d0e12100d0e110e0b0b10161011131415"
    "15150c0f171816141812141514ffdb00430103040405040509050509140d0b0d1414141414141414141414141414141414141414141414141414141414141414141414141414141414141414"
    "141414141414ffc00011080008001003012200021101031101ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b51000020103030204030505040400"
    "00017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a"
    "636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7"
    "e8e9eaf1f2f3f4f5f6f7f8f9faffc4001f0100030101010101010101010000000000000102030405060708090a0bffc400b51100020102040403040705040400010277000102031104052131"
    "061241510761711322328108144291a1b1c109233352f0156272d10a162434e125f11718191a262728292a35363738393a434445464748494a535455565758595a636465666768696a737475"
    "767778797a82838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3f4f5f6f7f8f9"
    "faffda000c03010002110311003f00f02a28a2bf323fb8cfffd9"
)


def chunk(kind: bytes, body: bytes) -> bytes:
    """One PNG chunk with its length and its cyclic redundancy check."""
    check = zlib.crc32(kind + body) & 0xFFFFFFFF
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", check)


def png(width: int = 4, height: int | None = None) -> bytes:
    """A PNG of one red square, built so no binary fixture is carried."""
    height = width if height is None else height
    rows = b"".join(bytes([0]) + bytes([255, 0, 0]) * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        PNG_HEAD
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def png_head(width: int, height: int) -> bytes:
    """A PNG whose header states this size and which holds no picture."""
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return PNG_HEAD + chunk(b"IHDR", header) + chunk(b"IEND", b"")


def turned(content: bytes, orientation: int) -> bytes:
    """A JPEG carrying an EXIF block that states this orientation, where its own begins."""
    tiff = b"II" + struct.pack("<HI", 42, 8)
    entry = struct.pack("<H", 1) + struct.pack("<HHII", 0x0112, 3, 1, orientation) + bytes(6)
    body = b"Exif" + bytes(2) + tiff + entry
    return content[:2] + bytes([255, 225]) + struct.pack(">H", len(body) + 2) + body + content[2:]


def test_a_png_is_told_by_its_first_bytes() -> None:
    assert image_kind(png(), "an image") == "png"


def test_a_jpeg_is_told_by_its_first_bytes() -> None:
    assert image_kind(JPEG, "an image") == "jpeg"


def test_bytes_that_are_neither_are_refused_naming_what_was_read() -> None:
    with pytest.raises(Invalid) as raised:
        image_kind(GIF, "an image")
    assert str(raised.value) == f"an image of {GIF[:8]!r} is neither a PNG nor a JPEG"


def test_every_kind_has_a_media_type_and_a_suffix() -> None:
    assert IMAGE_MEDIA == {"png": "image/png", "jpeg": "image/jpeg"}
    assert IMAGE_SUFFIXES == {"png": "png", "jpeg": "jpg"}
    assert image_file("png", SHOT) == f"{SHOT}.png"
    assert image_file("jpeg", SHOT) == f"{SHOT}.jpg"


def test_a_png_states_its_size_in_its_header() -> None:
    assert image_size(png(7, 3)) == (7, 3)
    assert image_size(png_head(4000, 3000)) == (4000, 3000)


def test_a_jpeg_states_its_size_in_its_frame() -> None:
    assert image_size(JPEG) == (16, 8)


@pytest.mark.parametrize("orientation", [5, 6, 7, 8])
def test_a_jpeg_turned_by_its_exif_answers_its_turned_size(orientation: int) -> None:
    assert image_size(turned(JPEG, orientation)) == (8, 16)


@pytest.mark.parametrize("orientation", [1, 2, 3, 4])
def test_a_jpeg_its_exif_does_not_turn_answers_the_size_its_frame_states(
    orientation: int,
) -> None:
    assert image_size(turned(JPEG, orientation)) == (16, 8)


def test_a_header_that_ends_early_is_refused() -> None:
    for content in (PNG_HEAD, PNG_HEAD + bytes(8), JPEG_HEAD + bytes(2), bytes([255, 216])):
        with pytest.raises(Invalid):
            image_size(content)


def test_an_image_is_recorded_with_its_kind_hash_and_size() -> None:
    content = png(7, 3)
    assert report_image(content) == ReportImage(
        kind="png",
        sha256=hashlib.sha256(content).hexdigest(),
        width=7,
        height=3,
    )
    assert report_image(turned(JPEG, 6)).height == 16


def test_an_image_past_the_bytes_a_report_holds_is_refused() -> None:
    head = png_head(4, 4)
    content = head + bytes(REPORT_IMAGE_BYTES + 1 - len(head))
    with pytest.raises(Invalid) as raised:
        report_image(content)
    message = str(raised.value)
    assert str(REPORT_IMAGE_BYTES + 1) in message
    assert str(REPORT_IMAGE_BYTES) in message


def test_an_image_past_the_pixels_a_report_holds_is_refused() -> None:
    with pytest.raises(Invalid) as raised:
        report_image(png_head(7072, 7071))
    message = str(raised.value)
    assert str(7072 * 7071) in message
    assert str(REPORT_IMAGE_PIXELS) in message


def test_an_image_of_the_limits_themselves_is_held() -> None:
    held = png_head(10000, 5000)
    padded = held + bytes(REPORT_IMAGE_BYTES - len(held))
    assert len(padded) == REPORT_IMAGE_BYTES
    assert report_image(padded).width == 10000
