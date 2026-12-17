"""The cloud's copies API behind a transport of its own: the organisations a person belongs to,
the systems each holds, the packages it hands out and the acceptances it records, so a copy
reaches no network."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx2

from ecosemantic.bridge.copies import COPIES_PATH, ORGANISATIONS_PATH
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.model.entities import state_of
from ecosemantic.package.model_package import read_model_package

CORE = "0.4.0"
ENGINE = uuid.uuid4()
ACME = "acme"
PERSONAL = "carlos"
BEARER = "the-cloud-token"


def organisation(
    handle: str = ACME,
    *,
    personal: bool = False,
    accepts: bool = True,
    databases: list[dict[str, Any]] | None = None,
    role: str = "modeller",
    name: str | None = None,
) -> dict[str, Any]:
    """An organisation as the cloud lists it, serving the fixture database unless another is
    named."""
    served = [FIXTURE_DATABASE.model_dump(mode="json")] if databases is None else databases
    return {
        "handle": handle,
        "name": handle.title() if name is None else name,
        "role": role,
        "personal": personal,
        "accepts": accepts,
        "databases": served,
    }


class FakeCloud:
    """The copies API of a cloud: what one person's organisations hold, the packages it hands out
    and the packages it accepted, with every request it was sent recorded."""

    def __init__(self) -> None:
        self.organisations: list[dict[str, Any]] = [organisation()]
        self.systems: dict[str, list[dict[str, Any]]] = {}
        self.packages: dict[uuid.UUID, bytes] = {}
        self.accepted: list[httpx2.Request] = []
        self.requests: list[httpx2.Request] = []
        self.refusal: httpx2.Response | None = None
        self.broken = False

    @property
    def transport(self) -> httpx2.MockTransport:
        """The transport a client makes every request through."""
        return httpx2.MockTransport(self.answer)

    @property
    def bodies(self) -> list[bytes]:
        """The body each acceptance carried."""
        return [request.content for request in self.accepted]

    @property
    def headers(self) -> list[Mapping[str, str]]:
        """The headers each acceptance carried."""
        return [request.headers for request in self.accepted]

    async def answer(self, request: httpx2.Request) -> httpx2.Response:
        """The answer this cloud gives one request, recorded first."""
        self.requests.append(request)
        if self.broken:
            return httpx2.Response(503)
        path = request.url.path
        if path == ORGANISATIONS_PATH:
            return httpx2.Response(200, json=self.organisations)
        if not path.startswith(f"{COPIES_PATH}/"):
            return httpx2.Response(404, text="no route")
        parts = path.removeprefix(f"{COPIES_PATH}/").split("/")
        handle = parts[0]
        if len(parts) == 2 and parts[1] == "systems" and request.method == "POST":
            return self._accept(request, handle)
        if len(parts) == 2 and parts[1] == "systems":
            return httpx2.Response(200, json=self.systems.get(handle, []))
        if len(parts) == 4 and parts[3] == "package.zip":
            held = self.packages.get(uuid.UUID(parts[2]))
            if held is None:
                return httpx2.Response(404, json={"error": "not_found", "message": "no package"})
            return httpx2.Response(200, content=held, headers={"content-type": "application/zip"})
        return httpx2.Response(404, text="no route")

    def _accept(self, request: httpx2.Request, handle: str) -> httpx2.Response:
        """Record an accepted package and answer the id and state it carries, as the cloud reads
        it, or the refusal the test set."""
        if self.refusal is not None:
            return self.refusal
        self.accepted.append(request)
        with TemporaryDirectory() as work:
            package = Path(work) / "package.zip"
            package.write_bytes(request.content)
            root, _ = read_model_package(package)
        return httpx2.Response(200, json={"id": str(root.id), "hash": state_of(root)})
