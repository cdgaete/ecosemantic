"""The public API of the core, read from the file the `ecosemantic` wheel carries: the dotted names
a program outside the repository may import."""

from __future__ import annotations

import importlib
import inspect
from importlib.resources import files

MANIFEST = "PUBLIC_API.md"
FENCE = "```"


def public_names() -> frozenset[str]:
    """The lines of the file's fenced lists: a dotted name, and a module followed by `.*`."""
    text = files("ecosemantic.conformance").joinpath(MANIFEST).read_text(encoding="utf-8")
    lines = text.splitlines()
    found: set[str] = set()
    in_fence = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(FENCE):
            in_fence = not in_fence
            continue
        if in_fence and stripped:
            found.add(stripped)
    return frozenset(found)


def is_public(dotted: str) -> bool:
    """True for a name the file lists, for a module it lists with `.*`, and for a public name such
    a module defines; a module below one of them is not public."""
    listed = public_names()
    if dotted in listed or f"{dotted}.*" in listed:
        return True
    module, _, name = dotted.rpartition(".")
    if f"{module}.*" not in listed or name.startswith("_"):
        return False
    defined = getattr(importlib.import_module(module), name, None)
    return defined is not None and not inspect.ismodule(defined)
