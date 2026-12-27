"""The report routes: the reports a store holds, the writes that change them and their exports."""

from __future__ import annotations

from typing import get_args

from fastmcp import FastMCP
from pydantic import JsonValue, TypeAdapter
from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ecosemantic.errors import Invalid
from ecosemantic.mcp.context import Callers, ServerContext
from ecosemantic.mcp.envelopes import as_uuid
from ecosemantic.mcp.reports import (
    added_group,
    added_source,
    changed_group,
    changed_source,
    created_report,
    deleted_report,
    moved_block,
    placed_block,
    placed_image,
    previewed_report,
    rebased_sources,
    removed_block,
    removed_group,
    removed_source,
    replaced_block,
    report_file,
    restored_report,
    updated_report,
)
from ecosemantic.mcp.templates import added_sections
from ecosemantic.ports.images import IMAGE_MEDIA, REPORT_IMAGE_BYTES, image_kind
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    GroupPlace,
    NamedGroup,
    NarrativeBlock,
    ReportBlock,
    ReportCover,
    ReportedSeparately,
    ReportFormat,
    SourceRef,
)
from ecosemantic.view.api import call_tool
from ecosemantic.view.handling import (
    FLAG,
    MAYBE_LANGUAGE,
    MAYBE_TEXT,
    NUMBER,
    SETTINGS,
    TEXT,
    actor,
    base,
    created,
    for_caller,
    read,
    read_body,
    version,
    wanted,
)

_MAYBE_PLACE = TypeAdapter(GroupPlace | None)
_QUANTITY = TypeAdapter(float | None)
_REPORTED = TypeAdapter(ReportedSeparately | None)
_METADATA = TypeAdapter(dict[str, JsonValue] | None)
_GROUP = TypeAdapter(NamedGroup)
_BLOCK = TypeAdapter(ReportBlock)
_SOURCE = TypeAdapter(SourceRef)
_COVER = TypeAdapter(ReportCover | None)
_LOOK_SETTINGS = TypeAdapter(LookSettings)
_METHOD_IDS = TypeAdapter(list[str])
_FORMAT = TypeAdapter(ReportFormat)
FORMATS: tuple[str, ...] = get_args(ReportFormat)
IMAGE_FIELD = "file"


def _flag(body: dict[str, JsonValue], name: str) -> bool:
    """Whether a body sets one flag: a JSON boolean, and false where it names none. What a body
    states another way is refused, so no malformed value removes a report for good."""
    return read(FLAG, body.get(name), f"the {name} flag") is True


def _format(query: str | None) -> ReportFormat:
    """The export format a query names, Invalid for a name that is none of them."""
    return read(_FORMAT, query, f"the report format, one of {', '.join(FORMATS)}")


def _new_group(value: JsonValue) -> NamedGroup:
    """The group a body names, Invalid when it holds a narrative: a narrative lands through the
    blocks route, which pins the figures it cites."""
    group = read(_GROUP, value, "the group")
    narratives = [block.id for block in group.blocks if isinstance(block, NarrativeBlock)]
    if narratives:
        raise Invalid(
            f"block {narratives[0]} is a narrative; place it through the report's blocks route"
        )
    return group


def routes(server: FastMCP, callers: Callers) -> list[Route]:
    """The reports a store holds, the writes that change them and their exports, each answered
    over the context the request's caller resolves to."""

    @for_caller(callers)
    async def reports_listed(request: Request, context: ServerContext) -> Response:
        arguments: dict[str, JsonValue] = {}
        if wanted(request.query_params.get("deleted"), "deleted"):
            arguments["deleted"] = True
        return await call_tool(server, context, "list_reports", arguments)

    @for_caller(callers)
    async def report_started(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request, frozenset({"actor", "title", "description", "language", "template"})
        )
        written = await created_report(
            context,
            read(TEXT, body.get("title"), "the report title"),
            read(TEXT, body.get("description", ""), "the report description"),
            read(MAYBE_LANGUAGE, body.get("language"), "the report language"),
            actor(context, body),
            template=read(MAYBE_TEXT, body.get("template"), "the report template"),
        )
        return created(written)

    @for_caller(callers)
    async def report_read(request: Request, context: ServerContext) -> Response:
        arguments: dict[str, JsonValue] = {"report_id": request.path_params["id"]}
        seq = version(request.query_params.get("seq"), "the seq of the report version")
        if seq is not None:
            arguments["seq"] = seq
        return await call_tool(server, context, "get_report", arguments)

    @for_caller(callers)
    async def report_changed(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request,
            frozenset(
                {
                    "actor",
                    "base",
                    "title",
                    "description",
                    "look",
                    "cover",
                    "language",
                    "settings",
                    "template",
                }
            ),
        )
        written = await updated_report(
            context,
            as_uuid(request.path_params["id"]),
            read(MAYBE_TEXT, body.get("title"), "the report title"),
            read(MAYBE_TEXT, body.get("description"), "the report description"),
            read(MAYBE_TEXT, body.get("look"), "the report look"),
            read(_COVER, body.get("cover"), "the report cover"),
            read(MAYBE_LANGUAGE, body.get("language"), "the report language"),
            read(SETTINGS, body.get("settings"), "the report settings"),
            actor(context, body),
            base(body),
            template=read(MAYBE_TEXT, body.get("template"), "the report template"),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def template_sections_added(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "method_ids"}))
        written = await added_sections(
            context,
            as_uuid(request.path_params["id"]),
            read(_METHOD_IDS, body.get("method_ids"), "the method ids of the template sections"),
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def report_previewed(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"look", "settings"}))
        preview = await previewed_report(
            context,
            as_uuid(request.path_params["id"]),
            read(TEXT, body.get("look"), "the report look"),
            read(_LOOK_SETTINGS, body.get("settings"), "the report settings"),
        )
        return Response(
            preview.content,
            media_type=preview.media_type,
            headers={"Content-Disposition": f'inline; filename="{preview.filename}"'},
        )

    @for_caller(callers)
    async def report_deleted(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "for_good"}))
        summary = await deleted_report(
            context,
            as_uuid(request.path_params["id"]),
            actor(context, body),
            base(body),
            _flag(body, "for_good"),
        )
        return JSONResponse(summary.model_dump(mode="json"))

    @for_caller(callers)
    async def report_restored(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "seq"}))
        written = await restored_report(
            context,
            as_uuid(request.path_params["id"]),
            version(body.get("seq"), "the seq of the version to restore"),
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def report_checked(request: Request, context: ServerContext) -> Response:
        params = request.path_params
        return await call_tool(server, context, "check_report", {"report_id": params["id"]})

    @for_caller(callers)
    async def source_added(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "source"}))
        written = await added_source(
            context,
            as_uuid(request.path_params["id"]),
            read(_SOURCE, body.get("source"), "the source"),
            actor(context, body),
            base(body),
        )
        return created(written)

    @for_caller(callers)
    async def source_changed(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request,
            frozenset(
                {
                    "actor",
                    "base",
                    "quantity",
                    "variant",
                    "role",
                    "metadata",
                    "label",
                    "reported_separately",
                }
            ),
        )
        written = await changed_source(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["alias"],
            read(_QUANTITY, body.get("quantity"), "the source quantity"),
            read(MAYBE_TEXT, body.get("variant"), "the source variant"),
            read(MAYBE_TEXT, body.get("role"), "the source role"),
            read(_METADATA, body.get("metadata"), "the source metadata"),
            read(MAYBE_TEXT, body.get("label"), "the source label"),
            read(_REPORTED, body.get("reported_separately"), "the reported separately choice"),
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def source_removed(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base"}))
        written = await removed_source(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["alias"],
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def sources_rebased(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "alias"}))
        written = await rebased_sources(
            context,
            as_uuid(request.path_params["id"]),
            read(MAYBE_TEXT, body.get("alias"), "the alias of the source to rebase"),
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def group_added(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "group", "position"}))
        group = _new_group(body.get("group"))
        written = await added_group(
            context,
            as_uuid(request.path_params["id"]),
            group,
            read(NUMBER, body.get("position"), "the position of the group"),
            actor(context, body),
            base(body),
        )
        return created(written)

    @for_caller(callers)
    async def group_changed(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request, frozenset({"actor", "base", "title", "description", "position", "place"})
        )
        written = await changed_group(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["group_id"],
            read(MAYBE_TEXT, body.get("title"), "the group title"),
            read(MAYBE_TEXT, body.get("description"), "the group description"),
            read(NUMBER, body.get("position"), "the position of the group"),
            read(_MAYBE_PLACE, body.get("place"), "the place of the group"),
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def group_removed(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base"}))
        written = await removed_group(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["group_id"],
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_placed(request: Request, context: ServerContext) -> Response:
        reads = frozenset({"actor", "base", "group_id", "block", "position"})
        body = await read_body(request, reads)
        written = await placed_block(
            context,
            as_uuid(request.path_params["id"]),
            read(TEXT, body.get("group_id"), "the group the block lands in"),
            read(_BLOCK, body.get("block"), "the block"),
            read(NUMBER, body.get("position"), "the position of the block"),
            actor(context, body),
            base(body),
        )
        return created(written)

    @for_caller(callers)
    async def block_replaced(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "block"}))
        block_id = request.path_params["block_id"]
        block = read(_BLOCK, body.get("block"), "the block")
        if block.id != block_id:
            raise Invalid(f"the body names block {block.id!r}, not {block_id!r}")
        written = await replaced_block(
            context, as_uuid(request.path_params["id"]), block, actor(context, body), base(body)
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_moved(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "group_id", "position"}))
        written = await moved_block(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["block_id"],
            read(TEXT, body.get("group_id"), "the group the block lands in"),
            read(NUMBER, body.get("position"), "the position of the block"),
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_removed(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base"}))
        written = await removed_block(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["block_id"],
            actor(context, body),
            base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_image_set(request: Request, context: ServerContext) -> Response:
        form = await request.form()
        upload = form.get(IMAGE_FIELD)
        if not isinstance(upload, UploadFile):
            raise Invalid(f"the form field {IMAGE_FIELD!r} carries the image")
        stated = form.get("base")
        if stated is not None and not isinstance(stated, str):
            raise Invalid("the form field 'base' carries the seq of the report the write names")
        written = await placed_image(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["block_id"],
            await upload.read(REPORT_IMAGE_BYTES + 1),
            context.posted_by(str(form.get("actor", ""))),
            read(NUMBER, stated, "the seq of the report the write is based on"),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_image(request: Request, context: ServerContext) -> Response:
        content = await context.reports.image(
            as_uuid(request.path_params["id"]), request.path_params["sha256"]
        )
        return Response(content, media_type=IMAGE_MEDIA[image_kind(content, "a report image")])

    @for_caller(callers)
    async def report_exported(request: Request, context: ServerContext) -> Response:
        exported = await report_file(
            context,
            as_uuid(request.path_params["id"]),
            _format(request.query_params.get("format")),
        )
        return Response(
            exported.content,
            media_type=exported.media_type,
            headers={"Content-Disposition": f'attachment; filename="{exported.filename}"'},
        )

    prefix = "/api/reports"
    return [
        Route(prefix, reports_listed),
        Route(prefix, report_started, methods=["POST"]),
        Route(f"{prefix}/{{id}}", report_read),
        Route(f"{prefix}/{{id}}", report_changed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/delete", report_deleted, methods=["POST"]),
        Route(f"{prefix}/{{id}}/restore", report_restored, methods=["POST"]),
        Route(f"{prefix}/{{id}}/template-sections", template_sections_added, methods=["POST"]),
        Route(f"{prefix}/{{id}}/preview", report_previewed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/check", report_checked),
        Route(f"{prefix}/{{id}}/sources", source_added, methods=["POST"]),
        Route(f"{prefix}/{{id}}/sources/{{alias}}", source_changed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/sources/{{alias}}/delete", source_removed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/rebase", sources_rebased, methods=["POST"]),
        Route(f"{prefix}/{{id}}/groups", group_added, methods=["POST"]),
        Route(f"{prefix}/{{id}}/groups/{{group_id}}", group_changed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/groups/{{group_id}}/delete", group_removed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/blocks", block_placed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/blocks/{{block_id}}", block_replaced, methods=["POST"]),
        Route(f"{prefix}/{{id}}/blocks/{{block_id}}/move", block_moved, methods=["POST"]),
        Route(f"{prefix}/{{id}}/blocks/{{block_id}}/delete", block_removed, methods=["POST"]),
        Route(f"{prefix}/{{id}}/blocks/{{block_id}}/image", block_image_set, methods=["POST"]),
        Route(f"{prefix}/{{id}}/images/{{sha256}}", block_image),
        Route(f"{prefix}/{{id}}/export", report_exported),
    ]
