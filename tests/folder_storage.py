"""A folder store as the storage port: package directories under one root, through the records
port."""

from __future__ import annotations

from pathlib import Path

from ecosemantic.backends.filesystem.systems import FilesystemSystemRecords
from ecosemantic.package.systems import StoredSystems
from ecosemantic.ports.resolver import Resolver


def folder_storage(root: Path, resolver: Resolver) -> StoredSystems:
    """Product systems kept as package directories under root, served by the storage service."""
    return StoredSystems(FilesystemSystemRecords(root), resolver)
