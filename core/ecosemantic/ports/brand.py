"""The organisation's brand: the name a look prints, the two colours it draws with, and the logo
it sets, told apart by the first bytes of the file a person uploads; and the port a store of it
answers."""

from __future__ import annotations

from typing import Annotated, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, StringConstraints

from ecosemantic.errors import Invalid, NotFound

LogoKind = Literal["png", "jpeg"]
LOGO_BYTES = 2_000_000
LOGO_MEDIA: dict[LogoKind, str] = {"png": "image/png", "jpeg": "image/jpeg"}
LOGO_FILES: dict[LogoKind, str] = {"png": "logo.png", "jpeg": "logo.jpg"}
PNG_HEAD = b"\x89PNG\r\n\x1a\n"
JPEG_HEAD = b"\xff\xd8\xff"
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-f]{6}$")]


class BrandLogo(BaseModel):
    """The logo a brand holds: the kind the file's first bytes name, and its SHA-256."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: LogoKind
    sha256: str


class Brand(BaseModel):
    """What a look prints above the report: the organisation's name, the colour of its headings and
    bars, the colour of its rules, and the logo it draws on the cover."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = ""
    primary: Colour = "#3a5680"
    accent: Colour = "#2d5ca2"
    logo: BrandLogo | None = None


def logo_kind(content: bytes) -> LogoKind:
    """The kind of image the content's first bytes name, which a store reads before it holds one."""
    if len(content) > LOGO_BYTES:
        raise Invalid(
            f"a logo of {len(content)} bytes is longer than the {LOGO_BYTES} bytes a logo holds"
        )
    if content.startswith(PNG_HEAD):
        return "png"
    if content.startswith(JPEG_HEAD):
        return "jpeg"
    raise Invalid(f"a logo of {content[:8]!r} is neither a PNG nor a JPEG")


def no_logo() -> NotFound:
    """The miss every store raises for the logo of a brand that names none."""
    return NotFound("the brand names no logo; set one on the page")


@runtime_checkable
class BrandPort(Protocol):
    """What a store keeps of the brand a report prints under: the organisation's name, its two
    colours and its logo.

    `get` answers `Brand()` where nothing was set. `set_identity` keeps the logo the brand
    holds. `set_logo` reads the kind through `logo_kind`, so a store refuses what that refuses
    and keeps the logo it held, keeps the identity, and names the logo's SHA-256; `clear_logo`
    keeps the identity. `logo` raises `no_logo` where the brand names none."""

    async def get(self) -> Brand: ...

    async def set_identity(self, name: str, primary: str, accent: str) -> Brand: ...

    async def set_logo(self, content: bytes) -> Brand: ...

    async def clear_logo(self) -> Brand: ...

    async def logo(self) -> tuple[bytes, LogoKind]: ...
