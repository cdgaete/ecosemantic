"""The page's copy routes: the pending copy a person reads, confirms and cancels on the engine's own
computer and on their page through the bridge, and the reaches and proofs that confirm nothing."""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient
from starlette.types import ASGIApp, Receive, Scope, Send

from ecosemantic.bridge.copies import COPIES_PATH, CloudLink
from ecosemantic.bridge.proofs import ProofCheck
from ecosemantic.errors import NotFound
from ecosemantic.mcp.context import AccountStart, ServerContext
from ecosemantic.mcp.copies import confirmation_advice, pending_copy, send_to_cloud
from ecosemantic.mcp.reach import BRIDGE_EXTENSION
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import ProductSystem
from ecosemantic.relay.messages import Door, Welcome
from ecosemantic.relay.proof import mint_proof, public_jwk
from ecosemantic.view.app import build_view
from tests.bridge.fake_cloud import ACME, ENGINE, FakeCloud
from tests.bridge.fake_logto import ACCOUNT, CLOUD_ORIGIN, HANDLE
from tests.mcp.test_bridge_paths import DOORS, bridged
from tests.mcp.test_copies import HeldSession, unruled

NOWHERE = Path("/nonexistent-static")
PAGE = "http://127.0.0.1:8765?token=the-token"
STARTED = AccountStart(start="tray", local="http://127.0.0.1:8765")
ELSEWHERE = ("network", "tunnel")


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
        over = dataclasses.replace(
            context, data_dir=data, view_url=PAGE, copies=link, accounts=STARTED
        )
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
        assert read.json() == {
            **answer.value.model_dump(mode="json"),
            "reach": "here",
            "confirms": True,
            "why": None,
            "steps": None,
        }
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


@pytest.mark.parametrize("door", ELSEWHERE)
async def test_a_copy_across_the_network_confirms_nothing(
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
        assert f"http://127.0.0.1:8765/copies/{answer.value.id}" in refused.json()["message"]
        assert kept.status_code == 501, kept.text
        assert cloud.accepted == []
        assert len(list((data / "copies").glob("*"))) == 2
        pending_copy(over, answer.value.id)


@pytest.mark.parametrize("door", ELSEWHERE)
async def test_the_pending_copy_read_across_the_network_says_where_it_is_confirmed(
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
            read = elsewhere.get(f"/api/pending-copies/{answer.value.id}")
        advice = confirmation_advice(STARTED, answer.value.id)
        assert read.status_code == 200, read.text
        assert read.json() == {
            **answer.value.model_dump(mode="json"),
            "reach": "network",
            "confirms": False,
            "why": advice.why,
            "steps": advice.steps,
        }


async def test_the_person_s_page_through_the_bridge_confirms_a_copy(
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
            confirmed = elsewhere.post(f"/api/pending-copies/{answer.value.id}/confirm")
        assert read.json() == {
            **answer.value.model_dump(mode="json"),
            "reach": "bridge",
            "confirms": True,
            "why": None,
            "steps": None,
        }
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["hash"] == answer.value.hash
        assert len(cloud.accepted) == 1
        entry = (await over.storage.log(fixture_system_stored.id))[-1]
        assert (entry.source, entry.actor.kind, entry.actor.id) == ("copy", "person", ACCOUNT)


async def test_the_person_s_page_through_the_bridge_cancels_a_copy(
    context: ServerContext,
    data: Path,
    cloud: FakeCloud,
    fixture_system_stored: ProductSystem,
) -> None:
    async with a_page(context, data, cloud) as (page, over):
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        view = build_view(over, build_server(over), static=NOWHERE, bridged=admitted)
        with TestClient(bridged(view), client=("127.0.0.1", 50000)) as elsewhere:
            cancelled = elsewhere.post(f"/api/pending-copies/{answer.value.id}/cancel")
        assert cancelled.status_code == 200, cancelled.text
        assert cloud.accepted == []
        assert list((data / "copies").glob("*")) == []


def proven(app: ASGIApp, proof: str) -> ASGIApp:
    """The app as the relay reaches it, each request carrying the proof given."""

    async def relayed(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope["extensions"] = {BRIDGE_EXTENSION: {"proof": proof}}
        await app(scope, receive, send)

    return relayed


@pytest.mark.parametrize(("door", "status", "sent"), [("page", 200, 1), ("mcp", 401, 0)])
async def test_a_proof_of_the_chats_door_confirms_no_copy(
    context: ServerContext,
    data: Path,
    cloud: FakeCloud,
    fixture_system_stored: ProductSystem,
    door: Door,
    status: int,
    sent: int,
) -> None:
    # The bridge signs a chat's request for the mcp door, and a browser's session for the page's.
    key, issuer, now = Ed25519PrivateKey.generate(), "https://bridge.test", datetime.now(UTC)
    check = ProofCheck(issuer, ACCOUNT, ENGINE, lambda: now)
    check.welcome(
        Welcome(
            protocol=1,
            engine=ENGINE,
            account=ACCOUNT,
            handle=HANDLE,
            now=now,
            keys=[public_jwk(key.public_key(), "kid")],
        )
    )
    proof = mint_proof(key, "kid", issuer, ACCOUNT, ENGINE, door, now)
    async with a_page(context, data, cloud) as (page, over):
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        view = build_view(over, build_server(over), static=NOWHERE, bridged=check)
        with TestClient(proven(view, proof), client=("127.0.0.1", 50000)) as elsewhere:
            answered = elsewhere.post(f"/api/pending-copies/{answer.value.id}/confirm")
        assert answered.status_code == status, answered.text
        assert len(cloud.accepted) == sent
