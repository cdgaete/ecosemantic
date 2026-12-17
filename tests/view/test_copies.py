"""The page's copy routes: the pending copy a person reads, confirms and cancels on the engine's own
computer, and the reaches that confirm nothing."""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

from ecosemantic.bridge.copies import COPIES_PATH, CloudLink
from ecosemantic.errors import NotFound
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.copies import pending_copy, send_to_cloud
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import ProductSystem
from ecosemantic.view.app import build_view
from tests.bridge.fake_cloud import ACME, ENGINE, FakeCloud
from tests.bridge.fake_logto import ACCOUNT, CLOUD_ORIGIN, HANDLE
from tests.mcp.test_bridge_paths import DOORS, bridged
from tests.mcp.test_copies import HeldSession, unruled

NOWHERE = Path("/nonexistent-static")
PAGE = "http://127.0.0.1:8765?token=the-token"


def admitted(proof: str, path: str) -> bool:
    """The bridge's check, admitting every proof."""
    return True


def a_pending() -> str:
    """An id no pending copy waits under."""
    return uuid.uuid4().hex


@asynccontextmanager
async def a_page(
    context: ServerContext, data: Path, cloud: FakeCloud
) -> AsyncIterator[tuple[TestClient, ServerContext]]:
    """The page over a context whose cloud link answers from a fake cloud, its pending copies under
    a directory of its own."""
    async with httpx2.AsyncClient(transport=cloud.transport) as http:
        link = CloudLink(
            http=http,
            cloud_origin=CLOUD_ORIGIN,
            session=HeldSession(),
            engine=ENGINE,
            account=ACCOUNT,
            handle=HANDLE,
            ruling=unruled(),
        )
        over = dataclasses.replace(context, data_dir=data, view_url=PAGE, copies=link)
        view = build_view(over, build_server(over), static=NOWHERE, bridged=admitted)
        with TestClient(view, client=("127.0.0.1", 50000)) as page:
            yield page, over


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """A data directory of this test's own, holding no copy yet."""
    made = tmp_path / "data"
    made.mkdir()
    return made


@pytest.fixture
def cloud() -> FakeCloud:
    return FakeCloud()


async def test_the_page_answers_the_pending_copy_it_waits_under(
    context: ServerContext,
    data: Path,
    cloud: FakeCloud,
    fixture_system_stored: ProductSystem,
) -> None:
    async with a_page(context, data, cloud) as (page, over):
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        read = page.get(f"/api/pending-copies/{answer.value.id}")
        assert read.status_code == 200, read.text
        assert read.json() == answer.value.model_dump(mode="json")
        assert page.get(f"/api/pending-copies/{a_pending()}").status_code == 404
        stray = page.get("/api/pending-copies/not-a-pending-copy")
        assert stray.status_code == 404
        assert stray.json()["error"] == "not_found"


async def test_a_host_s_copies_api_answers_beside_the_page(context: ServerContext) -> None:
    # A cloud serves the page with its copies API among the host's routes.
    async def hosted(request: Request) -> Response:
        return JSONResponse({"host": request.url.path})

    host = [
        Route(f"{COPIES_PATH}/organisations", hosted),
        Route(f"{COPIES_PATH}/{{organisation}}/systems", hosted),
    ]
    view = build_view(context, build_server(context), static=NOWHERE, routes=host)
    with TestClient(view) as page:
        for path in (f"{COPIES_PATH}/organisations", f"{COPIES_PATH}/{ACME}/systems"):
            answered = page.get(path)
            assert answered.status_code == 200, answered.text
            assert answered.json() == {"host": path}


async def test_a_confirmation_posts_the_package_and_answers_the_cloud_s_word(
    context: ServerContext,
    data: Path,
    cloud: FakeCloud,
    fixture_system_stored: ProductSystem,
) -> None:
    async with a_page(context, data, cloud) as (page, over):
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        confirmed = page.post(f"/api/pending-copies/{answer.value.id}/confirm")
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json() == {
            "id": str(fixture_system_stored.id),
            "hash": answer.value.hash,
        }
        assert len(cloud.accepted) == 1
        assert list((data / "copies").glob("*")) == []
        with pytest.raises(NotFound):
            pending_copy(over, answer.value.id)


async def test_a_cancel_forgets_the_pending_copy_and_posts_nothing(
    context: ServerContext,
    data: Path,
    cloud: FakeCloud,
    fixture_system_stored: ProductSystem,
) -> None:
    async with a_page(context, data, cloud) as (page, over):
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        cancelled = page.post(f"/api/pending-copies/{answer.value.id}/cancel")
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["system_name"] == fixture_system_stored.name
        assert cloud.accepted == []
        assert list((data / "copies").glob("*")) == []


@pytest.mark.parametrize("door", sorted(DOORS))
async def test_a_copy_off_this_computer_confirms_nothing(
    context: ServerContext,
    data: Path,
    cloud: FakeCloud,
    fixture_system_stored: ProductSystem,
    door: str,
) -> None:
    async with a_page(context, data, cloud) as (page, over):
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        view = build_view(over, build_server(over), static=NOWHERE, bridged=admitted)
        with TestClient(DOORS[door][0](view), client=("127.0.0.1", 50000)) as elsewhere:
            refused = elsewhere.post(f"/api/pending-copies/{answer.value.id}/confirm")
            kept = elsewhere.post(f"/api/pending-copies/{answer.value.id}/cancel")
        assert refused.status_code == 501, refused.text
        assert refused.json()["error"] == "not_supported"
        assert DOORS[door][1] in refused.json()["message"]
        assert kept.status_code == 501, kept.text
        assert cloud.accepted == []
        assert len(list((data / "copies").glob("*"))) == 2
        pending_copy(over, answer.value.id)


async def test_the_pending_copy_reads_through_the_bridge(
    context: ServerContext,
    data: Path,
    cloud: FakeCloud,
    fixture_system_stored: ProductSystem,
) -> None:
    async with a_page(context, data, cloud) as (page, over):
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        view = build_view(over, build_server(over), static=NOWHERE, bridged=admitted)
        with TestClient(bridged(view), client=("127.0.0.1", 50000)) as elsewhere:
            read = elsewhere.get(f"/api/pending-copies/{answer.value.id}")
        assert read.status_code == 200, read.text
        assert read.json()["organisation"] == ACME
