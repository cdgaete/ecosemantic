"""The report tools: the reports a store holds, one hydrated report, its check, a comparison of
product systems under several methods, and the writes a tool and a page route share."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import TypeVar

from fastmcp import FastMCP
from pydantic import BaseModel, JsonValue, ValidationError

from ecosemantic.compute.edits import invalid
from ecosemantic.compute.narrative import cited_aliases, written_narrative
from ecosemantic.compute.report_edits import (
    with_block,
    with_block_moved,
    with_block_replaced,
    with_group,
    with_group_changed,
    with_hashes,
    with_source,
    with_source_changed,
    without_block,
    without_group,
    without_source,
)
from ecosemantic.compute.reports import (
    Comparison,
    NarrativeCheck,
    ReportCheck,
)
from ecosemantic.errors import Invalid
from ecosemantic.files import write_whole
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import COMPUTE, DELETE, FILES, OVERWRITE, READ, WRITE
from ecosemantic.mcp.envelopes import (
    Answer,
    PlacedBlock,
    ReportAnswer,
    ReportWritten,
    WrittenReport,
    as_uuid,
    bound,
    boundary,
)
from ecosemantic.mcp.host import DOWNLOAD_REPORT, output_file, refuse_host
from ecosemantic.mcp.hydration import comparison, hydrate_report, narrative_values
from ecosemantic.mcp.panels import panel
from ecosemantic.model.entities import Actor, state_of
from ecosemantic.ports.reports import (
    ListedReport,
    NamedGroup,
    NarrativeBlock,
    ReportBlock,
    ReportCover,
    ReportDocument,
    ReportFormat,
    ReportSummary,
    SourceRef,
    moved_aliases,
    moved_report,
    twice,
)
from ecosemantic.tables.looks import held_looks, no_look
from ecosemantic.tables.report_export import ReportFile, render_report
from ecosemantic.tables.typeset import Letterhead

M = TypeVar("M", bound=BaseModel)


def _built(model: type[M], **fields: object) -> M:
    """The model these fields make, its refusal answered as the typed error a tool renders."""
    try:
        return model.model_validate(fields)
    except ValidationError as error:
        raise invalid(error) from error


def report_link(context: ServerContext, report_id: uuid.UUID) -> str | None:
    """The page of one report, keeping the token the announced URL carries."""
    return context.page_at(f"/reports/{report_id}")


def report_history_link(context: ServerContext, report_id: uuid.UUID) -> str | None:
    """The page of one report's history, keeping the token the announced URL carries."""
    return context.page_at(f"/reports/{report_id}/history")


def report_pdf_link(context: ServerContext, report_id: uuid.UUID) -> str | None:
    """The download of one report's PDF, keeping the token the announced URL carries."""
    return context.page_at(f"/api/reports/{report_id}/export", [("format", "pdf")])


async def list_reports(context: ServerContext, deleted: bool = False) -> Answer[list[ListedReport]]:
    """Every held report, the one updated last first, each with the sources it pins, the groups it
    holds and how many blocks they carry, and the alias of every source whose product system moved
    past the hash it pins; with deleted, the reports delete_report keeps deleted."""
    hashes = {summary.id: summary.hash for summary in await context.storage.list_product_systems()}
    return Answer[list[ListedReport]](
        value=[
            ListedReport(**summary.model_dump(), moved=moved_aliases(summary.sources, hashes))
            for summary in await context.reports.list_reports(deleted=deleted)
        ]
    )


async def get_report(
    context: ServerContext, report_id: str, seq: int | None = None
) -> ReportAnswer:
    """One stored report with every figure the engine computes for its sources at their pinned
    hashes, each source's state and each block's, read at the version seq names or at the last;
    the log names every write the report stood at, and the answer names the report's page, its
    history and its PDF where a view is served."""
    ident = as_uuid(report_id)
    held = (
        await context.reports.get_report(ident)
        if seq is None
        else await context.reports.get_version(ident, seq)
    )
    return ReportAnswer(
        value=await hydrate_report(context, held),
        view_url=report_link(context, held.document.id),
        history_url=report_history_link(context, held.document.id),
        pdf_url=report_pdf_link(context, held.document.id),
    )


async def check_report(context: ServerContext, report_id: str) -> Answer[ReportCheck]:
    """What checking a stored report found: each source's state and how many pin their current
    hash, each narrative's staleness and open points, and each gate's findings; it passes while
    no gate fails."""
    held = await context.reports.get_report(as_uuid(report_id))
    hydrated = await hydrate_report(context, held)
    return Answer[ReportCheck](
        value=hydrated.check, view_url=report_link(context, held.document.id)
    )


async def compare_product_systems(
    context: ServerContext, sources: list[SourceRef], method_ids: list[str]
) -> Answer[Comparison]:
    """Several product systems scored over several methods, each read at the hash it pins or at its
    current one where it names none, in one table a row per source. A source the engine cannot read
    answers its state and no figure."""
    for repeated, what in (
        (twice([source.alias for source in sources]), "a comparison"),
        (twice(method_ids), "a comparison of methods"),
    ):
        if repeated is not None:
            raise Invalid(f"{what} names {repeated} twice")
    return Answer[Comparison](value=await comparison(context, sources, method_ids))


async def write_report(
    context: ServerContext,
    report_id: uuid.UUID,
    edit: Callable[[ReportDocument], Awaitable[ReportDocument]],
    actor: Actor,
    message: str,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """Write a report under its lock: the record as the store holds it, the document the edit
    makes of it, and the entry the write appended. A base the store has moved past raises the
    conflict every version a write names answers with."""
    async with context.lock(report_id):
        held = await context.reports.get_report(report_id)
        if base is not None and base != held.seq:
            raise moved_report(report_id)
        document = await edit(held.document)
        entry = await context.reports.put_report(document, actor, message, base=held.seq)
    return ReportWritten[ReportDocument](
        value=document, logged=entry, view_url=report_link(context, document.id)
    )


async def created_report(
    context: ServerContext, title: str, description: str, actor: Actor
) -> ReportWritten[ReportDocument]:
    """A report with a fresh id, its title and description as given, as its first log entry."""
    document = _built(ReportDocument, id=uuid.uuid4(), title=title, description=description)
    entry = await context.reports.put_report(document, actor, "created the report", base=None)
    return ReportWritten[ReportDocument](
        value=document, logged=entry, view_url=report_link(context, document.id)
    )


async def updated_report(
    context: ServerContext,
    report_id: uuid.UUID,
    title: str | None,
    description: str | None,
    look: str | None,
    cover: ReportCover | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with its title, its description, its look or its cover replaced, a cover given
    replacing the one it holds whole; no_look where it names a look this server holds not, and
    Invalid where it names none of the four."""
    if look is not None and look not in held_looks():
        raise no_look(look)

    async def edit(document: ReportDocument) -> ReportDocument:
        fields = {
            name: value
            for name, value in (
                ("title", title),
                ("description", description),
                ("look", look),
                ("cover", cover),
            )
            if value is not None
        }
        if not fields:
            raise Invalid("name at least one of title, description, look or cover")
        return _built(ReportDocument, **{**document.model_dump(), **fields})

    return await write_report(context, report_id, edit, actor, "changed the report", base)


async def deleted_report(
    context: ServerContext,
    report_id: uuid.UUID,
    actor: Actor,
    base: int | None,
    for_good: bool,
) -> ReportSummary:
    """Delete a report under its lock, answering it as the listing names it: a base the store
    has moved past raises the conflict, and only a deleted report goes for good, with its log and
    every version."""
    async with context.lock(report_id):
        return await context.reports.delete_report(report_id, actor, base=base, for_good=for_good)


async def restored_report(
    context: ServerContext,
    report_id: uuid.UUID,
    seq: int | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """A report brought back under its lock as its next write: the version seq names, or the
    document a deleted report stood at, answering the write it appended."""
    async with context.lock(report_id):
        record = await context.reports.restore_report(report_id, seq, actor, base=base)
    return ReportWritten[ReportDocument](
        value=record.document, logged=record.log[-1], view_url=report_link(context, report_id)
    )


async def added_source(
    context: ServerContext,
    report_id: uuid.UUID,
    source: SourceRef,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with the source appended, pinned at the hash its system holds now where it names
    none; Invalid for an alias the report holds."""

    async def edit(document: ReportDocument) -> ReportDocument:
        pinned = source
        if source.content_hash is None:
            held = await context.storage.get_product_system(source.product_system_id)
            pinned = source.model_copy(update={"content_hash": state_of(held)})
        return with_source(document, pinned)

    return await write_report(context, report_id, edit, actor, f"added source {source.alias}", base)


async def changed_source(
    context: ServerContext,
    report_id: uuid.UUID,
    alias: str,
    quantity: float | None,
    variant: str | None,
    role: str | None,
    metadata: dict[str, JsonValue] | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with one source's quantity, variant, role or metadata replaced; a None leaves a
    field as it is."""

    async def edit(document: ReportDocument) -> ReportDocument:
        return with_source_changed(document, alias, quantity, variant, role, metadata)

    return await write_report(context, report_id, edit, actor, f"changed source {alias}", base)


async def removed_source(
    context: ServerContext, report_id: uuid.UUID, alias: str, actor: Actor, base: int | None
) -> ReportWritten[ReportDocument]:
    """The report without the source; Invalid while a block names the alias."""

    async def edit(document: ReportDocument) -> ReportDocument:
        return without_source(document, alias)

    return await write_report(context, report_id, edit, actor, f"removed source {alias}", base)


async def rebased_sources(
    context: ServerContext,
    report_id: uuid.UUID,
    alias: str | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with the named source, or every source when alias names none, pinned at the hash
    its product system holds now."""

    async def edit(document: ReportDocument) -> ReportDocument:
        named = [source.alias for source in document.sources] if alias is None else [alias]
        hashes: dict[str, str] = {}
        for name in named:
            held = await context.storage.get_product_system(document.source(name).product_system_id)
            hashes[name] = state_of(held)
        return with_hashes(document, hashes)

    return await write_report(context, report_id, edit, actor, "rebased the sources", base)


async def added_group(
    context: ServerContext,
    report_id: uuid.UUID,
    group_id: str,
    title: str,
    description: str,
    position: int | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with the group placed at the position given, appended where it names none;
    Invalid for a group id the report holds."""

    async def edit(document: ReportDocument) -> ReportDocument:
        group = _built(NamedGroup, id=group_id, title=title, description=description)
        return with_group(document, group, position)

    return await write_report(context, report_id, edit, actor, f"added group {group_id}", base)


async def changed_group(
    context: ServerContext,
    report_id: uuid.UUID,
    group_id: str,
    title: str | None,
    description: str | None,
    position: int | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with one group's title or description replaced, and the group moved to the
    position given; a None leaves a field and its place as they are."""

    async def edit(document: ReportDocument) -> ReportDocument:
        return with_group_changed(document, group_id, title, description, position)

    return await write_report(context, report_id, edit, actor, f"changed group {group_id}", base)


async def removed_group(
    context: ServerContext, report_id: uuid.UUID, group_id: str, actor: Actor, base: int | None
) -> ReportWritten[ReportDocument]:
    """The report without the group and the blocks it held."""

    async def edit(document: ReportDocument) -> ReportDocument:
        without, _ = without_group(document, group_id)
        return without

    return await write_report(context, report_id, edit, actor, f"removed group {group_id}", base)


async def _written_block(
    context: ServerContext, document: ReportDocument, block: ReportBlock
) -> tuple[ReportBlock, NarrativeCheck | None]:
    """The block as the document that holds it answers it: a narrative with the figures it cites
    and the hash of each source it cites pinned, and the check its prose answers; any other block
    as it is, with no check."""
    if not isinstance(block, NarrativeBlock):
        return block, None
    cited = set(cited_aliases(document, block))
    hashes: dict[str, str] = {}
    for source in document.sources:
        if source.alias in cited and source.content_hash is not None:
            hashes[source.alias] = source.content_hash
    return written_narrative(block, await narrative_values(context, document), hashes)


async def placed_block(
    context: ServerContext,
    report_id: uuid.UUID,
    group_id: str,
    block: ReportBlock,
    position: int | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[PlacedBlock]:
    """The block placed in the group at the position given, a narrative one pinned at the figures
    of the document it lands in and answering the check of its prose."""
    landed: ReportBlock = block
    check: NarrativeCheck | None = None

    async def edit(document: ReportDocument) -> ReportDocument:
        nonlocal landed, check
        landed, check = await _written_block(
            context, with_block(document, group_id, block, position), block
        )
        return with_block(document, group_id, landed, position)

    written = await write_report(context, report_id, edit, actor, f"placed block {block.id}", base)
    return ReportWritten[PlacedBlock](
        value=PlacedBlock(group_id=group_id, block=landed, check=check),
        logged=written.logged,
        view_url=written.view_url,
    )


async def replaced_block(
    context: ServerContext,
    report_id: uuid.UUID,
    block: ReportBlock,
    actor: Actor,
    base: int | None,
) -> ReportWritten[PlacedBlock]:
    """The block of its id replaced in place by the one given, a narrative one pinned at the
    figures of the document it lands in and answering the check of its prose."""
    landed: ReportBlock = block
    check: NarrativeCheck | None = None

    async def edit(document: ReportDocument) -> ReportDocument:
        nonlocal landed, check
        landed, check = await _written_block(context, with_block_replaced(document, block), block)
        return with_block_replaced(document, landed)

    written = await write_report(context, report_id, edit, actor, f"changed block {block.id}", base)
    group, _ = written.value.block(block.id)
    return ReportWritten[PlacedBlock](
        value=PlacedBlock(group_id=group.id, block=landed, check=check),
        logged=written.logged,
        view_url=written.view_url,
    )


async def moved_block(
    context: ServerContext,
    report_id: uuid.UUID,
    block_id: str,
    group_id: str,
    position: int | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with the block in the group named, at the position given among the blocks that
    group holds without it; None appends."""

    async def edit(document: ReportDocument) -> ReportDocument:
        return with_block_moved(document, block_id, group_id, position)

    return await write_report(context, report_id, edit, actor, f"moved block {block_id}", base)


async def removed_block(
    context: ServerContext, report_id: uuid.UUID, block_id: str, actor: Actor, base: int | None
) -> ReportWritten[ReportDocument]:
    """The report without the block."""

    async def edit(document: ReportDocument) -> ReportDocument:
        return without_block(document, block_id)

    return await write_report(context, report_id, edit, actor, f"removed block {block_id}", base)


async def report_file(
    context: ServerContext, report_id: uuid.UUID, format: ReportFormat
) -> ReportFile:
    """One export of a stored report: its bytes, the file name and the media type that module names
    it, over the report as the engine hydrates it, a PDF typeset under the brand the context holds
    and no other export reading the brand."""
    held = await context.reports.get_report(report_id)
    hydrated = await hydrate_report(context, held)
    if format != "pdf":
        return render_report(hydrated, format, None)
    brand = await context.brand.get()
    logo = None if brand.logo is None else (await context.brand.logo())[0]
    return render_report(hydrated, format, Letterhead(brand=brand, logo=logo))


async def create_report(
    context: ServerContext, title: str, description: str = ""
) -> ReportWritten[ReportDocument]:
    """Start a report that holds no source and no block."""
    return await created_report(context, title, description, context.acting())


async def update_report(
    context: ServerContext,
    report_id: str,
    title: str | None = None,
    description: str | None = None,
    look: str | None = None,
    cover: ReportCover | None = None,
) -> ReportWritten[ReportDocument]:
    """Change a report's title, its description, its look or its cover, each field it names and
    the rest as they are; a look this server holds not is refused naming the looks it holds."""
    return await updated_report(
        context,
        as_uuid(report_id),
        title=title,
        description=description,
        look=look,
        cover=cover,
        actor=context.acting(),
        base=None,
    )


async def delete_report(
    context: ServerContext, report_id: str, for_good: bool = False
) -> Answer[ReportSummary]:
    """Keep a report deleted, or remove a deleted one for good with for_good; the product systems
    it pins stay as they are."""
    return Answer[ReportSummary](
        value=await deleted_report(context, as_uuid(report_id), context.acting(), None, for_good)
    )


async def restore_report(
    context: ServerContext, report_id: str, seq: int | None = None, base: int | None = None
) -> ReportWritten[ReportDocument]:
    """Bring an earlier version of a report back as its next write, or a deleted report back as
    the document it stood at."""
    return await restored_report(context, as_uuid(report_id), seq, context.acting(), base)


async def create_report_source(
    context: ServerContext,
    report_id: str,
    alias: str,
    product_system_id: str,
    content_hash: str | None = None,
    variant: str | None = None,
    quantity: float = 1.0,
    role: str | None = None,
    metadata: dict[str, JsonValue] | None = None,
) -> ReportWritten[ReportDocument]:
    """Pin a product system into a report under an alias, at the hash the system holds now unless
    one is named."""
    source = _built(
        SourceRef,
        alias=alias,
        product_system_id=as_uuid(product_system_id),
        content_hash=content_hash,
        variant=variant,
        quantity=quantity,
        role=role,
        metadata={} if metadata is None else metadata,
    )
    return await added_source(context, as_uuid(report_id), source, context.acting(), None)


async def update_report_source(
    context: ServerContext,
    report_id: str,
    alias: str,
    quantity: float | None = None,
    variant: str | None = None,
    role: str | None = None,
    metadata: dict[str, JsonValue] | None = None,
) -> ReportWritten[ReportDocument]:
    """Change a source's quantity, variant, role or metadata; an omitted field stays as it is and
    an empty text clears a variant or a role."""
    return await changed_source(
        context,
        as_uuid(report_id),
        alias,
        quantity,
        variant,
        role,
        metadata,
        context.acting(),
        None,
    )


async def delete_report_source(
    context: ServerContext, report_id: str, alias: str
) -> ReportWritten[ReportDocument]:
    """Remove a source from a report; refused while a block of the report names its alias."""
    return await removed_source(context, as_uuid(report_id), alias, context.acting(), None)


async def rebase_report_sources(
    context: ServerContext, report_id: str, alias: str | None = None
) -> ReportWritten[ReportDocument]:
    """Move one source, or every source when no alias is named, onto the hash its product system
    holds now."""
    return await rebased_sources(context, as_uuid(report_id), alias, context.acting(), None)


async def create_report_group(
    context: ServerContext,
    report_id: str,
    group_id: str,
    title: str,
    description: str = "",
    position: int | None = None,
) -> ReportWritten[ReportDocument]:
    """Start a named group of blocks in a report."""
    return await added_group(
        context,
        as_uuid(report_id),
        group_id,
        title,
        description,
        position,
        context.acting(),
        None,
    )


async def update_report_group(
    context: ServerContext,
    report_id: str,
    group_id: str,
    title: str | None = None,
    description: str | None = None,
    position: int | None = None,
) -> ReportWritten[ReportDocument]:
    """Change a group's title or description, or move it to a position."""
    return await changed_group(
        context,
        as_uuid(report_id),
        group_id,
        title,
        description,
        position,
        context.acting(),
        None,
    )


async def delete_report_group(
    context: ServerContext, report_id: str, group_id: str
) -> ReportWritten[ReportDocument]:
    """Remove a group and the blocks it holds."""
    return await removed_group(context, as_uuid(report_id), group_id, context.acting(), None)


async def create_report_block(
    context: ServerContext,
    report_id: str,
    group_id: str,
    block: ReportBlock,
    position: int | None = None,
) -> ReportWritten[PlacedBlock]:
    """Place a block in a group, filling its figures from the sources the report pins."""
    return await placed_block(
        context, as_uuid(report_id), group_id, block, position, context.acting(), None
    )


async def update_report_block(
    context: ServerContext, report_id: str, block: ReportBlock
) -> ReportWritten[PlacedBlock]:
    """Replace a block by one of the same id and kind, in the group that holds it."""
    return await replaced_block(context, as_uuid(report_id), block, context.acting(), None)


async def move_report_block(
    context: ServerContext,
    report_id: str,
    block_id: str,
    group_id: str,
    position: int | None = None,
) -> ReportWritten[ReportDocument]:
    """Move a block into a group, at a position among the blocks that group holds without it."""
    return await moved_block(
        context, as_uuid(report_id), block_id, group_id, position, context.acting(), None
    )


async def delete_report_block(
    context: ServerContext, report_id: str, block_id: str
) -> ReportWritten[ReportDocument]:
    """Remove a block from the group that holds it."""
    return await removed_block(context, as_uuid(report_id), block_id, context.acting(), None)


async def export_report(
    context: ServerContext,
    report_id: str,
    path: str,
    format: ReportFormat,
    replace: bool = False,
) -> Answer[WrittenReport]:
    """Write a report as PDF, XLSX or JSON at the path given, and answer where it landed and the
    seq it was read at."""
    refuse_host(context, "export_report", instead=DOWNLOAD_REPORT)
    destination = output_file(path, replace=replace)
    ident = as_uuid(report_id)
    held = await context.reports.get_report(ident)
    exported = await report_file(context, ident, format)
    await asyncio.to_thread(write_whole, destination, exported.content)
    return Answer[WrittenReport](
        value=WrittenReport(path=str(destination), format=format, seq=held.seq)
    )


def register(server: FastMCP) -> None:
    """Register the twenty report tools, in roster order."""
    server.tool(
        name="list_reports",
        annotations=READ,
        description=(
            "Every held report, the one updated last first, with its title, the sources it pins "
            "and the groups and blocks it holds, and the alias of every source whose product "
            "system moved past the hash it pins; with deleted, the reports delete_report keeps "
            "deleted. get_report answers one whole, with its log of every write and a version "
            "by seq."
        ),
    )(boundary(bound(list_reports)))
    server.tool(
        name="get_report",
        annotations=READ,
        tags={COMPUTE},
        description=(
            "One report with every figure the engine computes for its sources at their pinned "
            "hashes: each source's state, each table's rows and the state it was read in, and "
            "each narrative's rendered prose beside the figures it cites. Its log names every "
            "write, seq reads that version alone, and a deleted report is a miss until "
            "restore_report brings it back."
        ),
        app=panel("report"),
    )(boundary(bound(get_report)))
    server.tool(
        name="check_report",
        annotations=READ,
        tags={COMPUTE},
        description=(
            "What checking a report found: each source's state, each narrative's staleness and "
            "the points it leaves open, and each compliance gate's findings and notices; passed "
            "is false while a gate fails."
        ),
    )(boundary(bound(check_report)))
    server.tool(
        name="compare_product_systems",
        annotations=READ,
        tags={COMPUTE},
        description=(
            "Score several product systems over several impact methods in one table, a row per "
            "source and a column per method, each source read at the hash it pins or at its "
            "current one where it names none. Two sources of one alias are refused."
        ),
        app=panel("comparison"),
    )(boundary(bound(compare_product_systems)))
    server.tool(
        name="create_report",
        annotations=WRITE,
        description=(
            "Start a report with a title and a description; it pins no product system and holds "
            "no block until create_report_source and create_report_group add them."
        ),
    )(boundary(bound(create_report)))
    server.tool(
        name="update_report",
        annotations=WRITE,
        description=(
            "Change a report's title, its description or both; a field the call leaves out keeps "
            "what the report holds, and a call that names neither is refused."
        ),
    )(boundary(bound(update_report)))
    server.tool(
        name="delete_report",
        annotations=DELETE,
        description=(
            "Delete a report: it is kept as deleted, list_reports with deleted lists it and "
            "restore_report brings it back. A deleted report is refused unless the call passes "
            "for_good, which removes it, its log and every version for good. The product systems "
            "it pins stay as they are."
        ),
    )(boundary(bound(delete_report)))
    server.tool(
        name="restore_report",
        annotations=WRITE,
        description=(
            "Bring back an earlier version of a report as its next write: the version seq names, "
            "or, for a report delete_report deleted, the report as it stood; a deleted report "
            "comes back at either. get_report's log names every version and get_report with seq "
            "reads one. With base, the seq a caller's own last write answered, the restore is "
            "refused once another write stands after it."
        ),
    )(boundary(bound(restore_report)))
    server.tool(
        name="create_report_source",
        annotations=WRITE,
        description=(
            "Pin a product system into a report under an alias: at content_hash, or at the hash "
            "the system holds now where none is named, read as its variant, scaled by quantity, "
            "with a role and metadata of the caller's own. An alias the report holds is refused."
        ),
    )(boundary(bound(create_report_source)))
    server.tool(
        name="update_report_source",
        annotations=WRITE,
        description=(
            "Change a source's quantity, variant, role or metadata: a field the call leaves out "
            "stays as it is, and an empty text clears a variant or a role."
        ),
    )(boundary(bound(update_report_source)))
    server.tool(
        name="delete_report_source",
        annotations=DELETE,
        description=(
            "Remove a source from a report, refused while a block names its alias; change or "
            "remove those blocks first."
        ),
    )(boundary(bound(delete_report_source)))
    server.tool(
        name="rebase_report_sources",
        annotations=WRITE,
        description=(
            "Move a source, or every source when no alias is named, onto the content hash its "
            "product system holds now, so a report follows a system that changed under it."
        ),
    )(boundary(bound(rebase_report_sources)))
    server.tool(
        name="create_report_group",
        annotations=WRITE,
        description=(
            "Start a named group of blocks in a report: its title, its description, and the "
            "position it stands at among the groups, which the report numbers as sections."
        ),
    )(boundary(bound(create_report_group)))
    server.tool(
        name="update_report_group",
        annotations=WRITE,
        description=(
            "Change a group's title or description, or move it to a position among the groups; a "
            "field and a position the call leaves out stay as they are."
        ),
    )(boundary(bound(update_report_group)))
    server.tool(
        name="delete_report_group",
        annotations=DELETE,
        description=(
            "Remove a group and the blocks it holds. The report's sources stay pinned and its "
            "other groups keep their order."
        ),
    )(boundary(bound(delete_report_group)))
    server.tool(
        name="create_report_block",
        annotations=WRITE,
        description=(
            "Place a block in a group at a position, appended where the call names none. No "
            "block takes a number: the engine fills each from the sources the report pins, and a "
            "narrative block is checked against the figures it cites and pins them."
        ),
    )(boundary(bound(create_report_block)))
    server.tool(
        name="update_report_block",
        annotations=WRITE,
        description=(
            "Replace a block by one of the same id and kind, in the group that holds it; a "
            "narrative block is checked against the figures it cites and pins them again."
        ),
    )(boundary(bound(update_report_block)))
    server.tool(
        name="move_report_block",
        annotations=WRITE,
        description=(
            "Move a block into a group, at the position given among the blocks that group holds "
            "without it; a position the call names none appends it."
        ),
    )(boundary(bound(move_report_block)))
    server.tool(
        name="delete_report_block",
        annotations=DELETE,
        description=(
            "Remove a block from the group that holds it. The report's sources stay pinned."
        ),
    )(boundary(bound(delete_report_block)))
    server.tool(
        name="export_report",
        annotations=OVERWRITE,
        tags={FILES},
        description=(
            "Write a report as a PDF typeset in the look it names under the organisation's brand, "
            "an XLSX workbook or JSON at the path given, named by the report's title and the seq "
            "it was read at. A file already there is refused unless replace is passed."
        ),
    )(boundary(bound(export_report)))
