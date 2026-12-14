"""The product system tools: list, read, create, patch, delete, validate, export, import, log."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastmcp import FastMCP
from pydantic import Field

from ecosemantic.compute import edits
from ecosemantic.compute.edits import (
    background_references,
    new_product_system,
    patch_product_system,
)
from ecosemantic.compute.links import held_pins, pinned_documents, pinning
from ecosemantic.compute.parameters import uncertain_reads
from ecosemantic.errors import Invalid, NotFound, build_label
from ecosemantic.mcp.calculation import variant_of
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import DELETE, FILES, OVERWRITE, READ, WRITE
from ecosemantic.mcp.envelopes import (
    Answer,
    Listing,
    Written,
    WrittenPath,
    as_uuid,
    bound,
    boundary,
    listing,
    object_schema,
    serialised,
)
from ecosemantic.mcp.host import DOWNLOAD_PACKAGE, output_file, refuse_host
from ecosemantic.mcp.linking import others
from ecosemantic.mcp.requests import answer_write, open_requests
from ecosemantic.mcp.system_replies import (
    CompactSystem,
    ProcessRead,
    SystemDetail,
    compact_system,
    process_read,
)
from ecosemantic.mcp.treatments import treatments_in
from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.validation import ValidationReport, validate
from ecosemantic.package.model_package import export_model_package, import_model_package, stated_at
from ecosemantic.ports.types import (
    Limit,
    LogEntry,
    Page,
    ProductSystemSummary,
    Summarised,
    page_start,
)

LOG_PAGE = 10


class SystemCard(ProductSystemSummary):
    """A summary with the link to its page, when the server serves one."""

    view_url: str | None = None

    @classmethod
    def of(
        cls, system: Summarised, stored_hash: str | None = None, view_url: str | None = None
    ) -> SystemCard:
        """The listing's view of a document at the stored state a hash names, with its link."""
        return cls(**ProductSystemSummary.of(system, stored_hash).model_dump(), view_url=view_url)


class SystemRead(Answer[ProductSystem]):
    """A product system whole, with the count of open requests on it and the uncertain parameters
    each exchange reading a formula inherits."""

    kind: Literal["full"] = "full"
    open_requests: int = 0
    uncertain_reads: dict[uuid.UUID, list[str]] = Field(default_factory=dict)


SystemAnswer = Annotated[CompactSystem | ProcessRead | SystemRead, Field(discriminator="kind")]


async def list_product_systems(context: ServerContext) -> Answer[list[SystemCard]]:
    summaries = await context.storage.list_product_systems()
    return Answer[list[SystemCard]](
        value=[SystemCard(**s.model_dump(), view_url=context.deep_link(s.id)) for s in summaries]
    )


async def get_product_system(
    context: ServerContext,
    product_system_id: str,
    variant: str | None = None,
    detail: SystemDetail = "compact",
    process: str | None = None,
    cursor: str | None = None,
) -> SystemAnswer:
    """One product system as a compact overview, as one process of it, or whole."""
    system = await context.storage.get_product_system(as_uuid(product_system_id))
    resolved = system if variant is None else await variant_of(context, system, variant)
    link = context.deep_link(system.id)
    if detail == "full":
        for name, value in (("process", process), ("cursor", cursor)):
            if value is not None:
                raise Invalid(f'{name} has no meaning under detail="{detail}"')
        return SystemRead(
            value=resolved,
            open_requests=await open_requests(context.storage, system.id),
            view_url=link,
            uncertain_reads=uncertain_reads(resolved),
        )
    if process is not None:
        return process_read(resolved, process, variant=variant, cursor=cursor, view_url=link)
    return compact_system(
        resolved,
        open_requests=await open_requests(context.storage, system.id),
        variant=variant,
        cursor=cursor,
        view_url=link,
    )


async def create_product_system(
    context: ServerContext, name: str, database: str, description: str = "", notes: str = ""
) -> Written[SystemCard]:
    found = await context.inventory.get_database(database)
    system = new_product_system(name, found, description, notes)
    entry = await context.storage.put_product_system(
        system, context.acting(), f"created product system {name}"
    )
    card = SystemCard.of(system, entry.result_hash, context.deep_link(system.id))
    return await answer_write(context, card, entry, None, system)


async def update_product_system(
    context: ServerContext,
    product_system_id: str,
    name: str | None = None,
    description: str | None = None,
    notes: str | None = None,
    reference_process: str | None = None,
    protected: bool | None = None,
) -> Written[SystemCard]:
    stored = await context.storage.get_product_system(as_uuid(product_system_id))
    changed = patch_product_system(
        stored,
        name=name,
        description=description,
        notes=notes,
        reference_process=reference_process,
        protected=protected,
    )
    entry = await context.storage.put_product_system(
        changed, context.acting(), f"updated product system {changed.name}"
    )
    card = SystemCard.of(changed, entry.result_hash, context.deep_link(changed.id))
    return await answer_write(context, card, entry, stored, changed)


async def rebase_database(
    context: ServerContext, product_system_id: str, database: str | None = None
) -> Written[SystemCard]:
    stored = await context.storage.get_product_system(as_uuid(product_system_id))
    installed = await context.inventory.get_database(database or stored.database.name)
    moved = edits.rebase_database(stored, installed)
    placed = background_references(moved)
    lacking = set(await context.inventory.missing([ref for _, _, ref in placed]))
    if lacking:
        named = [f"{where} · {label} · {ref.id}" for where, label, ref in placed if ref in lacking]
        raise NotFound(
            f"{installed.name!r} lacks {len(named)} references {stored.name} names: "
            + "; ".join(named)
        )
    leaving = stored.database.fingerprint
    left = build_label(leaving)
    entry = await context.storage.put_product_system(
        moved,
        context.acting(),
        f"moved product system {moved.name} from {stored.database.name!r} at {left} to "
        f"{installed.name!r} at {build_label(installed.fingerprint)}",
    )
    card = SystemCard.of(moved, entry.result_hash, context.deep_link(moved.id))
    return await answer_write(context, card, entry, stored, moved)


async def delete_product_system(
    context: ServerContext, product_system_id: str
) -> Answer[SystemCard]:
    stored = await context.storage.get_product_system(as_uuid(product_system_id))
    if stored.protected:
        raise Invalid(
            f"{stored.name} is protected; clear protected with update_product_system first"
        )
    linking = pinning(stored.id, await others(context.storage, stored.id))
    if linking:
        raise Invalid(f"{stored.name} is linked by {linking}; delete their links first")
    await context.runs.delete_runs(stored.id)
    await context.storage.delete_product_system(stored.id, context.acting())
    return Answer[SystemCard](value=SystemCard.of(stored))


async def validate_product_system(
    context: ServerContext, product_system_id: str, target: str | None = None
) -> Answer[ValidationReport]:
    system = await context.storage.get_product_system(as_uuid(product_system_id))
    installed = await context.inventory.get_database(system.database.name)
    pins = await held_pins(system, context.storage)
    documents = [system, *(p.document for p in pins if p.document is not None)]
    treatments = await treatments_in(context.inventory, documents)
    return Answer[ValidationReport](value=validate(system, target, pins, installed, treatments))


async def export_model(
    context: ServerContext, product_system_id: uuid.UUID, destination: Path
) -> tuple[ProductSystem, LogEntry]:
    """Write a product system and the documents it pins as an openLCA package at the destination,
    at the state its log states; the system as read and the entry the export records."""
    system = await context.storage.get_product_system(product_system_id)
    linked = await pinned_documents(system, context.storage.get_version)
    at = stated_at(system, await context.storage.log(system.id))
    entry = await asyncio.to_thread(
        export_model_package,
        system,
        destination,
        context.acting(),
        context.resolver,
        linked=linked,
        at=at,
    )
    return system, entry


async def export_product_system(
    context: ServerContext, product_system_id: str, path: str, replace: bool = False
) -> Answer[WrittenPath]:
    refuse_host(context, "export_product_system", instead=DOWNLOAD_PACKAGE)
    destination = output_file(path, replace=replace)
    _, entry = await export_model(context, as_uuid(product_system_id), destination)
    return Answer[WrittenPath](value=WrittenPath(path=str(destination), hash=entry.result_hash))


async def import_product_system(context: ServerContext, path: str) -> Written[SystemCard]:
    refuse_host(context, "import_product_system")
    system, entry = await import_model_package(Path(path), context.storage, context.acting())
    card = SystemCard.of(system, entry.result_hash, context.deep_link(system.id))
    return await answer_write(context, card, entry, None, system)


async def get_product_system_log(
    context: ServerContext,
    product_system_id: str,
    limit: Limit = LOG_PAGE,
    cursor: str | None = None,
) -> Listing[LogEntry]:
    entries = await context.storage.log(as_uuid(product_system_id))
    start = page_start(cursor, limit)
    page = Page[LogEntry].at_offset(
        entries[start : start + limit], start + limit < len(entries), start, limit
    )
    return listing(page)


def register(server: FastMCP) -> None:
    """Register the product system tools, in roster order."""
    server.tool(
        name="list_product_systems",
        annotations=READ,
        description=(
            "Every stored product system, with its database and its content hash: the hash "
            "over its processes, exchanges, parameters, cases, reference process and database "
            "build, which leaves out its name, description, scenarios and layout."
        ),
    )(boundary(bound(list_product_systems)))
    server.tool(
        name="get_product_system",
        annotations=READ,
        output_schema=object_schema(SystemAnswer),
        description=(
            "One product system, read compactly by default: its name, description, notes, "
            "database, reference process, protected, hash, open requests, a page of process "
            "summaries with their exchange counts, a page of its parameters with each one's "
            "value, formula, unit, description and uncertainty, its cases and scenarios. Every "
            "list states its total and how many it left out, and next_cursor reads the page "
            "that follows. Name process='<code>' for one process's metadata, a page of its "
            "exchanges and the uncertain parameters each of them reads. detail='full' answers "
            "the whole document with its processes, their exchanges, its parameters, cases "
            "and scenarios. There is no separate tool for the parts. Name a case or a "
            "scenario as variant to read the document with it applied and every formula "
            "resolved; a scenario behind the base is refused as calculate_impact refuses it. "
            "A scenario's base_hash is the base pin, the content hash without the cases and "
            "the database build, so it is never the system's hash."
        ),
    )(boundary(bound(get_product_system)))
    server.tool(
        name="create_product_system",
        annotations=WRITE,
        description=(
            "An empty product system on one background database this server serves. "
            "Model it with create_process and create_exchange."
        ),
    )(boundary(bound(create_product_system)))
    server.tool(
        name="update_product_system",
        annotations=WRITE,
        description=(
            "Patch a product system's name, description, notes, reference process or protected, "
            "the base process whose product, one unit of it, is the functional unit. Its "
            "database is fixed. protected is outside the content hash, so setting it leaves "
            "the version where it is, and a protected system cannot be deleted until protected "
            "is cleared."
        ),
    )(boundary(serialised(bound(update_product_system))))
    server.tool(
        name="rebase_database",
        annotations=WRITE,
        description=(
            "Move a product system onto an installed database: without database, onto the "
            "build of its own database this server holds; with database, onto that one, every "
            "background and elementary-flow reference of its exchanges and scenario overrides "
            "renamed to it, each id resolved there first, and nothing written while any does "
            "not resolve. One log entry names the database and build it leaves and the ones it "
            "takes. A calculation refuses a system on another build, or on none; this write "
            "accepts that its numbers may change. It moves the content hash, so the answer's "
            "consequences name the scenarios that need rebase_scenario and the systems whose "
            'links need rebase_links. Example: {"product_system_id": "…", "database": '
            '"ecoinvent-3.12-cutoff"}.'
        ),
    )(boundary(serialised(bound(rebase_database))))
    server.tool(
        name="delete_product_system",
        annotations=DELETE,
        description=(
            "Remove a product system, its log and its runs, and record the deletion with who "
            "made it. Nothing survives; export_product_system first to keep a copy. Refused "
            "while the system is protected, while another system links it, or while one of its "
            "runs is open."
        ),
    )(boundary(serialised(bound(delete_product_system))))
    server.tool(
        name="validate_product_system",
        annotations=READ,
        description=(
            "Run every structural case against a product system, against its reference "
            "process unless a target is named, and report each one with what to fix, the "
            "database build it names against the installed one among them. The cases advise: "
            "a calculation does not wait for them to pass, and refuses only a build other "
            "than the installed one."
        ),
    )(boundary(bound(validate_product_system)))
    server.tool(
        name="export_product_system",
        annotations=OVERWRITE,
        tags={FILES},
        description=(
            "Write a product system as a model package at the given path: one zip "
            "holding the openLCA JSON-LD layout, which openLCA opens directly, and the "
            "ecosemantic/ folder with what openLCA has no field for: the scenarios, the pins, "
            "the identities, the state as a version snapshot, and ecosemantic/log.jsonl, whose "
            "one entry records the export; the stored change log stays in the store. "
            "Background datasets travel as references, never as records. A path that holds a "
            "file is refused unless replace is passed. Example: "
            '{"product_system_id": "…", "path": "/home/person/widget.zip"}.'
        ),
    )(boundary(bound(export_product_system)))
    server.tool(
        name="import_product_system",
        annotations=WRITE,
        description=(
            "Read a model package at the given path and store the product system "
            "it carries as a new one. An id already stored is refused."
        ),
    )(boundary(bound(import_product_system)))
    server.tool(
        name="get_product_system_log",
        annotations=READ,
        description=(
            "The append-only change log of a product system, oldest entry first, a page of "
            "limit entries at a time; pass next_cursor to continue."
        ),
    )(boundary(bound(get_product_system_log)))
