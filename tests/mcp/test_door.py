"""Each door opens its instructions with the place it serves, and ends them with the release a
host names."""

from __future__ import annotations

import dataclasses
import uuid
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from starlette.types import ASGIApp, Receive, Scope, Send

from ecosemantic import serve
from ecosemantic.bridge.start import BridgeStart
from ecosemantic.conformance.systems import fixture_system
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
from ecosemantic.package.reports import StoredReports
from ecosemantic.ports.reports import ReportSummary
from ecosemantic.settings import ViewSettings
from tests.callers import BASE, PATH, Host, chat, served, signed_in, store_of
from tests.memory_reports import MemoryReportRecords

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


def forwarded(app: ASGIApp) -> ASGIApp:
    """The app as a tunnel on this computer reaches it for someone elsewhere."""

    async def carried(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope["headers"] = [*scope["headers"], (b"x-forwarded-for", b"192.0.2.7")]
        await app(scope, receive, send)

    return carried


class UnlistedReports(StoredReports):
    """A report store that refuses to be listed, proving a door that keeps none reads no port."""

    async def list_reports(self, *, deleted: bool = False) -> list[ReportSummary]:
        raise AssertionError("a door that keeps no reports listed them")


async def stored_system(store: ServerContext) -> str:
    """The fixture product system stored in the store, and its id."""
    system = fixture_system().product_system
    assert system is not None
    await store.storage.put_product_system(system, store.actor, "created")
    return str(system.id)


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
    cloud = Door(
        opening=lambda reached: "Cloud opening.", update=no_update, place=engine_place, reports=True
    )
    opened = build_server(context, door=cloud).instructions or ""
    assert opened.startswith("Cloud opening.")
    assert ENGINE_DOOR.opening("here") not in opened


async def test_a_newer_release_ends_the_instructions_with_the_update(
    context: ServerContext,
) -> None:
    newer = Door(opening=engine_opening, update=lambda: "9.9.9", place=engine_place, reports=True)
    named = build_server(context, door=newer).instructions or ""
    running = version("ecosemantic-mcp")
    assert named.endswith(UPDATE.format(running=running, release="9.9.9"))
    assert "9.9.9" not in (build_server(context).instructions or "")


async def test_each_place_names_where_the_models_are_stored() -> None:
    assert engine_place("here") == "This computer"
    assert engine_place("bridge") == "Your computer, through the bridge"
    assert engine_place("network") == "This engine, on your network"
    assert ENGINE_DOOR.place is engine_place


def test_a_door_must_choose_whether_it_keeps_reports() -> None:
    with pytest.raises(TypeError):
        Door(opening=engine_opening, update=no_update, place=engine_place)


async def test_an_answer_names_the_place_the_request_reached_the_engine_by(
    context: ServerContext,
) -> None:
    host = one(context)
    arguments = {"product_system_id": await stored_system(host.stores["ana"][0])}
    async with served(host) as app:
        async with chat(app, "ana") as mine:
            here = await mine.call_tool("calculate_inventory", arguments)
    async with served(host) as app:
        async with chat(bridged(app), "ana") as mine:
            relayed = await mine.call_tool("calculate_inventory", arguments)
    async with served(host) as app:
        async with chat(forwarded(app), "ana") as mine:
            elsewhere = await mine.call_tool("calculate_inventory", arguments)
    assert (here.meta or {})["ecosemantic/panel"]["place"] == "This computer"
    assert (relayed.meta or {})["ecosemantic/panel"]["place"] == "Your computer, through the bridge"
    assert (elsewhere.meta or {})["ecosemantic/panel"]["place"] == "This engine, on your network"


async def test_a_door_that_keeps_no_reports_says_false_and_reads_no_report_port(
    context: ServerContext,
) -> None:
    host = one(context)
    store = dataclasses.replace(
        host.stores["ana"][0], reports=UnlistedReports(MemoryReportRecords())
    )
    host = Host({"ana": (store, ANA)})
    arguments = {"product_system_id": await stored_system(store)}
    cloud = Door(
        opening=lambda reached: "Cloud opening.",
        update=no_update,
        place=lambda reached: "EcoSemantic Cloud",
        reports=False,
    )
    raw = build_server(host, door=cloud).http_app(path=PATH)
    async with raw.lifespan(raw), host.serving():
        async with chat(signed_in(raw), "ana") as mine:
            result = await mine.call_tool("calculate_inventory", arguments)
    panel = (result.meta or {})["ecosemantic/panel"]
    assert panel["place"] == "EcoSemantic Cloud"
    assert panel["reports"] is False


async def test_the_bridged_serve_door_keeps_reports(
    context: ServerContext, systems_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[Door] = []

    def capture(*args: object, **kwargs: object) -> object:
        door = kwargs["door"]
        assert isinstance(door, Door)
        captured.append(door)
        raise RuntimeError("stop")

    monkeypatch.setattr(serve, "listener_for", capture)
    bridge = cast(
        BridgeStart,
        SimpleNamespace(
            bridge_url="https://bridge.test/",
            config=SimpleNamespace(connector_url="https://bridge.test/connector"),
            session=object(),
            engine=uuid.uuid4(),
            account="account",
            handle="handle",
            page_url="https://handle.bridge.test",
            check=object(),
        ),
    )
    with pytest.raises(RuntimeError, match="stop"):
        await serve.run(context, ViewSettings(transport="http"), systems_dir, bridge=bridge)
    assert [door.reports for door in captured] == [True]
