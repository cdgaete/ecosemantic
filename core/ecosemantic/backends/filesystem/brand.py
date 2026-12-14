"""The brand port over a directory: one record holding the identity and the logo's name beside
the logo's own file, under a lock every process over it takes."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

from filelock import FileLock

from ecosemantic.errors import Unavailable
from ecosemantic.files import read_bytes, write_whole
from ecosemantic.ports.brand import (
    LOGO_FILES,
    Brand,
    BrandLogo,
    LogoKind,
    logo_kind,
    no_logo,
)

BRAND_DIR = "brand"
BRAND_FILE = "brand.json"
LOCK_FILE = ".lock"


class FilesystemBrand:
    """The brand as one JSON record under the brand directory of a root, with the logo's own file
    beside it, every read-modify-write under a lock both processes take. A logo is written before
    the record that names it, so a record never names a file that is not yet there."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.folder = root / BRAND_DIR

    def lock(self) -> FileLock:
        """The file lock every read-and-write of the brand takes, from either process."""
        self.folder.mkdir(parents=True, exist_ok=True)
        return FileLock(self.folder / LOCK_FILE)

    def _read(self) -> Brand:
        record = self.folder / BRAND_FILE
        return Brand() if not record.is_file() else Brand.model_validate_json(read_bytes(record))

    def _write(self, brand: Brand) -> Brand:
        self.folder.mkdir(parents=True, exist_ok=True)
        write_whole(self.folder / BRAND_FILE, brand.model_dump_json(indent=1).encode("utf-8"))
        return brand

    def _changed(self, **fields: object) -> Brand:
        """The held brand with these fields changed, built through the model so a colour it
        refuses is refused here."""
        return Brand.model_validate({**self._read().model_dump(mode="json"), **fields})

    def _drop_logo(self, *, keep: LogoKind | None) -> None:
        for kind, name in LOGO_FILES.items():
            if kind != keep:
                (self.folder / name).unlink(missing_ok=True)

    def _identity(self, name: str, primary: str, accent: str) -> Brand:
        with self.lock():
            return self._write(self._changed(name=name, primary=primary, accent=accent))

    def _set_logo(self, content: bytes) -> Brand:
        kind = logo_kind(content)
        with self.lock():
            write_whole(self.folder / LOGO_FILES[kind], content)
            written = self._write(
                self._changed(logo=BrandLogo(kind=kind, sha256=hashlib.sha256(content).hexdigest()))
            )
            self._drop_logo(keep=kind)
            return written

    def _clear_logo(self) -> Brand:
        with self.lock():
            written = self._write(self._changed(logo=None))
            self._drop_logo(keep=None)
            return written

    def _logo(self) -> tuple[bytes, LogoKind]:
        held = self._read().logo
        if held is None:
            raise no_logo()
        path = self.folder / LOGO_FILES[held.kind]
        if not path.is_file():
            raise Unavailable(
                f"the logo {path} the brand names is not held",
                hint="set the logo again on the page",
            )
        return read_bytes(path), held.kind

    async def get(self) -> Brand:
        return await asyncio.to_thread(self._read)

    async def set_identity(self, name: str, primary: str, accent: str) -> Brand:
        return await asyncio.to_thread(self._identity, name, primary, accent)

    async def set_logo(self, content: bytes) -> Brand:
        return await asyncio.to_thread(self._set_logo, content)

    async def clear_logo(self) -> Brand:
        return await asyncio.to_thread(self._clear_logo)

    async def logo(self) -> tuple[bytes, LogoKind]:
        return await asyncio.to_thread(self._logo)
