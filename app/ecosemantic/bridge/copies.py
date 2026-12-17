"""The engine's cloud link: the copies API the cloud's bridge publishes the origin of, the token the
sign-in grants for the cloud's resource, and the pending copy the person confirms on the engine's
own page."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import httpx2
from pydantic import BaseModel, ValidationError

from ecosemantic.bridge.credentials import (
    Credential,
    CredentialStore,
    has_credential_store,
    store_for,
)
from ecosemantic.bridge.session import Session, TunnelSession
from ecosemantic.bridge.signin import discover, provider
from ecosemantic.bridge.start import BridgeStart, engine_version, now
from ecosemantic.errors import (
    ErrorEnvelope,
    Unavailable,
    error_from,
    field_error,
)
from ecosemantic.mcp.copies import (
    CloudCopies,
    CloudCopy,
    CloudOrganisation,
)
from ecosemantic.model.entities import Actor
from ecosemantic.policy import Ruling, rules_for
from ecosemantic.ports.types import ProductSystemSummary

COPIES_PATH = "/api/copies"
ORGANISATIONS_PATH = f"{COPIES_PATH}/organisations"
VERSION_HEADER = "X-EcoSemantic-Version"
ENGINE_HEADER = "X-EcoSemantic-Engine"
PACKAGE_TYPE = "application/zip"
NO_CREDENTIAL = "this systems directory is not signed in to the bridge"
SIGN_IN = "run ecosemantic bridge sign-in"


def _body(response: httpx2.Response, what: str) -> object:
    """The JSON document an answer carries; Unavailable for one that carries none."""
    try:
        return response.json()
    except ValueError as error:
        raise Unavailable(f"{what} answered no JSON document") from error


def _rows(body: object, what: str) -> list[object]:
    """The documents a body lists; Unavailable for a body that lists none."""
    if not isinstance(body, list):
        raise Unavailable(f"{what} answered no list of documents")
    return body


def _read[M: BaseModel](model: type[M], document: object, what: str) -> M:
    """One document an answer carries, read as its model; Unavailable for one this engine cannot
    read."""
    try:
        return model.model_validate(document)
    except ValidationError as error:
        raise Unavailable(
            f"{what} answered a document this engine cannot read: {field_error(error)}"
        ) from error


async def _answer(send: Awaitable[httpx2.Response], what: str) -> httpx2.Response:
    """The cloud's answer: a failure to reach it refused as unavailable naming what was being
    reached, and a status that is no success refused as the typed error the envelope its body
    carries names."""
    try:
        response = await send
    except httpx2.HTTPError as failure:
        said = str(failure) or type(failure).__name__
        raise Unavailable(f"{what} could not be reached: {said}") from failure
    if response.is_success:
        return response
    try:
        envelope = ErrorEnvelope.model_validate_json(response.content)
    except ValidationError:
        raise Unavailable(f"{what} answered {response.status_code}") from None
    raise error_from(envelope)


@dataclass(frozen=True)
class CloudLink:
    """The cloud an engine's copies travel over: the origin the bridge's discovery document names,
    the session the sign-in grants the cloud's token with, the engine and person the credential
    names, and the ruling that closes the boundary."""

    http: httpx2.AsyncClient
    cloud_origin: str
    session: Session
    engine: uuid.UUID
    account: str
    handle: str
    ruling: Ruling

    def confirmed_by(self) -> Actor:
        """The person a confirmation is made by: the account the credential signs this engine in
        as, named by its handle."""
        return Actor(kind="person", id=self.account, name=self.handle)

    async def organisations(self) -> list[CloudOrganisation]:
        """Every organisation this person belongs to in the cloud, with the databases each
        serves."""
        response = await self._get(ORGANISATIONS_PATH, "the cloud's copies API")
        body = _body(response, "the cloud's copies API")
        return [
            _read(CloudOrganisation, row, "the cloud's copies API")
            for row in _rows(body, "the cloud's copies API")
        ]

    async def systems(self, organisation: str) -> list[ProductSystemSummary]:
        """The product systems one organisation holds, each at the state it stands at there."""
        path = self._organisation(organisation, "/systems")
        response = await self._get(path, "the cloud's copies API")
        body = _body(response, "the cloud's copies API")
        return [
            _read(ProductSystemSummary, row, "the cloud's copies API")
            for row in _rows(body, "the cloud's copies API")
        ]

    async def download(
        self, organisation: str, product_system_id: uuid.UUID, destination: Path
    ) -> None:
        """Write the model package the cloud holds for one product system at the destination."""
        path = self._organisation(organisation, "/systems") + f"/{product_system_id}/package.zip"
        response = await self._get(path, "the cloud's copies API")
        destination.write_bytes(response.content)

    async def send(self, organisation: str, package: Path) -> CloudCopy:
        """Post a model package to an organisation, naming the core that wrote it and the engine it
        came from, and answer the id and the state the cloud holds for it."""
        path = self._organisation(organisation, "/systems")
        what = "the cloud's copies API"
        response = await _answer(
            self.http.post(
                self._address(path),
                content=package.read_bytes(),
                headers={
                    **await self._bearer(),
                    "content-type": PACKAGE_TYPE,
                    VERSION_HEADER: engine_version(),
                    ENGINE_HEADER: str(self.engine),
                },
            ),
            what,
        )
        return _read(CloudCopy, _body(response, what), what)

    def _address(self, path: str) -> str:
        """An address under the cloud's origin."""
        return f"{self.cloud_origin.rstrip('/')}{path}"

    def _organisation(self, organisation: str, path: str) -> str:
        """The copies path under one organisation, its handle quoted for the path."""
        return f"{COPIES_PATH}/{quote(organisation, safe='')}{path}"

    async def _bearer(self) -> dict[str, str]:
        """The headers that name the person this engine copies as."""
        return {"authorization": f"Bearer {await self.session.cloud_access_token()}"}

    async def _get(self, path: str, what: str) -> httpx2.Response:
        """One request under the cloud's origin, carrying the cloud's access token."""
        return await _answer(self.http.get(self._address(path), headers=await self._bearer()), what)


class StoredLink:
    """The cloud link of an engine whose bridge relay is not running but whose systems directory
    keeps a credential: the bridge is discovered and the session built on the first copy, so a
    start reaches no network and one rotating refresh token is renewed by one session."""

    def __init__(
        self,
        http: httpx2.AsyncClient,
        bridge_url: str,
        store: CredentialStore,
        ruling: Ruling,
    ) -> None:
        self.http = http
        self.bridge_url = bridge_url
        self.store = store
        self.ruling = ruling
        self._opening = asyncio.Lock()
        self._link: CloudLink | None = None

    def confirmed_by(self) -> Actor:
        """The person a confirmation is made by, from the credential this directory keeps."""
        held = self._credential()
        return Actor(kind="person", id=held.account, name=held.handle)

    async def organisations(self) -> list[CloudOrganisation]:
        """Every organisation this person belongs to in the cloud, with the databases each
        serves."""
        return await (await self._opened()).organisations()

    async def systems(self, organisation: str) -> list[ProductSystemSummary]:
        """The product systems one organisation holds, each at the state it stands at there."""
        return await (await self._opened()).systems(organisation)

    async def download(
        self, organisation: str, product_system_id: uuid.UUID, destination: Path
    ) -> None:
        """Write the model package the cloud holds for one product system at the destination."""
        await (await self._opened()).download(organisation, product_system_id, destination)

    async def send(self, organisation: str, package: Path) -> CloudCopy:
        """Post a model package to an organisation and answer the id and state the cloud holds for
        it."""
        return await (await self._opened()).send(organisation, package)

    def _credential(self) -> Credential:
        """The credential this systems directory keeps now, refused naming the sign-in where it
        keeps none."""
        held = self.store.load()
        if held is None:
            raise Unavailable(NO_CREDENTIAL, hint=SIGN_IN)
        return held

    async def _opened(self) -> CloudLink:
        """The link the credential and the bridge's discovery document make, opened once."""
        async with self._opening:
            if self._link is None:
                credential = self._credential()
                config = await discover(self.http, self.bridge_url)
                oidc = await provider(self.http, config.issuer)
                self._link = CloudLink(
                    http=self.http,
                    cloud_origin=config.cloud_origin,
                    session=TunnelSession(self.http, config, oidc, self.store, credential, now),
                    engine=credential.engine,
                    account=credential.account,
                    handle=credential.handle,
                    ruling=self.ruling,
                )
            return self._link


def cloud_link(start: BridgeStart, http: httpx2.AsyncClient, data_dir: Path) -> CloudCopies:
    """The cloud link a bridge's start binds into the server's context: the session its tokens are
    renewed through, the credential's engine and person, and the ruling of this data directory."""
    return CloudLink(
        http=http,
        cloud_origin=start.config.cloud_origin,
        session=start.session,
        engine=start.engine,
        account=start.account,
        handle=start.handle,
        ruling=rules_for(data_dir),
    )


def stored_link(
    bridge_url: str,
    systems_dir: Path,
    credential_file: Path | None,
    http: httpx2.AsyncClient,
    data_dir: Path,
) -> CloudCopies | None:
    """The cloud link a stored credential gives an engine whose bridge relay is not running, and
    none for a machine with no store to keep a credential in and no file naming one."""
    if credential_file is None and not has_credential_store():
        return None
    return StoredLink(
        http=http,
        bridge_url=bridge_url,
        store=store_for(bridge_url, systems_dir, credential_file),
        ruling=rules_for(data_dir),
    )
