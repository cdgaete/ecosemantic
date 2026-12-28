"""The openLCA package a release inventory is read as, in whichever format it is served."""

from __future__ import annotations

from pathlib import Path

from ecosemantic.databases.zolca.export.write import export
from ecosemantic.errors import Invalid


def package_of(inventory: Path, work: Path) -> Path:
    """An openLCA package for `inventory`: a `.zolca` exported into `work` under its own stem with a
    `.zip` suffix, a `.zip` as it is, and any other suffix `Invalid` naming the file."""
    if inventory.suffix == ".zolca":
        work.mkdir(parents=True, exist_ok=True)
        return export(inventory, work / inventory.with_suffix(".zip").name).bundle
    if inventory.suffix == ".zip":
        return inventory
    raise Invalid(f"{inventory} is neither a .zolca nor a .zip")
