"""The report tools: the reports a store holds, one hydrated report, its check, a comparison of
product systems under several methods, and the writes a tool and a page route share."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import TypeVar

from fastmcp import FastMCP
from pydantic import BaseModel, JsonValue, ValidationError

from ecosemantic.compute.boundary import Holding, holding, pinning_refusal
from ecosemantic.compute.edits import invalid
from ecosemantic.compute.links import held_version, reachable
from ecosemantic.compute.narrative import (
    PROSE_RULE,
    cited_aliases,
    source_pins,
    written_narrative,
)
from ecosemantic.compute.report_edits import (
    image_block,
    with_block,
    with_block_moved,
    with_block_replaced,
    with_group,
    with_group_changed,
    with_hashes,
    with_image,
    with_source,
    with_source_changed,
    with_title_pins,
    without_block,
    without_group,
    without_source,
)
from ecosemantic.compute.reports import (
    Comparison,
    Held,
    NarrativeCheck,
    ReportCheck,
)
from ecosemantic.compute.titles import cites, pins_of
from ecosemantic.errors import Invalid
from ecosemantic.files import write_whole
from ecosemantic.mcp.calculation import unit_hint
from ecosemantic.mcp.calls import reading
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
    joined,
)
from ecosemantic.mcp.host import DOWNLOAD_REPORT, output_file, refuse_host
from ecosemantic.mcp.hydration import comparison, hydrate_report, narrative_values
from ecosemantic.mcp.panels import panel
from ecosemantic.model.entities import Actor, state_of
from ecosemantic.ports.images import report_image
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    GroupPlace,
    Language,
    ListedReport,
    NamedGroup,
    NarrativeBlock,
    PinnedSource,
    ReportBlock,
    ReportCover,
    ReportDocument,
    ReportedSeparately,
    ReportFormat,
    ReportSummary,
    SourceRef,
    StoredReport,
    TakenTemplate,
    moved_aliases,
    moved_report,
    twice,
)
from ecosemantic.ports.templates import taken, template_is_retired
from ecosemantic.tables.looks import held_looks, no_look
from ecosemantic.tables.report_export import ReportFile, render_report
from ecosemantic.tables.typeset import Letterhead, image_decodes

M = TypeVar("M", bound=BaseModel)


def _built(model: type[M], **fields: object) -> M:
    """The model these fields make, its refusal answered as the typed error a tool renders."""
    try:
        return model.model_validate(fields)
    except ValidationError as error:
        raise invalid(error) from error


async def source_holding(
    context: ServerContext, product_system_id: uuid.UUID, content_hash: str
) -> Holding | None:
    """What the version at this hash and its links hold, and None where the version or a link
    cannot be read."""
    version = await held_version(context.storage, product_system_id, content_hash)
    if version is None:
        return None
    reach = await reachable(version, context.storage)
    if reach.missing is not None or reach.refused is not None:
        return None
    return holding(version, reach.linked)


async def _checked_pin(context: ServerContext, source: SourceRef) -> None:
    """Refuse a source whose pinned version cannot hold its reported choices, naming a stage the
    model holds not, a label naming a counted stage, or an undecided choice the model needs."""
    if source.content_hash is None:
        return
    version = await held_version(context.storage, source.product_system_id, source.content_hash)
    if version is None:
        return
    shown = await source_holding(context, source.product_system_id, source.content_hash)
    if shown is None:
        return
    refusal = pinning_refusal(shown, source.reported_separately, version.name)
    if refusal is not None:
        raise Invalid(refusal)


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
    value, reads = await comparison(context, sources, method_ids)
    reading(*reads)
    told = {source.alias for source in sources if "quantity" in source.model_fields_set}
    untold = {one.label for one in value.sources if one.alias not in told}
    units = {read.label: unit_hint(read.base, "quantity") for read in reads if read.label in untold}
    return Answer[Comparison](
        value=value,
        hint=joined(*[f"{label}: {hint}" for label, hint in units.items() if hint is not None]),
    )


@asynccontextmanager
async def held_report_at(
    context: ServerContext, report_id: uuid.UUID, base: int | None
) -> AsyncIterator[StoredReport]:
    """The report as the store holds it under its lock, a base the store moved past refused with
    the report's conflict."""
    async with context.lock(report_id):
        held = await context.reports.get_report(report_id)
        if base is not None and base != held.seq:
            raise moved_report(report_id)
        yield held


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
    async with held_report_at(context, report_id, base) as held:
        document = await edit(held.document)
        entry = await context.reports.put_report(document, actor, message, base=held.seq)
    return ReportWritten[ReportDocument](
        value=document, logged=entry, view_url=report_link(context, document.id)
    )


async def _template_taken(
    context: ServerContext, template_id: str
) -> tuple[TakenTemplate, Language]:
    """The last revision of a held template a report takes, and the language it states."""
    record = await context.templates.get(as_uuid(template_id))
    if record.retired:
        raise template_is_retired(record)
    return taken(record), record.document.language


async def created_report(
    context: ServerContext,
    title: str,
    description: str,
    language: Language | None,
    actor: Actor,
    template: str | None = None,
) -> ReportWritten[ReportDocument]:
    """A report with a fresh id, its title, description, language and template as given, the
    language stated, or the template's, or en, as its first log entry."""
    chosen: TakenTemplate | None = None
    template_language: Language | None = None
    if template:
        chosen, template_language = await _template_taken(context, template)
    document = _built(
        ReportDocument,
        id=uuid.uuid4(),
        title=title,
        description=description,
        language=language or template_language or "en",
        template=chosen,
    )
    message = (
        "created the report"
        if chosen is None
        else f"created the report from the template {chosen.name}"
    )
    entry = await context.reports.put_report(document, actor, message, base=None)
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
    language: Language | None,
    settings: LookSettings | None,
    actor: Actor,
    base: int | None,
    template: str | None = None,
) -> ReportWritten[ReportDocument]:
    """The report with its title, its description, its look, its cover, its language, its
    settings or its template replaced, a cover or settings given replacing the one it holds
    whole, an empty look clearing its own, a template clearing its own look and settings but for
    those the call states, and an empty template taking it off; no_look where it names a look
    this server holds not, and Invalid where it names none of the seven."""
    if look and look not in held_looks():
        raise no_look(look)
    chosen: TakenTemplate | None = None
    message = "changed the report"
    if template:
        chosen, _ = await _template_taken(context, template)
        message = f"took the template {chosen.name}, revision {chosen.revision}"
    elif template == "":
        message = "took the template off"

    async def edit(document: ReportDocument) -> ReportDocument:
        fields: dict[str, object] = {
            name: value
            for name, value in (
                ("title", title),
                ("description", description),
                ("cover", cover),
                ("language", language),
                ("settings", settings),
            )
            if value is not None
        }
        if look is not None:
            fields["look"] = look or None
        if template is not None:
            if chosen is None:
                fields["template"] = None
            else:
                fields["template"] = chosen
                if look is None:
                    fields["look"] = None
                if settings is None:
                    fields["settings"] = LookSettings()
        if not fields:
            raise Invalid(
                "name at least one of title, description, look, cover, language, settings or "
                "template"
            )
        return _built(ReportDocument, **{**document.model_dump(), **fields})

    return await write_report(context, report_id, edit, actor, message, base)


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
        await _checked_pin(context, pinned)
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
    label: str | None,
    reported_separately: ReportedSeparately | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with one source's quantity, variant, role, metadata, label or reported choice
    replaced; a None leaves a field as it is."""

    async def edit(document: ReportDocument) -> ReportDocument:
        changed = with_source_changed(
            document, alias, quantity, variant, role, metadata, label, reported_separately
        )
        await _checked_pin(context, changed.source(alias))
        return changed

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
    group: NamedGroup,
    position: int | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with the group placed at the position given, an opening at 0 where the position
    names none and appended otherwise, holding the blocks and the place the group states; Invalid
    for a group id the report holds, for a place the report refuses and for a block id the report
    holds. Its narratives and titles are checked and pinned as a block's write does."""

    async def edit(document: ReportDocument) -> ReportDocument:
        placed = with_group(document, group, position)
        written, _ = await written_blocks(context, placed, group.blocks)
        return written

    return await write_report(context, report_id, edit, actor, f"added group {group.id}", base)


async def changed_group(
    context: ServerContext,
    report_id: uuid.UUID,
    group_id: str,
    title: str | None,
    description: str | None,
    position: int | None,
    place: GroupPlace | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with one group's title, description or place replaced, and the group moved to
    the position given; a None leaves a field, the group's place and its position as they are."""

    async def edit(document: ReportDocument) -> ReportDocument:
        return with_group_changed(document, group_id, title, description, position, place)

    return await write_report(context, report_id, edit, actor, f"changed group {group_id}", base)


async def removed_group(
    context: ServerContext, report_id: uuid.UUID, group_id: str, actor: Actor, base: int | None
) -> ReportWritten[ReportDocument]:
    """The report without the group and the blocks it held."""

    async def edit(document: ReportDocument) -> ReportDocument:
        without, _ = without_group(document, group_id)
        return without

    return await write_report(context, report_id, edit, actor, f"removed group {group_id}", base)


def _cited_sources(
    document: ReportDocument, aliases: list[str]
) -> tuple[dict[str, str], dict[str, PinnedSource]]:
    """The content hash and the pinned settings of each source under one of these aliases."""
    cited = set(aliases)
    pins = source_pins(document)
    hashes: dict[str, str] = {}
    sources: dict[str, PinnedSource] = {}
    for source in document.sources:
        if source.alias in cited and source.content_hash is not None:
            hashes[source.alias] = source.content_hash
            sources[source.alias] = pins[source.alias]
    return hashes, sources


async def written_blocks(
    context: ServerContext,
    document: ReportDocument,
    blocks: Sequence[ReportBlock],
    values: Mapping[str, Held] | None = None,
) -> tuple[ReportDocument, dict[str, NarrativeCheck]]:
    """The document with each narrative among these blocks pinned and checked, each title pinned
    where it cites and its pins cleared where it does not, and the check of each narrative by its
    id; values handed are read as given, and read when a block needs them where none are."""
    needs = any(
        (isinstance(block, NarrativeBlock) and bool(block.body)) or cites(block.title)
        for block in blocks
    )
    if values is None:
        values = await narrative_values(context, document) if needs else {}
    written = document
    checks: dict[str, NarrativeCheck] = {}
    for block in blocks:
        landed: ReportBlock = block
        if isinstance(block, NarrativeBlock):
            hashes, sources = _cited_sources(document, cited_aliases(document, block.body))
            landed, check = written_narrative(block, values, hashes, sources)
            checks[block.id] = check
        pins = (
            pins_of(
                block.title,
                values,
                *_cited_sources(document, cited_aliases(document, block.title)),
                document.language,
            )
            if cites(block.title)
            else None
        )
        written = with_title_pins(with_block_replaced(written, landed), block.id, pins)
    return written, checks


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
        placed = with_block(document, group_id, block, position)
        written, checks = await written_blocks(context, placed, [block])
        _, landed = written.block(block.id)
        check = checks.get(block.id)
        return written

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
        replaced = with_block_replaced(document, block)
        written, checks = await written_blocks(context, replaced, [block])
        _, landed = written.block(block.id)
        check = checks.get(block.id)
        return written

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


async def placed_image(
    context: ServerContext,
    report_id: uuid.UUID,
    block_id: str,
    content: bytes,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportDocument]:
    """The report with the image of this block put beside it and recorded: the base checked, the
    block that holds it checked, the image read against the limits and then decoded off the event
    loop, the bytes kept under their SHA-256, and the write that names the image logged."""

    async def put(document: ReportDocument) -> ReportDocument:
        """The document with this image recorded, its bytes kept once it has been read."""
        image_block(document, block_id)
        await asyncio.to_thread(image_decodes, content, report_image(content).kind)
        return with_image(document, block_id, await context.reports.put_image(report_id, content))

    return await write_report(
        context, report_id, put, actor, f"set the image of block {block_id}", base
    )


async def _exported(context: ServerContext, held: StoredReport, format: ReportFormat) -> ReportFile:
    """One export of a held record: its bytes, the file name and the media type that module names
    it, over the report as the engine hydrates it, a PDF typeset under the brand the context holds
    and the bytes of every image the report holds, and no other export reading either."""
    hydrated = await hydrate_report(context, held)
    if format != "pdf":
        return render_report(hydrated, format, None, {})
    brand = await context.brand.get()
    logo = None if brand.logo is None else (await context.brand.logo())[0]
    images = {
        block_id: await context.reports.image(held.document.id, image.sha256)
        for block_id, image in held.document.images.items()
    }
    return render_report(hydrated, format, Letterhead(brand=brand, logo=logo), images)


async def report_file(
    context: ServerContext, report_id: uuid.UUID, format: ReportFormat
) -> ReportFile:
    """One export of a stored report, read at its last write."""
    held = await context.reports.get_report(report_id)
    return await _exported(context, held, format)


async def previewed_report(
    context: ServerContext, report_id: uuid.UUID, look: str, settings: LookSettings
) -> ReportFile:
    """The PDF of a held report as if it took this look and these settings and no template,
    writing nothing; no_look for a look this server holds not."""
    if look not in held_looks():
        raise no_look(look)
    held = await context.reports.get_report(report_id)
    document = held.document.model_copy(
        update={"look": look, "settings": settings, "template": None}
    )
    return await _exported(
        context,
        StoredReport(document=document, log=held.log, deleted=held.deleted),
        "pdf",
    )


async def create_report(
    context: ServerContext,
    title: str,
    description: str = "",
    language: Language | None = None,
    template: str | None = None,
) -> ReportWritten[ReportDocument]:
    """Start a report in its language, or the template's, or en, that holds no source and no
    block."""
    return await created_report(
        context,
        title,
        description,
        language,
        context.acting(),
        template=template,
    )


async def update_report(
    context: ServerContext,
    report_id: str,
    title: str | None = None,
    description: str | None = None,
    look: str | None = None,
    cover: ReportCover | None = None,
    language: Language | None = None,
    settings: LookSettings | None = None,
    template: str | None = None,
) -> ReportWritten[ReportDocument]:
    """Change a report's title, its description, its look, its cover, its language, its settings
    or its template, each field it names and the rest as they are; a look this server holds not
    is refused naming the looks it holds, an empty look clears the report's own, and an empty
    template takes it off."""
    return await updated_report(
        context,
        as_uuid(report_id),
        title=title,
        description=description,
        look=look,
        cover=cover,
        language=language,
        settings=settings,
        actor=context.acting(),
        base=None,
        template=template,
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
    label: str = "",
    reported_separately: ReportedSeparately | None = None,
) -> ReportWritten[ReportDocument]:
    """Pin a product system into a report under an alias, at the hash the system holds now unless
    one is named, under its label and reported choice."""
    source = _built(
        SourceRef,
        alias=alias,
        product_system_id=as_uuid(product_system_id),
        content_hash=content_hash,
        variant=variant,
        quantity=quantity,
        role=role,
        metadata={} if metadata is None else metadata,
        label=label,
        reported_separately=reported_separately,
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
    label: str | None = None,
    reported_separately: ReportedSeparately | None = None,
) -> ReportWritten[ReportDocument]:
    """Change a source's quantity, variant, role, metadata, label or reported choice; an omitted
    field stays as it is and an empty text clears a variant, a role or a label."""
    return await changed_source(
        context,
        as_uuid(report_id),
        alias,
        quantity,
        variant,
        role,
        metadata,
        label,
        reported_separately,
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
    place: GroupPlace = "section",
) -> ReportWritten[ReportDocument]:
    """Start a named group of blocks in a report, as a section the report numbers or as its
    opening, which stands first and takes no number."""
    return await added_group(
        context,
        as_uuid(report_id),
        _built(
            NamedGroup,
            id=group_id,
            title=title,
            description=description,
            place=place,
            blocks=[],
        ),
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
    place: GroupPlace | None = None,
) -> ReportWritten[ReportDocument]:
    """Change a group's title, description or place, or move it to a position."""
    return await changed_group(
        context,
        as_uuid(report_id),
        group_id,
        title,
        description,
        position,
        place,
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
            "restore_report brings it back. A product_image block answers awaiting while no "
            "image is held for it: the person uploads the bytes on the report's page. Its check "
            "names each source's stages counted and reported separately in boundaries and each "
            "point left open in open."
        ),
        app=panel("report"),
    )(boundary(bound(get_report)))
    server.tool(
        name="check_report",
        annotations=READ,
        tags={COMPUTE},
        description=(
            "What checking a report found: each source's state, the stages and avoided products "
            "its reported_separately counts and separates, each narrative's staleness and the "
            "points it leaves open, and each compliance gate's findings and notices; passed is "
            "false while a gate fails or a block draws nothing; incomplete names each such "
            "block, its causes and the engine's reason. boundaries names each source's stages "
            "counted and reported separately, whether anybody decided, and the amounts below zero "
            "its blocks count, and open names each point left open, with the alias, the block_id "
            "where it names a block, and its text, none of which fails the report."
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
            "Start a report with a title and a description, in the language the report prints "
            "in, en or es; it pins no product system and holds no block until "
            "create_report_source and create_report_group add them. template, an id "
            "list_report_templates answers, gives the report that template's look, settings and "
            "language; add_template_sections then fills its sections."
        ),
    )(boundary(bound(create_report)))
    server.tool(
        name="update_report",
        annotations=WRITE,
        description=(
            "Change a report's title, its description, its look, its cover or its language, the "
            "language the report prints in, en or es, or its settings; a field the call leaves "
            "out keeps what the report holds. A cover replaces the whole cover, emptying each of "
            "its fields it leaves out; settings states how the look draws, text_size, margins, "
            "spacing, paper, primary, accent, contents, section_page and appendix, each left out "
            "drawing as the look does, and replaces the whole settings; an empty look clears the "
            "report's own. template takes the last revision of a template, clearing the report's "
            "own look and settings, and an empty one takes it off. A look this server does not "
            "hold is refused, naming the looks it holds; and a call that names none of the seven "
            "is refused."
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
            "the system holds now where none is named, read as its variant and scaled by "
            "quantity, with a role, metadata and a label, the name every table of the report "
            "gives this source. reported_separately says what it reports separately beside the "
            "total: avoided_products, true or false, the stages that stand beside it, and label, "
            "the author's name for the avoided products where a standard gives one. A model "
            "holding avoided products or stating stages, through its links too, is pinned once "
            "both are said: counted, avoided products lower the total. A result per another unit "
            "is another product system that takes the first by a conversion. An alias the report "
            "holds is refused."
        ),
    )(boundary(bound(create_report_source)))
    server.tool(
        name="update_report_source",
        annotations=WRITE,
        description=(
            "Change a source's quantity, variant, role, metadata or label, the name every table "
            "of the report gives this source: a field the call leaves out stays as it is, and an "
            "empty text clears a variant, a role or a label. reported_separately replaces what "
            "it reports separately beside the total, holding avoided_products, stages and label "
            "as the source states them; a model holding avoided products or stating stages, "
            "through its links too, is refused until both are said."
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
            "Start a named group of blocks in a report: its title, its description, the place it "
            "takes, a section the report numbers or the opening that stands first on page 1 and "
            "takes no number, and the position it stands at among the groups. A report holds one "
            "opening, and a group placed above it is refused."
        ),
    )(boundary(bound(create_report_group)))
    server.tool(
        name="update_report_group",
        annotations=WRITE,
        description=(
            "Change a group's title, its description or its place, a section the report numbers "
            "or the opening that stands first and takes no number, or move it to a position among "
            "the groups; a field, a place and a position the call leaves out stay as they are. A "
            "second opening and an opening moved off the first place are refused."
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
            "block takes a number: the engine fills each from the sources the report pins and "
            "what each reports separately, and a narrative block is checked against the figures "
            "it cites and pins them. A narrative may hold a prompt in place of its body, what is "
            "still to be written: the report is a draft until a body takes its place. A block's "
            "title may cite figures as prose does. A key_result "
            "block states one source's score per the quantity its metadata or its demand names. A "
            "product_image block holds the words a reader hears and a credit; the person uploads "
            "its image on the report's page. A sensitivity block draws intervals or a run's draws "
            "in bins. " + PROSE_RULE
        ),
    )(boundary(bound(create_report_block)))
    server.tool(
        name="update_report_block",
        annotations=WRITE,
        description=(
            "Replace a block by one of the same id and kind, in the group that holds it; a "
            "narrative block is checked against the figures it cites and pins them again. A "
            "narrative may hold a prompt in place of its body, what is still to be written: the "
            "report is a draft until a body takes its place. A "
            "block's title may cite figures as prose does. "
            "A key_result block states one source's score per the quantity its metadata or its "
            "demand names. A product_image block holds the words a reader hears and a credit, and "
            "the person uploads the image it shows on the report's page. A sensitivity block "
            "draws its intervals, or a Monte Carlo run's draws in bins. " + PROSE_RULE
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
