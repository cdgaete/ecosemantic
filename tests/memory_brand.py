"""The brand port over this process's memory: a second implementation that proves the port's
consumers."""

from __future__ import annotations

import asyncio
import hashlib

from ecosemantic.ports.brand import Brand, BrandLogo, LogoKind, logo_kind, no_logo


class MemoryBrand:
    """The brand held in this process, every read and write of it under one lock."""

    def __init__(self) -> None:
        self._held = Brand()
        self._logo: bytes | None = None
        self._lock = asyncio.Lock()

    def _changed(self, **fields: object) -> Brand:
        return Brand.model_validate({**self._held.model_dump(mode="json"), **fields})

    async def get(self) -> Brand:
        async with self._lock:
            return self._held

    async def set_identity(self, name: str, primary: str, accent: str) -> Brand:
        async with self._lock:
            self._held = self._changed(name=name, primary=primary, accent=accent)
            return self._held

    async def set_logo(self, content: bytes) -> Brand:
        kind = logo_kind(content)
        async with self._lock:
            self._held = self._changed(
                logo=BrandLogo(kind=kind, sha256=hashlib.sha256(content).hexdigest())
            )
            self._logo = content
            return self._held

    async def clear_logo(self) -> Brand:
        async with self._lock:
            self._held = self._changed(logo=None)
            self._logo = None
            return self._held

    async def logo(self) -> tuple[bytes, LogoKind]:
        async with self._lock:
            named = self._held.logo
            content = self._logo
            if named is None or content is None:
                raise no_logo()
            return content, named.kind
