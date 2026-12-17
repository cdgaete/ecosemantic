"""The copy tools: what the person's cloud organisations hold, a product system sent to one and one
brought down from it, and the pending copy the person confirms on the engine's own page before
anything leaves this computer."""

from __future__ import annotations

import asyncio
import re
import tempfile
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from fastmcp import FastMCP
from pydantic import BaseModel

from ecosemantic.compute.links import pinned_documents
from ecosemantic.errors import Invalid, NotFound, NotSupported
from ecosemantic.files import read_bytes, write_whole
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import READ, WRITE
from ecosemantic.mcp.envelopes import Answer, Written, as_uuid, bound, boundary
from ecosemantic.mcp.requests import answer_write
from ecosemantic.mcp.systems import SystemCard
from ecosemantic.model.entities import Actor, CopiedFrom, ProductSystem, state_of
from ecosemantic.model.refs import Database
from ecosemantic.package.model_package import (
    export_stored_model,
    import_model_package,
    read_model_package,
)
from ecosemantic.ports.types import UPLOAD_BYTES, ProductSystemSummary

COPIES = "copies"
PENDING = re.compile(r"^[0-9a-f]{32}$")
NO_CLOUD = (
    "this server holds no cloud link: an engine sends and brings copies over the cloud resource "
    "its bridge's sign-in grants, so it runs on an engine started with the bridge"
)


class CloudOrganisation(BaseModel):
    """An organisation a person copies a product system into or out of, as the cloud names it: the
    person's role there, whether it is their own, whether it takes copies from engines, and the
    databases it serves."""

    handle: str
    name: str
    role: str
    personal: bool
    accepts: bool
    databases: list[Database]


class CloudCopy(BaseModel):
    """What a cloud answers a model package it accepted: the id the product system holds there and
    the state it landed at."""

    id: uuid.UUID
    hash: str


class PendingCopy(BaseModel):
    """A copy waiting for the person's word on the engine's own page: the product system, its name,
    the organisation it goes to and the state the package carries."""

    id: str
    product_system_id: uuid.UUID
    system_name: str
    organisation: str
    organisation_name: str
    hash: str
    created: datetime


class Boundary(Protocol):
    """What a copy asks of a policy ruling: whether this engine sends to one organisation and
    brings from any, each refusing in its own words where the ruling closes the way."""

    def allows_send(self, organisation: str) -> None: ...

    def allows_bring(self) -> None: ...


class CloudCopies(Protocol):
    """The cloud an engine copies through: the organisations a person belongs to and the systems
    each holds, one package down and one up, the person and engine the sign-in names, and the
    ruling that closes the boundary."""

    @property
    def ruling(self) -> Boundary: ...

    def confirmed_by(self) -> Actor: ...

    async def organisations(self) -> list[CloudOrganisation]: ...

    async def systems(self, organisation: str) -> list[ProductSystemSummary]: ...

    async def download(
        self, organisation: str, product_system_id: uuid.UUID, destination: Path
    ) -> None: ...

    async def send(self, organisation: str, package: Path) -> CloudCopy: ...


def cloud_of(context: ServerContext) -> CloudCopies:
    """The cloud this server copies through, refused as NotSupported where it holds none."""
    if context.copies is None:
        raise NotSupported(NO_CLOUD)
    return context.copies


def same_database(named: Database, held: Database) -> bool:
    """Whether two records name one database: the same name, version and system model, whatever
    build each of them holds."""
    return (named.name, named.version, named.system_model) == (
        held.name,
        held.version,
        held.system_model,
    )


def database_label(database: Database) -> str:
    """A database as a refusal names it: its name, its version and the system model it is built
    on."""
    return f"{database.name} {database.version} {database.system_model}"


def unserved(documents: Sequence[ProductSystem], served: Sequence[Database]) -> list[Database]:
    """The databases the documents name that a side does not serve, each once, compared on name,
    version and system model."""
    found: list[Database] = []
    for document in documents:
        named = document.database
        if any(same_database(named, held) for held in served):
            continue
        if not any(same_database(named, other) for other in found):
            found.append(named)
    return found


def unserved_named(databases: Sequence[Database]) -> str:
    """The databases a side does not serve, as a refusal names them."""
    return ", ".join(database_label(database) for database in databases)


def pending_directory(context: ServerContext) -> Path:
    """The directory a pending copy waits in, under this data directory."""
    return context.data_dir / COPIES


def pending_file(context: ServerContext, pending: str, suffix: str) -> Path:
    """The document or the package one pending copy is kept as, NotFound for an id that names no
    pending copy."""
    if PENDING.fullmatch(pending) is None:
        raise NotFound(f"{pending!r} names no pending copy")
    return pending_directory(context) / f"{pending}{suffix}"


def pending_copy(context: ServerContext, pending: str) -> PendingCopy:
    """The pending copy an id names, NotFound for one nothing waits under."""
    document = pending_file(context, pending, ".json")
    if not document.is_file():
        raise NotFound(f"no copy is waiting under {pending!r} on this engine")
    return PendingCopy.model_validate_json(read_bytes(document))


def forget(context: ServerContext, pending: str) -> None:
    """Delete a pending copy's document and package once it is answered."""
    for suffix in (".json", ".zip"):
        pending_file(context, pending, suffix).unlink(missing_ok=True)


async def list_cloud_product_systems(
    context: ServerContext, organisation: str
) -> Answer[list[ProductSystemSummary]]:
    """The product systems one organisation of the person's holds in the cloud, each with the hash
    it stands at and the place it was copied from. Refused where the ruling keeps the cloud out."""
    link = cloud_of(context)
    link.ruling.allows_bring()
    return Answer[list[ProductSystemSummary]](value=await link.systems(organisation))


async def send_to_cloud(
    context: ServerContext, product_system_id: str, organisation: str
) -> Answer[PendingCopy]:
    """Write a product system as a model package and hold it as a pending copy, answering the page
    the person confirms it at: nothing reaches the cloud until they do. Refused where the ruling
    closes sending, where the cloud names no such organisation for this account, where the
    organisation takes no copies from engines, and naming every database it does not serve."""
    link = cloud_of(context)
    link.ruling.allows_send(organisation)
    system = await context.storage.get_product_system(as_uuid(product_system_id))
    held = await link.organisations()
    found = next((one for one in held if one.handle == organisation), None)
    if found is None:
        named = ", ".join(one.handle for one in held) or "none"
        raise NotFound(
            f"the cloud names no organisation {organisation!r} for this account; it names {named}"
        )
    if not found.accepts:
        raise Invalid(f"the organisation {organisation!r} does not accept copies from engines")
    linked = await pinned_documents(system, context.storage.get_version)
    lacking = unserved([system, *linked.values()], found.databases)
    if lacking:
        raise Invalid(
            f"the organisation {organisation!r} does not serve {unserved_named(lacking)}: a "
            "copy goes only between two sides that serve every database its systems name, the "
            "systems it links included"
        )
    pending = uuid.uuid4().hex
    directory = pending_directory(context)
    directory.mkdir(parents=True, exist_ok=True)
    package = pending_file(context, pending, ".zip")
    stored, entry = await export_stored_model(
        context.storage, system.id, package, context.acting(), context.resolver
    )
    written = package.stat().st_size
    if written > UPLOAD_BYTES:
        package.unlink(missing_ok=True)
        raise Invalid(f"the model package is {written} bytes; a copy holds at most {UPLOAD_BYTES}")
    document = PendingCopy(
        id=pending,
        product_system_id=stored.id,
        system_name=stored.name,
        organisation=found.handle,
        organisation_name=found.name,
        hash=entry.result_hash,
        created=datetime.now(UTC),
    )
    await asyncio.to_thread(
        write_whole,
        pending_file(context, pending, ".json"),
        document.model_dump_json().encode("utf-8"),
    )
    return Answer[PendingCopy](
        value=document,
        hint=(
            "the package waits on this computer: nothing reaches the cloud until the person "
            "confirms the copy at the link, and an agent cannot confirm it"
        ),
        view_url=context.page_at(f"/copies/{pending}"),
    )


async def bring_from_cloud(
    context: ServerContext, organisation: str, product_system_id: str
) -> Written[SystemCard]:
    """Download a product system's model package from an organisation and store it as a new one,
    naming where it came from and the state it left at. Refused where the ruling keeps the cloud
    out, and naming every database its systems need that this engine does not serve, with the tool
    that installs an open one."""
    link = cloud_of(context)
    link.ruling.allows_bring()
    with tempfile.TemporaryDirectory() as work:
        package = Path(work) / "copy.zip"
        await link.download(organisation, as_uuid(product_system_id), package)
        root, linked = await asyncio.to_thread(read_model_package, package)
        lacking = unserved([root, *linked], await context.inventory.list_databases())
        if lacking:
            raise NotFound(
                f"the copy names {unserved_named(lacking)}, which this engine does not serve: "
                "install_database installs an open one, naming its source with list_sources, and "
                "a licensed one is installed by the person with their own account"
            )
        system, entry = await import_model_package(
            package,
            context.storage,
            context.acting(),
            copied_from=CopiedFrom(
                place="cloud", source=organisation, id=root.id, hash=state_of(root)
            ),
        )
    card = SystemCard.of(system, entry.result_hash, context.deep_link(system.id))
    return await answer_write(context, card, entry, None, system)


async def confirmed(context: ServerContext, pending: str) -> CloudCopy:
    """Send the pending copy's package to its organisation, append the engine's log entry naming
    the person who confirmed, the organisation and the state the copy left at, and forget the
    pending. A cloud that refuses leaves the pending waiting for another confirmation."""
    link = cloud_of(context)
    document = pending_copy(context, pending)
    answer = await link.send(document.organisation, pending_file(context, pending, ".zip"))
    async with context.lock(document.product_system_id):
        system = await context.storage.get_product_system(document.product_system_id)
        await context.storage.put_product_system(
            system,
            link.confirmed_by(),
            f"sent product system {system.name} to {document.organisation_name} "
            f"({document.organisation}) at {document.hash}",
            source="copy",
        )
    await asyncio.to_thread(forget, context, pending)
    return answer


async def cancelled(context: ServerContext, pending: str) -> PendingCopy:
    """Forget the pending copy an id names and answer it, posting nothing to the cloud."""
    document = pending_copy(context, pending)
    await asyncio.to_thread(forget, context, pending)
    return document


def register(server: FastMCP) -> None:
    """Register the three copy tools, in roster order."""
    server.tool(
        name="list_cloud_product_systems",
        annotations=READ,
        description=(
            "The product systems one of the person's cloud organisations holds, each with the "
            "hash it stands at and the place it was copied from. bring_from_cloud stores one "
            "here; send_to_cloud sends one there."
        ),
    )(boundary(bound(list_cloud_product_systems)))
    server.tool(
        name="send_to_cloud",
        annotations=WRITE,
        description=(
            "Write a product system as a model package and hold it as a pending copy, answering "
            "the engine's page where the person confirms it: nothing reaches the cloud until they "
            "do, and an agent cannot confirm it. Refused where this engine's ruling closes "
            "sending, where the cloud names no such organisation for the person, and naming every "
            "database the organisation does not serve."
        ),
    )(boundary(bound(send_to_cloud)))
    server.tool(
        name="bring_from_cloud",
        annotations=WRITE,
        description=(
            "Download a product system's model package from a cloud organisation and store it as "
            "a new one, recording the organisation and the state it left at. Refused where this "
            "engine's ruling keeps the cloud out, and naming every database the copy needs that "
            "this engine does not serve: install_database installs an open one."
        ),
    )(boundary(bound(bring_from_cloud)))
