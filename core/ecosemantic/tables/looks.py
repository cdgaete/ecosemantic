"""The looks the core ships: each a folder holding its Typst template, its fonts with their
licences and the images it draws, which a report is typeset in."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from ecosemantic.errors import NotFound

LOOKS = resources.files("ecosemantic.tables") / "typesetting" / "looks"
TEMPLATE = "look.typ"


def held_looks() -> list[str]:
    """The name of every look this server holds, sorted."""
    return sorted(child.name for child in LOOKS.iterdir() if (child / TEMPLATE).is_file())


def look_folder(name: str) -> Path:
    """The folder of the look of this name, or the miss no_look answers where none of that name
    is held."""
    if name not in held_looks():
        raise no_look(name)
    return Path(str(LOOKS / name))


def no_look(name: str) -> NotFound:
    """The miss a look this server does not hold answers, naming the looks it does hold."""
    return NotFound(f"no look {name}; this server holds {', '.join(held_looks())}")
