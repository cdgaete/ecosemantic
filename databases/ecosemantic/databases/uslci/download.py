"""Fetch a USLCI release's pinned files from the single address each pin names."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import lca_data_interface
from lca_data_interface import Downloaded
from lca_data_interface.errors import LcaDataInterfaceError

from ecosemantic.databases import downloads
from ecosemantic.databases.uslci.profile import Pin, Profile


class Fetch(Protocol):
    """The one call a download makes for a file; `lca_data_interface.download_file` satisfies it
    and a test doubles it."""

    def __call__(self, address: str, name: str, *, sha256: str) -> Downloaded: ...


@dataclass(frozen=True)
class Downloads:
    """The files a download fetched: the inventory, the file of every method a profile pins, and the
    file of every repository its bridges link to."""

    inventory: Path
    methods: tuple[Path, ...]
    bridged: tuple[Path, ...] = ()


def published() -> Fetch:
    """The client that downloads a pinned file from its address."""
    return lca_data_interface.download_file


def download(profile: Profile, fetch: Fetch) -> Downloads:
    """Fetch each pinned file once from the address its pin names, under the pin's file name and
    held to its SHA-256, translating a client refusal into the core's error."""
    inventory = _fetched(profile.inventory, fetch=fetch)
    bridged = tuple(_fetched(pin, fetch=fetch) for pin in profile.bridged)
    methods = tuple(_fetched(pin, fetch=fetch) for pin in profile.methods)
    return Downloads(inventory=inventory, methods=methods, bridged=bridged)


def _fetched(pin: Pin, *, fetch: Fetch) -> Path:
    """One pinned file fetched from its address, under its name, at its hash."""
    try:
        downloaded = fetch(pin.address, pin.name, sha256=pin.sha256)
    except LcaDataInterfaceError as error:
        raise downloads.translated(error) from error
    return downloaded.path
