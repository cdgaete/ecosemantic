"""The brand port's contract. Subclass with a `brand` fixture that yields an empty store."""

from __future__ import annotations

import asyncio
import hashlib

import pytest

from ecosemantic.errors import Invalid, NotFound
from ecosemantic.ports.brand import LOGO_BYTES, Brand, BrandLogo, LogoKind, no_logo
from ecosemantic.ports.images import JPEG_HEAD, PNG_HEAD

PNG = PNG_HEAD + b"\x00" * 64
JPEG = JPEG_HEAD + b"\x00" * 64
TOO_LONG = PNG_HEAD + b"\x00" * (LOGO_BYTES + 1 - len(PNG_HEAD))
NAME = "Kimel Tech SpA"
PRIMARY = "#112233"
ACCENT = "#445566"


def digest(content: bytes) -> str:
    """The SHA-256 a brand names for a logo of these bytes."""
    return hashlib.sha256(content).hexdigest()


def logo_of(kind: LogoKind, content: bytes) -> BrandLogo:
    """The logo a store answers for a file of this kind and these bytes."""
    return BrandLogo(kind=kind, sha256=digest(content))


class BrandConformance:
    async def test_a_store_that_holds_nothing_answers_the_default_brand(self, brand) -> None:
        assert await brand.get() == Brand()

    async def test_an_identity_is_set_and_read_back(self, brand) -> None:
        set_identity = await brand.set_identity(NAME, PRIMARY, ACCENT)
        assert set_identity == Brand(name=NAME, primary=PRIMARY, accent=ACCENT)
        assert await brand.get() == set_identity

    async def test_a_logo_is_read_back_with_the_kind_and_digest_of_its_bytes(self, brand) -> None:
        held = await brand.set_logo(PNG)
        assert held.logo == logo_of("png", PNG)
        assert await brand.logo() == (PNG, "png")

    async def test_a_logo_is_replaced_by_a_jpeg(self, brand) -> None:
        await brand.set_logo(PNG)
        held = await brand.set_logo(JPEG)
        assert held.logo == logo_of("jpeg", JPEG)
        assert await brand.logo() == (JPEG, "jpeg")

    async def test_a_cleared_logo_is_a_miss(self, brand) -> None:
        await brand.set_logo(PNG)
        assert (await brand.clear_logo()).logo is None
        assert (await brand.get()).logo is None
        with pytest.raises(NotFound) as raised:
            await brand.logo()
        assert str(raised.value) == str(no_logo())

    async def test_the_identity_is_kept_across_a_logo_s_change(self, brand) -> None:
        await brand.set_identity(NAME, PRIMARY, ACCENT)
        await brand.set_logo(PNG)
        held = await brand.clear_logo()
        assert (held.name, held.primary, held.accent) == (NAME, PRIMARY, ACCENT)
        assert await brand.get() == held

    async def test_the_logo_is_kept_across_an_identity_s_change(self, brand) -> None:
        await brand.set_logo(PNG)
        held = await brand.set_identity("Adrian Gaete", "#0a0b0c", "#0d0e0f")
        assert held.logo == logo_of("png", PNG)
        assert await brand.logo() == (PNG, "png")

    async def test_a_file_that_is_no_image_is_refused_and_the_held_logo_kept(self, brand) -> None:
        await brand.set_logo(PNG)
        with pytest.raises(Invalid):
            await brand.set_logo(b"not an image at all")
        assert (await brand.get()).logo == logo_of("png", PNG)
        assert await brand.logo() == (PNG, "png")

    async def test_a_png_longer_than_a_logo_holds_is_refused_and_the_held_logo_kept(
        self, brand
    ) -> None:
        await brand.set_logo(JPEG)
        with pytest.raises(Invalid):
            await brand.set_logo(TOO_LONG)
        assert (await brand.get()).logo == logo_of("jpeg", JPEG)
        assert await brand.logo() == (JPEG, "jpeg")

    async def test_an_identity_and_a_logo_set_together_are_both_kept(self, brand) -> None:
        await asyncio.gather(brand.set_identity(NAME, PRIMARY, ACCENT), brand.set_logo(PNG))
        held = await brand.get()
        assert (held.name, held.primary, held.accent) == (NAME, PRIMARY, ACCENT)
        assert held.logo == logo_of("png", PNG)
        assert await brand.logo() == (PNG, "png")
