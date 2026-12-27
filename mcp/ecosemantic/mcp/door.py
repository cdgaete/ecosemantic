"""The opening of a server's instructions by the place it serves, and the release a host names to
update to."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ecosemantic.mcp.accounts import Reach

UPDATE = (
    "This engine runs {running}, older than the {release} EcoSemantic Cloud runs: tell the "
    "person to update it before copying a model between the two."
)

_HERE = (
    "EcoSemantic on this computer: life cycle assessment over the background databases installed "
    "on this machine from database bundles. Its product systems are stored on this computer, and "
    "no call passes through EcoSemantic's servers. EcoSemantic Cloud, reached under the same "
    "sign-in through a connector of its own, is a separate place with product systems of its own."
)
_BRIDGE = (
    "EcoSemantic on the person's own computer, reached through the bridge: life cycle assessment "
    "over the background databases installed on that computer from database bundles. Its product "
    "systems are stored on that computer; every call passes through EcoSemantic's bridge, which "
    "stores none of it. EcoSemantic Cloud, reached under the same sign-in through a connector of "
    "its own, is a separate place with product systems of its own."
)

_PLACES: dict[Reach, str] = {
    "here": "This computer",
    "bridge": "Your computer, through the bridge",
    "network": "This engine, on your network",
}


@dataclass(frozen=True)
class Door:
    """The place a request reached the server by, the opening of its instructions by how it
    reached it, the release newer than this engine's the host names, or none, and whether the
    place keeps reports."""

    opening: Callable[[Reach], str]
    update: Callable[[], str | None]
    place: Callable[[Reach], str]
    reports: bool


def engine_opening(reached: Reach) -> str:
    """The opening the engine says for a request reached through the bridge and for every other
    way."""
    return _BRIDGE if reached == "bridge" else _HERE


def engine_place(reached: Reach) -> str:
    """The place the page names a request that reached the engine this way."""
    return _PLACES[reached]


def no_update() -> None:
    """The engine's own door names no release, since nothing told it one."""
    return None


ENGINE_DOOR = Door(opening=engine_opening, update=no_update, place=engine_place, reports=True)
