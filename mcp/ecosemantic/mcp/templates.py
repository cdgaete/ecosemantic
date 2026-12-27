"""The report template tools: templates found, read and written, and the words of their methods."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping

from fastmcp import FastMCP
from pydantic import ValidationError

from ecosemantic.compute.edits import invalid
from ecosemantic.compute.headline import method_line
from ecosemantic.compute.links import held_version
from ecosemantic.compute.narrative import verify_narrative
from ecosemantic.compute.outline import (
    OutlineFilled,
    PlacedEntry,
    WaitingEntry,
    base_of,
    checked_outline,
    filling_of,
    named_methods,
    outline_of,
    with_outline,
)
from ecosemantic.compute.report_edits import without_block, without_group
from ecosemantic.compute.reports import Held
from ecosemantic.errors import Invalid
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import READ, WRITE
from ecosemantic.mcp.envelopes import (
    Answer,
    ReportWritten,
    TemplateSections,
    as_uuid,
    bound,
    boundary,
)
from ecosemantic.mcp.hydration import fitting_run, hydrate_source, narrative_values
from ecosemantic.mcp.reports import held_report_at, report_link, written_blocks
from ecosemantic.model.entities import Actor, Method
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    DEFAULT_LOOK,
    Language,
    NarrativeBlock,
    ReportDocument,
    SourceRef,
    TakenTemplate,
    next_entry,
    twice,
)
from ecosemantic.ports.templates import (
    BASE,
    CASE,
    MonteCarloEntry,
    Outline,
    ReportTemplate,
    StoredTemplate,
    TemplateSummary,
    moved_template,
    template_is_retired,
)
from ecosemantic.tables.looks import held_looks, no_look

_LANGUAGE_NAMES: dict[Language, str] = {"en": "English", "es": "Spanish"}


def template_link(context: ServerContext, template_id: uuid.UUID) -> str | None:
    """The page of one report template, keeping the token the announced URL carries."""
    return context.page_at(f"/templates/{template_id}")


def _template(**fields: object) -> ReportTemplate:
    """The template these fields make, its refusal answered as the typed error a tool renders."""
    try:
        return ReportTemplate.model_validate(fields)
    except ValidationError as error:
        raise invalid(error) from error


def _without_missing_appendix(settings: LookSettings, outline: Outline) -> LookSettings:
    """The settings with an appendix naming no group of the outline left out."""
    if settings.appendix is None or any(group.id == settings.appendix for group in outline.groups):
        return settings
    return settings.model_copy(update={"appendix": None})


async def _source_database(context: ServerContext, source: SourceRef) -> str:
    """The database one source's pinned version stands on."""
    if source.content_hash is None:
        raise Invalid(f"source {source.alias} pins no content hash")
    version = await held_version(context.storage, source.product_system_id, source.content_hash)
    if version is None:
        raise Invalid(f"source {source.alias} pins a version the store holds not")
    return version.database.name


async def _report_methods(context: ServerContext, document: ReportDocument) -> dict[str, Method]:
    """Every method the database of each source holds, by id, without calculating a score."""
    databases: list[str] = []
    for source in document.sources:
        database = await _source_database(context, source)
        if database not in databases:
            databases.append(database)
    methods: dict[str, Method] = {}
    for database in databases:
        for method in await context.inventory.list_methods(database):
            methods[method.id] = method
    return methods


async def _method_words(
    context: ServerContext, document: ReportDocument, standing: Collection[str]
) -> dict[str, str]:
    """The line of each method the report's blocks and standing bodies name, refused where no
    database holds it, naming the method and the block."""
    available = await _report_methods(context, document)
    words: dict[str, str] = {}
    for method_id, block_id in named_methods(document, standing).items():
        method = available.get(method_id)
        if method is None:
            raise Invalid(f"block {block_id} names method {method_id}, which no database holds")
        words[method_id] = method_line(method)
    return words


async def updated_template(
    context: ServerContext,
    template_id: uuid.UUID,
    name: str | None,
    description: str | None,
    language: Language | None,
    look: str | None,
    settings: LookSettings | None,
    outline: Outline | None,
    retired: bool | None,
    actor: Actor,
    base: int | None,
) -> ReportWritten[ReportTemplate]:
    """Change a held report template under its lock, each field named and the rest as they are."""
    async with context.lock(template_id):
        held = await context.templates.get(template_id)
        if base is not None and base != held.seq:
            raise moved_template(template_id)
        if held.retired and retired is not False:
            raise template_is_retired(held)
        names = (
            ("name", name),
            ("description", description),
            ("language", language),
            ("look", look),
            ("settings", settings),
            ("outline", outline),
        )
        if retired is None and all(value is None for _, value in names):
            raise Invalid(
                "name at least one of name, description, language, look, settings, outline or "
                "retired"
            )
        current = held.document
        final_outline = current.outline if outline is None else outline
        final_look = current.look if look is None else look
        if final_look not in held_looks():
            raise no_look(final_look)
        final_outline = checked_outline(final_outline)
        final_settings = current.settings if settings is None else settings
        document = _template(
            id=current.id,
            name=current.name if name is None else name,
            description=current.description if description is None else description,
            language=current.language if language is None else language,
            look=final_look,
            settings=final_settings,
            outline=final_outline,
        )
        message = "changed the template"
        if retired is True:
            message = "retired the template"
        elif retired is False and held.retired:
            message = "brought the template back"
        entry = next_entry(held.log, actor, message)
        record = StoredTemplate(
            document=document,
            log=[*held.log, entry],
            retired=held.retired if retired is None else retired,
        )
        await context.templates.commit(record, base=held.seq)
    return ReportWritten[ReportTemplate](
        value=document, logged=entry, view_url=template_link(context, document.id)
    )


async def _taken_outline(
    context: ServerContext, document: ReportDocument, method_ids: list[str]
) -> tuple[TakenTemplate, Outline]:
    """The outline of the template revision the report holds, refused where the report or the
    methods cannot take it."""
    taken = document.template
    if taken is None:
        raise Invalid(f"report {document.id} has no template; update_report takes one")
    revision = await context.templates.revision(taken.id, taken.revision)
    outline = revision.outline
    if document.language != revision.language:
        raise Invalid(
            f"report {document.id} is in {_LANGUAGE_NAMES[document.language]} and the "
            f"template {taken.name} in {_LANGUAGE_NAMES[revision.language]}; its sections are "
            "written in its language"
        )
    if len(method_ids) > len(outline.methods):
        raise Invalid(
            f"the outline takes {len(outline.methods)} methods and {len(method_ids)} are given"
        )
    repeated = twice(method_ids)
    if repeated is not None:
        raise Invalid(f"method {repeated} is given twice")
    base_alias = base_of(document)
    if base_alias is not None and method_ids:
        database = await _source_database(context, document.source(base_alias))
        held_methods = {method.id for method in await context.inventory.list_methods(database)}
        for method_id in method_ids:
            if method_id not in held_methods:
                raise Invalid(f"the database of {base_alias} holds no method {method_id}")
    return taken, outline


async def _runs_for(
    context: ServerContext, document: ReportDocument, outline: Outline
) -> dict[str, uuid.UUID]:
    """The newest finished run that fits for each source still-awaited Monte Carlo entries read."""
    base_alias = base_of(document)
    cases = [source.alias for source in document.sources if source.alias != base_alias]
    existing = {block.id for block in document.blocks()}
    aliases: list[str] = []
    for group in outline.groups:
        for entry in group.entries:
            if not isinstance(entry, MonteCarloEntry) or entry.id in existing:
                continue
            if entry.alias == BASE and base_alias is not None:
                alias = base_alias
            elif entry.alias == CASE and len(cases) == 1:
                alias = cases[0]
            else:
                continue
            if alias not in aliases:
                aliases.append(alias)
    runs: dict[str, uuid.UUID] = {}
    for alias in aliases:
        source = document.source(alias)
        hydrated = await hydrate_source(
            context, source, source.label or source.alias, document.language
        )
        run_id = await fitting_run(context, hydrated)
        if run_id is not None:
            runs[alias] = run_id
    return runs


async def _prose_settled(
    context: ServerContext, before: ReportDocument, filled: OutlineFilled
) -> tuple[OutlineFilled, Mapping[str, Held] | None]:
    """The outline filled with the prose that waits taken out again, and the values read where
    prose was placed."""
    placed = list(filled.placed)
    waiting = list(filled.waiting)
    document = filled.document
    prose: list[tuple[PlacedEntry, NarrativeBlock]] = []
    for entry in placed:
        block = document.block(entry.block_id)[1]
        if isinstance(block, NarrativeBlock) and block.body:
            prose.append((entry, block))
    values: Mapping[str, Held] | None = None
    removed: set[str] = set()
    if prose:
        values = await narrative_values(context, document)
        for entry, block in prose:
            check = verify_narrative(block, values, {}, {})
            if not check.missing:
                continue
            document = without_block(document, block.id)
            removed.add(entry.block_id)
            waiting.append(
                WaitingEntry(
                    group_id=entry.group_id,
                    block_id=block.id,
                    title=block.title,
                    waits_for=[f"the figure {line}" for line in check.missing],
                )
            )
    if removed:
        placed = [entry for entry in placed if entry.block_id not in removed]
        original = {group.id for group in before.groups}
        for group in list(document.groups):
            if group.id not in original and not group.blocks:
                document, _ = without_group(document, group.id)
    return OutlineFilled(document=document, placed=placed, waiting=waiting), values


async def added_sections(
    context: ServerContext,
    report_id: uuid.UUID,
    method_ids: list[str],
    actor: Actor,
    base: int | None,
) -> Answer[TemplateSections]:
    """The report's template sections added under its lock, the blocks placed and those waiting,
    writing nothing where nothing was placed."""
    async with held_report_at(context, report_id, base) as held:
        document = held.document
        taken, outline = await _taken_outline(context, document, method_ids)
        runs = await _runs_for(context, document, outline)
        filled = with_outline(document, outline, filling_of(document, method_ids, runs))
        settled, values = await _prose_settled(context, document, filled)
        order = {
            (group.id, entry.id): index
            for index, (group, entry) in enumerate(
                (group, entry) for group in outline.groups for entry in group.entries
            )
        }
        placed = sorted(settled.placed, key=lambda entry: order[(entry.group_id, entry.block_id)])
        waiting = sorted(settled.waiting, key=lambda entry: order[(entry.group_id, entry.block_id)])
        document = settled.document
        if placed:
            placed_blocks = [document.block(entry.block_id)[1] for entry in placed]
            document, _ = await written_blocks(context, document, placed_blocks, values=values)
        if not placed:
            return Answer[TemplateSections](
                value=TemplateSections(seq=held.seq, placed=[], waiting=waiting, logged=None),
                view_url=report_link(context, report_id),
            )
        count = len(placed)
        words = "1 block" if count == 1 else f"{count} blocks"
        entry = await context.reports.put_report(
            document,
            actor,
            f"added {words} from the template {taken.name}",
            base=held.seq,
        )
        return Answer[TemplateSections](
            value=TemplateSections(
                seq=entry.seq,
                placed=placed,
                waiting=waiting,
                logged=entry,
            ),
            view_url=report_link(context, report_id),
        )


async def add_template_sections(
    context: ServerContext, report_id: str, method_ids: list[str]
) -> Answer[TemplateSections]:
    """Fill a report's template sections from its sources and these methods."""
    return await added_sections(context, as_uuid(report_id), method_ids, context.acting(), None)


async def list_report_templates(
    context: ServerContext, retired: bool = False
) -> Answer[list[TemplateSummary]]:
    """Every report template, the name's order, retired ones alone when retired is true."""
    return Answer[list[TemplateSummary]](
        value=await context.templates.summaries(retired=retired),
        view_url=context.page_at("/templates"),
    )


async def get_report_template(
    context: ServerContext, template_id: str, revision: int | None = None
) -> Answer[StoredTemplate]:
    """One report template with its log, or at a revision its document as it stood and the log
    up to it."""
    ident = as_uuid(template_id)
    held = await context.templates.get(ident)
    if revision is None:
        record = held
    else:
        document = await context.templates.revision(ident, revision)
        record = StoredTemplate(document=document, log=held.log[:revision], retired=held.retired)
    return Answer[StoredTemplate](value=record, view_url=template_link(context, ident))


async def saved_template(
    context: ServerContext,
    name: str,
    description: str,
    report_id: str | None,
    standing: list[str] | None,
    language: Language | None,
    look: str | None,
    settings: LookSettings | None,
    outline: Outline | None,
    actor: Actor,
) -> ReportWritten[ReportTemplate]:
    """Keep a report template, or save one from the language, drawn look, drawn settings and
    outline of a report."""
    if report_id is not None:
        for field, value in (
            ("language", language),
            ("look", look),
            ("settings", settings),
            ("outline", outline),
        ):
            if value is not None:
                raise Invalid(
                    f"a template saved from a report takes its {field}; leave it out, or name no "
                    "report"
                )
        report = (await context.reports.get_report(as_uuid(report_id))).document
        words = await _method_words(context, report, standing or [])
        final_outline = outline_of(report, words, standing or [])
        final_language = report.language
        final_look = report.drawn_look()
        final_settings = _without_missing_appendix(report.drawn_settings(), final_outline)
    else:
        if standing is not None:
            raise Invalid("standing names prose of a report; name report_id with it")
        final_language = language or "en"
        final_look = look or DEFAULT_LOOK
        final_settings = LookSettings() if settings is None else settings
        final_outline = Outline() if outline is None else outline
    document = _template(
        id=uuid.uuid4(),
        name=name,
        description=description,
        language=final_language,
        look=final_look,
        settings=final_settings,
        outline=final_outline,
    )
    if document.look not in held_looks():
        raise no_look(document.look)
    checked_outline(document.outline)
    async with context.lock(document.id):
        entry = next_entry([], actor, "created the template")
        record = StoredTemplate(document=document, log=[entry])
        await context.templates.commit(record, base=None)
    return ReportWritten[ReportTemplate](
        value=document, logged=entry, view_url=template_link(context, document.id)
    )


async def create_report_template(
    context: ServerContext,
    name: str,
    description: str = "",
    report_id: str | None = None,
    standing: list[str] | None = None,
    language: Language | None = None,
    look: str | None = None,
    settings: LookSettings | None = None,
    outline: Outline | None = None,
) -> ReportWritten[ReportTemplate]:
    """Keep a report template, or save one from the language, drawn look, drawn settings and
    outline of a report."""
    return await saved_template(
        context,
        name,
        description,
        report_id,
        standing,
        language,
        look,
        settings,
        outline,
        actor=context.acting(),
    )


async def update_report_template(
    context: ServerContext,
    template_id: str,
    name: str | None = None,
    description: str | None = None,
    language: Language | None = None,
    look: str | None = None,
    settings: LookSettings | None = None,
    outline: Outline | None = None,
    retired: bool | None = None,
    base: int | None = None,
) -> ReportWritten[ReportTemplate]:
    """Change a report template, or retire it and bring it back, each field named and the rest
    as they are."""
    return await updated_template(
        context,
        as_uuid(template_id),
        name=name,
        description=description,
        language=language,
        look=look,
        settings=settings,
        outline=outline,
        retired=retired,
        actor=context.acting(),
        base=base,
    )


def register(server: FastMCP) -> None:
    """Register the five report template tools, in roster order."""
    server.tool(
        name="list_report_templates",
        annotations=READ,
        description=(
            "Every held report template, the name's order, with its description, language, look, "
            "revision, last writer and time, group titles and whether it is retired; with "
            "retired, the retired ones alone. get_report_template answers one whole with its "
            "log, or one revision's document and the log up to it."
        ),
    )(boundary(bound(list_report_templates)))
    server.tool(
        name="get_report_template",
        annotations=READ,
        description=(
            "One report template with its log and whether it is retired; revision names one "
            "revision's document and the log up to it. Its outline's methods names each method "
            "the sections ask for, in order; groups hold entries naming @base, @cases, @case, "
            "@method1 on and @methods. create_report_template saves one, update_report_template "
            "changes or retires one."
        ),
    )(boundary(bound(get_report_template)))
    server.tool(
        name="create_report_template",
        annotations=WRITE,
        description=(
            "Keep a report template: a name and description, language, look and settings, and an "
            "outline. An outline's groups hold the blocks a report holds, each naming @base, the "
            "one source of role reference or the only one, @cases, every other source, @case, "
            "the one other source, and @method1 on, which methods says in words; saved from a "
            "report, its prose becomes prompts but for the narratives standing names. With "
            "report_id it is that report's language, drawn look, drawn settings and outline; "
            "stating language, look, settings or outline beside it is refused. A look this "
            "server holds not is refused."
        ),
    )(boundary(bound(create_report_template)))
    server.tool(
        name="update_report_template",
        annotations=WRITE,
        description=(
            "Change a report template's name, description, language, look, settings or outline, "
            "each field named and the rest as they are; settings and outline replace the whole. "
            "retired true retires it, which leaves the list while reports still print by it, and "
            "retired false brings it back; a retired template is refused any other write. base "
            "is the seq last read: a write on a stale base is a conflict. A look this server "
            "holds not is refused."
        ),
    )(boundary(bound(update_report_template)))
    server.tool(
        name="add_template_sections",
        annotations=WRITE,
        description=(
            "Fill a report's template sections: the outline of the template revision the report "
            "holds adds its groups and the blocks the report lacks, from the report's sources "
            "and method_ids in the order get_report_template names them. A block standing in the "
            "report is left as it is; waiting says what each block left out waits for. Call it "
            "again once that is there."
        ),
    )(boundary(bound(add_template_sections)))
