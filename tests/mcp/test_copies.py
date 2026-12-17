"""The copy tools: what one of the person's cloud organisations holds, a product system sent to one
with the person's confirmation on the engine's own page, and one brought down from it."""

from __future__ import annotations

import dataclasses
import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from ecosemantic.bridge.copies import (
    ENGINE_HEADER,
    VERSION_HEADER,
    CloudLink,
    StoredLink,
    cloud_link,
    stored_link,
)
from ecosemantic.bridge.credentials import Credential, FileStore
from ecosemantic.bridge.signin import discover
from ecosemantic.bridge.start import BridgeStart, engine_version
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.conformance.systems import fixture_system
from ecosemantic.errors import Conflict, Invalid, NotFound, NotSupported, Unavailable
from ecosemantic.mcp.context import AGENT, AccountStart, ServerContext
from ecosemantic.mcp.copies import (
    bring_from_cloud,
    cancelled,
    confirmation_advice,
    confirmed,
    list_cloud_product_systems,
    pending_copy,
    send_to_cloud,
)
from ecosemantic.model.entities import CopiedFrom, ProductSystem, state_of
from ecosemantic.package.model_package import export_stored_model
from ecosemantic.policy import Ruling, ruling
from tests.bridge.fake_cloud import ACME, BEARER, ENGINE, PERSONAL, FakeCloud, organisation
from tests.bridge.fake_logto import (
    ACCOUNT,
    BRIDGE,
    BROWSER_CLIENT_ID,
    CLOUD_ORIGIN,
    HANDLE,
    OPENID_PATH,
    PAGE_URL,
    TOKEN_PATH,
    FakeLogto,
)
from tests.memory_background import MemoryInventory
from tests.memory_storage import MemoryStorage

NOWHERE = Path("/nonexistent-policy.json")


class HeldSession:
    """A session whose cloud access token the copies API reads, renewing nothing."""

    def __init__(self, token: str = BEARER) -> None:
        self.token = token
        self.asked = 0

    async def access_token(self, force: bool = False) -> str:
        return "the-tunnel-token"

    async def cloud_access_token(self, force: bool = False) -> str:
        self.asked += 1
        return self.token


class ElsewhereInventory(MemoryInventory):
    """The fixture background served at another build, which an engine holding this build does
    not serve."""

    async def list_databases(self) -> list[object]:
        return [FIXTURE_DATABASE.model_copy(update={"version": "2"})]


class Both:
    """The bridge's fakes beside the cloud's, behind one transport."""

    def __init__(self, logto: FakeLogto, cloud: FakeCloud) -> None:
        self.logto = logto
        self.cloud = cloud

    async def answer(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.startswith("/api/copies"):
            return await self.cloud.answer(request)
        return await self.logto.answer(request)


def unruled() -> Ruling:
    """A ruling over no policy file at all, which closes nothing."""
    return ruling(NOWHERE, NOWHERE)


def ruled_by(tmp_path: Path, fields: dict[str, object]) -> Ruling:
    """A ruling over a person's policy file holding these fields, under this directory."""
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps(fields), encoding="utf-8")
    return ruling(NOWHERE, policy)


def relink(context: ServerContext, held: Ruling) -> ServerContext:
    """The same engine under the ruling given."""
    link = context.copies
    assert isinstance(link, CloudLink)
    return dataclasses.replace(context, copies=dataclasses.replace(link, ruling=held))


def waiting(answer) -> str:
    """The id of the pending copy an answer links to."""
    assert answer.view_url is not None
    assert f"/copies/{answer.value.id}" in str(answer.view_url)
    return answer.value.id


@pytest.fixture
def cloud() -> FakeCloud:
    return FakeCloud()


@pytest.fixture
def http(cloud: FakeCloud) -> Iterator[httpx2.AsyncClient]:
    client = httpx2.AsyncClient(transport=cloud.transport)
    yield client


@pytest.fixture
def session() -> HeldSession:
    return HeldSession()


@pytest.fixture
def linked(
    context: ServerContext, tmp_path: Path, http: httpx2.AsyncClient, session: HeldSession
) -> ServerContext:
    """This engine's context with a cloud link, its pending copies under a directory of its own."""
    data = tmp_path / "data"
    data.mkdir()
    return dataclasses.replace(
        context,
        data_dir=data,
        view_url="http://127.0.0.1:8765?token=the-token",
        copies=CloudLink(
            http=http,
            cloud_origin=CLOUD_ORIGIN,
            session=session,
            engine=ENGINE,
            account=ACCOUNT,
            handle=HANDLE,
            ruling=unruled(),
        ),
    )


async def a_package(
    context: ServerContext, tmp_path: Path, name: str = "copied"
) -> tuple[Path, ProductSystem]:
    """A model package of a system this engine does not hold, written from a store of its own."""
    source = MemoryStorage(context.resolver)
    held = fixture_system().product_system
    assert held is not None
    system = held.model_copy(deep=True, update={"id": uuid.uuid5(held.id, name), "name": name})
    await source.put_product_system(system, AGENT, "created")
    package = tmp_path / "copy.zip"
    await export_stored_model(source, system.id, package, AGENT, context.resolver)
    return package, system


async def test_the_cloud_s_own_server_holds_no_link(context: ServerContext) -> None:
    assert context.copies is None
    for call in (
        lambda: send_to_cloud(context, str(uuid.uuid4()), ACME),
        lambda: bring_from_cloud(context, ACME, str(uuid.uuid4())),
        lambda: list_cloud_product_systems(context, ACME),
    ):
        with pytest.raises(NotSupported) as refused:
            await call()
        assert "no cloud link" in str(refused.value)


async def test_a_ruling_that_keeps_the_cloud_out_refuses_every_copy(
    linked: ServerContext, tmp_path: Path
) -> None:
    held = relink(linked, ruled_by(tmp_path, {"cloud": "none"}))
    for call in (
        lambda: send_to_cloud(held, str(uuid.uuid4()), ACME),
        lambda: bring_from_cloud(held, ACME, str(uuid.uuid4())),
        lambda: list_cloud_product_systems(held, ACME),
    ):
        with pytest.raises(NotSupported) as refused:
            await call()
        assert "sets cloud" in str(refused.value)


async def test_a_ruling_that_allows_bringing_refuses_a_send(
    linked: ServerContext, tmp_path: Path, fixture_system_stored: ProductSystem
) -> None:
    held = relink(linked, ruled_by(tmp_path, {"cloud": "bring"}))
    with pytest.raises(NotSupported):
        await send_to_cloud(held, str(fixture_system_stored.id), ACME)


async def test_a_ruling_naming_other_organisations_refuses_a_send(
    linked: ServerContext, tmp_path: Path, fixture_system_stored: ProductSystem
) -> None:
    held = relink(
        linked, ruled_by(tmp_path, {"cloud": "send-and-bring", "organisations": [PERSONAL]})
    )
    with pytest.raises(NotSupported) as refused:
        await send_to_cloud(held, str(fixture_system_stored.id), ACME)
    assert "organisations" in str(refused.value)


async def test_a_send_naming_a_database_the_cloud_does_not_serve_writes_nothing(
    linked: ServerContext, cloud: FakeCloud, fixture_system_stored: ProductSystem
) -> None:
    elsewhere = FIXTURE_DATABASE.model_copy(update={"version": "2"})
    cloud.organisations = [organisation(databases=[elsewhere.model_dump(mode="json")])]
    with pytest.raises(Invalid) as refused:
        await send_to_cloud(linked, str(fixture_system_stored.id), ACME)
    assert "fixture 1 unit process" in str(refused.value)
    assert "does not serve" in str(refused.value)
    assert [request.method for request in cloud.requests] == ["GET"]
    assert cloud.accepted == []
    assert list((linked.data_dir / "copies").glob("*")) == []


async def test_a_send_naming_an_organisation_the_cloud_does_not_hold_is_refused(
    linked: ServerContext, cloud: FakeCloud, fixture_system_stored: ProductSystem
) -> None:
    cloud.organisations = [organisation(PERSONAL, personal=True)]
    with pytest.raises(NotFound) as refused:
        await send_to_cloud(linked, str(fixture_system_stored.id), ACME)
    assert PERSONAL in str(refused.value) and ACME in str(refused.value)


async def test_an_organisation_that_takes_no_copies_refuses_the_send(
    linked: ServerContext, cloud: FakeCloud, fixture_system_stored: ProductSystem
) -> None:
    cloud.organisations = [organisation(accepts=False)]
    with pytest.raises(Invalid) as refused:
        await send_to_cloud(linked, str(fixture_system_stored.id), ACME)
    assert "does not accept copies" in str(refused.value)
    assert list((linked.data_dir / "copies").glob("*")) == []


async def test_a_send_writes_a_pending_copy_and_posts_nothing(
    linked: ServerContext, cloud: FakeCloud, fixture_system_stored: ProductSystem
) -> None:
    answer = await send_to_cloud(linked, str(fixture_system_stored.id), ACME)
    assert cloud.accepted == []
    assert [request.method for request in cloud.requests] == ["GET"]
    [requested] = cloud.requests
    assert requested.url.path == "/api/copies/organisations"
    assert requested.headers["authorization"] == f"Bearer {BEARER}"
    pending = waiting(answer)
    assert answer.value.system_name == fixture_system_stored.name
    assert answer.value.organisation == ACME
    assert answer.value.organisation_name == ACME.title()
    assert answer.value.product_system_id == fixture_system_stored.id
    assert sorted(path.suffix for path in (linked.data_dir / "copies").iterdir()) == [
        ".json",
        ".zip",
    ]
    held = pending_copy(linked, pending)
    assert held == answer.value


LOCAL = "http://127.0.0.1:12266"
GATED = f"{LOCAL}?token=<token>"
PENDING_ID = "e0dc1af7e8c844809513a129471f3eef"


BRIDGED = AccountStart(start="headless", local=GATED, page=PAGE_URL)


async def test_a_send_confirms_at_the_bridge_s_page_and_at_this_computer_s(
    linked: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    for view_url, started in (
        (PAGE_URL, BRIDGED),
        (f"{LOCAL}?token=the-token", AccountStart(local=GATED)),
    ):
        over = dataclasses.replace(linked, view_url=view_url, accounts=started)
        answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
        assert f"/copies/{answer.value.id}" in (answer.view_url or "")
        assert answer.hint is not None
        assert "until the person confirms the copy at the link" in answer.hint
        assert "an agent does not confirm it" in answer.hint
        assert "<token>" not in answer.hint and "ssh" not in answer.hint


async def test_a_send_answered_with_a_network_link_says_where_the_copy_is_confirmed(
    linked: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    over = dataclasses.replace(
        linked,
        view_url="http://192.0.2.10:12266?token=the-token",
        accounts=AccountStart(start="tray", local=GATED),
    )
    answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
    assert answer.hint is not None
    assert "at the link" not in answer.hint
    assert "The link shows the copy and sends nothing" in answer.hint
    assert f"{LOCAL}/copies/{answer.value.id}" in answer.hint
    assert "the-token" not in answer.hint


async def test_a_send_from_an_engine_that_serves_no_page_names_no_link(
    linked: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    over = dataclasses.replace(linked, view_url=None, accounts=AccountStart())
    answer = await send_to_cloud(over, str(fixture_system_stored.id), ACME)
    assert answer.view_url is None
    assert answer.hint is not None
    assert "The link" not in answer.hint
    assert "start `ecosemantic serve` on 127.0.0.1" in answer.hint


def test_the_steps_open_the_copy_at_the_engine_s_own_address() -> None:
    for start in ("tray", "terminal"):
        steps = confirmation_advice(AccountStart(start=start, local=LOCAL), PENDING_ID).steps
        assert f"open {LOCAL}/copies/{PENDING_ID} in a browser" in steps
        assert "token" not in steps and "ssh" not in steps


def test_the_steps_of_an_engine_with_a_token_say_where_the_token_is() -> None:
    steps = confirmation_advice(AccountStart(start="terminal", local=GATED), PENDING_ID).steps
    assert f"{LOCAL}/copies/{PENDING_ID}?token=<token>" in steps
    assert "the file `token` in its systems directory" in steps


def test_the_steps_of_an_engine_with_no_screen_bring_its_address_to_another_computer() -> None:
    steps = confirmation_advice(AccountStart(start="headless", local=GATED), PENDING_ID).steps
    assert "`ssh -L 12266:127.0.0.1:12266 <that computer>`" in steps
    looped = AccountStart(start="headless", local="http://[::1]:12266")
    assert "`ssh -L 12266:[::1]:12266 <that computer>`" in (
        confirmation_advice(looped, PENDING_ID).steps
    )


def test_an_engine_with_no_address_on_its_own_computer_names_the_start_that_gives_one() -> None:
    steps = confirmation_advice(AccountStart(), PENDING_ID).steps
    assert "127.0.0.1" in steps and PENDING_ID not in steps


def test_the_steps_of_a_bridged_engine_open_its_page_through_the_bridge() -> None:
    advice = confirmation_advice(BRIDGED, PENDING_ID)
    assert advice.steps == f"Open {PAGE_URL}/copies/{PENDING_ID} in a browser and sign in."
    assert "across the network" in advice.why


async def test_a_ruling_tightened_while_a_copy_waits_refuses_its_confirmation(
    linked: ServerContext, tmp_path: Path, cloud: FakeCloud, fixture_system_stored: ProductSystem
) -> None:
    pending = waiting(await send_to_cloud(linked, str(fixture_system_stored.id), ACME))
    for fields, named in (
        ({"cloud": "bring"}, "sets cloud"),
        ({"cloud": "send-and-bring", "organisations": [PERSONAL]}, "sets organisations"),
    ):
        held = relink(linked, ruled_by(tmp_path, fields))
        with pytest.raises(NotSupported, match=named):
            await confirmed(held, pending)
    assert cloud.accepted == []
    assert pending_copy(linked, pending).organisation == ACME
    await cancelled(held, pending)
    assert list((linked.data_dir / "copies").glob("*")) == []


async def test_a_confirmation_posts_the_package_and_logs_the_copy(
    linked: ServerContext,
    cloud: FakeCloud,
    session: HeldSession,
    fixture_system_stored: ProductSystem,
) -> None:
    answer = await send_to_cloud(linked, str(fixture_system_stored.id), ACME)
    sent = await confirmed(linked, waiting(answer))
    [request] = cloud.accepted
    assert request.method == "POST"
    assert request.url.path == f"/api/copies/{ACME}/systems"
    assert request.headers["authorization"] == f"Bearer {BEARER}"
    assert request.headers[ENGINE_HEADER] == str(ENGINE)
    assert request.headers[VERSION_HEADER] == engine_version()
    entry = (await linked.storage.log(fixture_system_stored.id))[-1]
    assert entry.source == "copy"
    assert (entry.actor.kind, entry.actor.id, entry.actor.name) == ("person", ACCOUNT, HANDLE)
    assert ACME in entry.message and sent.hash in entry.message
    assert entry.result_hash == sent.hash
    held = await linked.storage.get_product_system(fixture_system_stored.id)
    assert entry.result_hash == state_of(held)
    assert list((linked.data_dir / "copies").glob("*")) == []


async def test_a_cancel_forgets_the_pending_copy_and_posts_nothing(
    linked: ServerContext, cloud: FakeCloud, fixture_system_stored: ProductSystem
) -> None:
    answer = await send_to_cloud(linked, str(fixture_system_stored.id), ACME)
    pending = waiting(answer)
    forgotten = await cancelled(linked, pending)
    assert forgotten.system_name == fixture_system_stored.name
    assert cloud.accepted == []
    assert list((linked.data_dir / "copies").glob("*")) == []
    with pytest.raises(NotFound):
        pending_copy(linked, pending)


async def test_a_cloud_that_refuses_a_confirmation_leaves_the_pending_copy(
    linked: ServerContext, cloud: FakeCloud, fixture_system_stored: ProductSystem
) -> None:
    answer = await send_to_cloud(linked, str(fixture_system_stored.id), ACME)
    entries = len(await linked.storage.log(fixture_system_stored.id))
    cloud.refusal = httpx2.Response(
        409,
        json={
            "error": "conflict",
            "message": "the cloud holds it at a, and the package carries it at b",
        },
    )
    with pytest.raises(Conflict) as refused:
        await confirmed(linked, waiting(answer))
    assert "carries it at b" in str(refused.value)
    assert cloud.accepted == []
    assert len(list((linked.data_dir / "copies").glob("*"))) == 2
    assert len(await linked.storage.log(fixture_system_stored.id)) == entries


async def test_a_bring_imports_the_package_naming_the_organisation_and_the_state(
    linked: ServerContext, cloud: FakeCloud, tmp_path: Path
) -> None:
    package, system = await a_package(linked, tmp_path, "brought-down")
    cloud.packages[system.id] = package.read_bytes()
    written = await bring_from_cloud(linked, ACME, str(system.id))
    stored = await linked.storage.get_product_system(system.id)
    assert written.value.id == system.id
    assert stored.copied_from == CopiedFrom(
        place="cloud", source=ACME, id=system.id, hash=state_of(stored)
    )
    entry = (await linked.storage.log(system.id))[-1]
    assert entry.source == "import"
    assert f"from cloud {ACME}" in entry.message


async def test_a_bring_naming_a_database_this_engine_lacks_names_it_and_the_tool(
    linked: ServerContext, cloud: FakeCloud, tmp_path: Path
) -> None:
    package, system = await a_package(linked, tmp_path, "lacking-a-database")
    cloud.packages[system.id] = package.read_bytes()
    elsewhere = dataclasses.replace(linked, inventory=ElsewhereInventory())
    with pytest.raises(NotFound) as refused:
        await bring_from_cloud(elsewhere, ACME, str(system.id))
    said = str(refused.value)
    assert "fixture 1 unit process" in said
    assert "install_database" in said and "list_sources" in said
    with pytest.raises(NotFound):
        await linked.storage.get_product_system(system.id)


async def test_the_cloud_s_list_is_answered_as_the_cloud_names_it(
    linked: ServerContext, cloud: FakeCloud
) -> None:
    listed = await list_cloud_product_systems(linked, ACME)
    assert listed.value == []
    held = fixture_system().product_system
    assert held is not None
    cloud.systems[ACME] = [
        {
            "id": str(held.id),
            "name": "a bottle",
            "description": "",
            "database": FIXTURE_DATABASE.name,
            "hash": "b" * 64,
            "protected": False,
            "copied_from": None,
        }
    ]
    listed = await list_cloud_product_systems(linked, ACME)
    assert [one.name for one in listed.value] == ["a bottle"]
    assert [request.url.path for request in cloud.requests] == [
        "/api/copies/acme/systems",
        "/api/copies/acme/systems",
    ]


async def test_a_cloud_that_cannot_be_reached_is_unavailable(
    linked: ServerContext, cloud: FakeCloud
) -> None:
    cloud.broken = True
    with pytest.raises(Unavailable):
        await list_cloud_product_systems(linked, ACME)


async def test_a_stored_credential_opens_one_session_on_its_first_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ecosemantic.policy.company_path", lambda: tmp_path / "company.json")
    systems = tmp_path / "systems"
    systems.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    logto = FakeLogto()
    cloud = FakeCloud()
    credential_file = tmp_path / "credential.json"
    FileStore(credential_file).save(
        Credential(
            bridge_url=BRIDGE,
            client_id=BROWSER_CLIENT_ID,
            engine=ENGINE,
            account=ACCOUNT,
            handle=HANDLE,
            page_url=PAGE_URL,
            refresh_token="rt-kept",
        )
    )
    logto.live_refresh.add("rt-kept")
    both = Both(logto, cloud)
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(both.answer)) as http:
        link = stored_link(BRIDGE, systems, credential_file, http, data)
        assert isinstance(link, StoredLink)
        assert link.confirmed_by().id == ACCOUNT
        assert await link.systems(ACME) == []
        assert await link.systems(ACME) == []
    paths = [request.url.path for request in logto.requests]
    assert paths.count("/.well-known/ecosemantic-bridge") == 1
    assert paths.count(OPENID_PATH) == 1
    assert paths.count(TOKEN_PATH) == 2
    assert [request.url.path for request in cloud.requests] == [
        "/api/copies/acme/systems",
        "/api/copies/acme/systems",
    ]


async def test_a_stored_link_without_a_credential_names_the_sign_in(tmp_path: Path) -> None:
    systems = tmp_path / "systems"
    systems.mkdir()
    async with httpx2.AsyncClient(transport=FakeCloud().transport) as http:
        link = stored_link(BRIDGE, systems, tmp_path / "credential.json", http, tmp_path)
        assert link is not None
        with pytest.raises(Unavailable) as refused:
            await link.organisations()
    assert "ecosemantic bridge sign-in" in (refused.value.hint or "")


async def test_the_link_a_bridge_started_posts_to_the_cloud_it_discovered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ecosemantic.policy.company_path", lambda: tmp_path / "company.json")
    logto = FakeLogto()
    session = HeldSession()
    async with httpx2.AsyncClient(transport=logto.transport) as http:
        config = await discover(http, BRIDGE)
    start = BridgeStart(
        bridge_url=BRIDGE,
        config=config,
        session=session,
        engine=ENGINE,
        account=ACCOUNT,
        handle=HANDLE,
        page_url=PAGE_URL,
        check=lambda proof, path: True,
    )
    cloud = FakeCloud()
    async with httpx2.AsyncClient(transport=cloud.transport) as http:
        link = cloud_link(start, http, tmp_path)
        assert await link.systems(ACME) == []
    assert [request.url.host for request in cloud.requests] == ["cloud.test"]
    assert link.confirmed_by().name == HANDLE
    assert link.engine == ENGINE
