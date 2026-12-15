"""Each door opens its instructions with the place it serves, and ends them with the release a
host names."""

from __future__ import annotations

from importlib.metadata import version

from starlette.types import ASGIApp, Receive, Scope, Send

from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.door import (
    ENGINE_DOOR,
    UPDATE,
    Door,
    engine_opening,
    engine_place,
    no_update,
)
from ecosemantic.mcp.reach import BRIDGE_EXTENSION
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import Person
from tests.callers import BASE, Host, chat, served, store_of

ANA = Person(id="ana", name="Ana")


def one(context: ServerContext) -> Host:
    """Ana alone, on a store of her own."""
    return Host({"ana": (store_of(context, f"{BASE}/ana"), ANA)})


def bridged(app: ASGIApp) -> ASGIApp:
    """The app answering a request the bridge forwarded."""

    async def forwarded(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope["extensions"] = {
                **dict(scope.get("extensions") or {}),
                BRIDGE_EXTENSION: {"proof": "proof"},
            }
        await app(scope, receive, send)

    return forwarded


async def test_a_loopback_handshake_opens_with_this_computer(context: ServerContext) -> None:
    async with served(one(context)) as app:
        async with chat(app, "ana") as mine:
            opened = mine.instructions or ""
    assert opened.startswith(engine_opening("here"))
    assert not opened.startswith(engine_opening("bridge"))


async def test_a_bridged_handshake_opens_with_the_bridge(context: ServerContext) -> None:
    async with served(one(context)) as app:
        async with chat(bridged(app), "ana") as mine:
            opened = mine.instructions or ""
    assert opened.startswith(engine_opening("bridge"))
    assert not opened.startswith(engine_opening("here"))


async def test_a_host_s_door_opens_the_instructions(context: ServerContext) -> None:
    cloud = Door(opening=lambda reached: "Cloud opening.", update=no_update, place=engine_place)
    opened = build_server(context, door=cloud).instructions or ""
    assert opened.startswith("Cloud opening.")
    assert ENGINE_DOOR.opening("here") not in opened


async def test_a_newer_release_ends_the_instructions_with_the_update(
    context: ServerContext,
) -> None:
    newer = Door(opening=engine_opening, update=lambda: "9.9.9", place=engine_place)
    named = build_server(context, door=newer).instructions or ""
    running = version("ecosemantic-mcp")
    assert named.endswith(UPDATE.format(running=running, release="9.9.9"))
    assert "9.9.9" not in (build_server(context).instructions or "")


async def test_each_place_names_where_the_models_are_stored() -> None:
    assert engine_place("here") == "This computer"
    assert engine_place("bridge") == "Your computer, through the bridge"
    assert engine_place("network") == "This engine, on your network"
    assert ENGINE_DOOR.place is engine_place
