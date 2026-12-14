"""The report routes: the reports a store holds, the writes that change them and their exports."""

from __future__ import annotations

from typing import Literal, get_args

from fastmcp import FastMCP
from pydantic import JsonValue, StrictBool, TypeAdapter, ValidationError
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
    rebased_sources,
    removed_block,
    removed_group,
    removed_source,
    replaced_block,
    report_file,
    restored_report,
    updated_report,
)
from ecosemantic.model.entities import Actor
from ecosemantic.ports.reports import (
    NamedGroup,
    ReportBlock,
    ReportCover,
    ReportFormat,
    SourceRef,
)
from ecosemantic.view.api import call_tool
from ecosemantic.view.handling import created, for_caller, read_body

_NUMBER = TypeAdapter(int | None)
_TEXT = TypeAdapter(str)
_MAYBE_TEXT = TypeAdapter(str | None)
_QUANTITY = TypeAdapter(float | None)
_METADATA = TypeAdapter(dict[str, JsonValue] | None)
_FLAG = TypeAdapter(StrictBool | None)
_WANTED = TypeAdapter(Literal["true"] | None)
_GROUP = TypeAdapter(NamedGroup)
_BLOCK = TypeAdapter(ReportBlock)
_SOURCE = TypeAdapter(SourceRef)
_COVER = TypeAdapter(ReportCover | None)
_FORMAT = TypeAdapter(ReportFormat)
FORMATS: tuple[str, ...] = get_args(ReportFormat)


def _read[T](adapter: TypeAdapter[T], value: JsonValue, what: str) -> T:
    """The value an adapter makes of one field, Invalid naming the field when it makes none."""
    try:
        return adapter.validate_python(value)
    except ValidationError as error:
        raise Invalid(f"{what}: {error}") from error


def _actor(context: ServerContext, body: dict[str, JsonValue]) -> Actor:
    """Who a write is made by: the person the context names, or the one the body states."""
    return context.posted_by(str(body.get("actor", "")))


def _base(body: dict[str, JsonValue]) -> int | None:
    """The seq of the report a write is based on, or None when the body names none."""
    return _read(_NUMBER, body.get("base"), "the seq of the report the write is based on")


def _flag(body: dict[str, JsonValue], name: str) -> bool:
    """Whether a body sets one flag: a JSON boolean, and false where it names none. What a body
    states another way is refused, so no malformed value removes a report for good."""
    return _read(_FLAG, body.get(name), f"the {name} flag") is True


def _wanted(query: str | None, name: str) -> bool:
    """Whether a query asks for what one parameter names: only the value true asks for it, and a
    query that names none asks for neither."""
    return _read(_WANTED, query, f"the {name} parameter, true or absent") == "true"


def _version(value: JsonValue, what: str) -> int | None:
    """The seq a request names as a version of a report, or None when it names none."""
    return _read(_NUMBER, value, what)


def _format(query: str | None) -> ReportFormat:
    """The export format a query names, Invalid for a name that is none of them."""
    return _read(_FORMAT, query, f"the report format, one of {', '.join(FORMATS)}")


def _new_group(value: JsonValue) -> NamedGroup:
    """The group a body names, Invalid when it carries a block: a block lands through the blocks
    route, which pins the figures its narrative cites."""
    group = _read(_GROUP, value, "the group")
    if group.blocks:
        raise Invalid("a new group holds no block; place a block through the report's blocks route")
    return group


def routes(server: FastMCP, callers: Callers) -> list[Route]:
    """The reports a store holds, the writes that change them and their exports, each answered
    over the context the request's caller resolves to."""

    @for_caller(callers)
    async def reports_listed(request: Request, context: ServerContext) -> Response:
        arguments: dict[str, JsonValue] = {}
        if _wanted(request.query_params.get("deleted"), "deleted"):
            arguments["deleted"] = True
        return await call_tool(server, context, "list_reports", arguments)

    @for_caller(callers)
    async def report_started(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "title", "description"}))
        written = await created_report(
            context,
            _read(_TEXT, body.get("title"), "the report title"),
            _read(_TEXT, body.get("description", ""), "the report description"),
            _actor(context, body),
        )
        return created(written)

    @for_caller(callers)
    async def report_read(request: Request, context: ServerContext) -> Response:
        arguments: dict[str, JsonValue] = {"report_id": request.path_params["id"]}
        seq = _version(request.query_params.get("seq"), "the seq of the report version")
        if seq is not None:
            arguments["seq"] = seq
        return await call_tool(server, context, "get_report", arguments)

    @for_caller(callers)
    async def report_changed(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request,
            frozenset({"actor", "base", "title", "description", "look", "cover"}),
        )
        written = await updated_report(
            context,
            as_uuid(request.path_params["id"]),
            _read(_MAYBE_TEXT, body.get("title"), "the report title"),
            _read(_MAYBE_TEXT, body.get("description"), "the report description"),
            _read(_MAYBE_TEXT, body.get("look"), "the report look"),
            _read(_COVER, body.get("cover"), "the report cover"),
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def report_deleted(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "for_good"}))
        summary = await deleted_report(
            context,
            as_uuid(request.path_params["id"]),
            _actor(context, body),
            _base(body),
            _flag(body, "for_good"),
        )
        return JSONResponse(summary.model_dump(mode="json"))

    @for_caller(callers)
    async def report_restored(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "seq"}))
        written = await restored_report(
            context,
            as_uuid(request.path_params["id"]),
            _version(body.get("seq"), "the seq of the version to restore"),
            _actor(context, body),
            _base(body),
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
            _read(_SOURCE, body.get("source"), "the source"),
            _actor(context, body),
            _base(body),
        )
        return created(written)

    @for_caller(callers)
    async def source_changed(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request, frozenset({"actor", "base", "quantity", "variant", "role", "metadata"})
        )
        written = await changed_source(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["alias"],
            _read(_QUANTITY, body.get("quantity"), "the source quantity"),
            _read(_MAYBE_TEXT, body.get("variant"), "the source variant"),
            _read(_MAYBE_TEXT, body.get("role"), "the source role"),
            _read(_METADATA, body.get("metadata"), "the source metadata"),
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def source_removed(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base"}))
        written = await removed_source(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["alias"],
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def sources_rebased(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "alias"}))
        written = await rebased_sources(
            context,
            as_uuid(request.path_params["id"]),
            _read(_MAYBE_TEXT, body.get("alias"), "the alias of the source to rebase"),
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def group_added(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "group", "position"}))
        group = _new_group(body.get("group"))
        written = await added_group(
            context,
            as_uuid(request.path_params["id"]),
            group.id,
            group.title,
            group.description,
            _read(_NUMBER, body.get("position"), "the position of the group"),
            _actor(context, body),
            _base(body),
        )
        return created(written)

    @for_caller(callers)
    async def group_changed(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request, frozenset({"actor", "base", "title", "description", "position"})
        )
        written = await changed_group(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["group_id"],
            _read(_MAYBE_TEXT, body.get("title"), "the group title"),
            _read(_MAYBE_TEXT, body.get("description"), "the group description"),
            _read(_NUMBER, body.get("position"), "the position of the group"),
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def group_removed(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base"}))
        written = await removed_group(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["group_id"],
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_placed(request: Request, context: ServerContext) -> Response:
        reads = frozenset({"actor", "base", "group_id", "block", "position"})
        body = await read_body(request, reads)
        written = await placed_block(
            context,
            as_uuid(request.path_params["id"]),
            _read(_TEXT, body.get("group_id"), "the group the block lands in"),
            _read(_BLOCK, body.get("block"), "the block"),
            _read(_NUMBER, body.get("position"), "the position of the block"),
            _actor(context, body),
            _base(body),
        )
        return created(written)

    @for_caller(callers)
    async def block_replaced(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "block"}))
        block_id = request.path_params["block_id"]
        block = _read(_BLOCK, body.get("block"), "the block")
        if block.id != block_id:
            raise Invalid(f"the body names block {block.id!r}, not {block_id!r}")
        written = await replaced_block(
            context, as_uuid(request.path_params["id"]), block, _actor(context, body), _base(body)
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_moved(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base", "group_id", "position"}))
        written = await moved_block(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["block_id"],
            _read(_TEXT, body.get("group_id"), "the group the block lands in"),
            _read(_NUMBER, body.get("position"), "the position of the block"),
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def block_removed(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, frozenset({"actor", "base"}))
        written = await removed_block(
            context,
            as_uuid(request.path_params["id"]),
            request.path_params["block_id"],
            _actor(context, body),
            _base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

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

    base = "/api/reports"
    return [
        Route(base, reports_listed),
        Route(base, report_started, methods=["POST"]),
        Route(f"{base}/{{id}}", report_read),
        Route(f"{base}/{{id}}", report_changed, methods=["POST"]),
        Route(f"{base}/{{id}}/delete", report_deleted, methods=["POST"]),
        Route(f"{base}/{{id}}/restore", report_restored, methods=["POST"]),
        Route(f"{base}/{{id}}/check", report_checked),
        Route(f"{base}/{{id}}/sources", source_added, methods=["POST"]),
        Route(f"{base}/{{id}}/sources/{{alias}}", source_changed, methods=["POST"]),
        Route(f"{base}/{{id}}/sources/{{alias}}/delete", source_removed, methods=["POST"]),
        Route(f"{base}/{{id}}/rebase", sources_rebased, methods=["POST"]),
        Route(f"{base}/{{id}}/groups", group_added, methods=["POST"]),
        Route(f"{base}/{{id}}/groups/{{group_id}}", group_changed, methods=["POST"]),
        Route(f"{base}/{{id}}/groups/{{group_id}}/delete", group_removed, methods=["POST"]),
        Route(f"{base}/{{id}}/blocks", block_placed, methods=["POST"]),
        Route(f"{base}/{{id}}/blocks/{{block_id}}", block_replaced, methods=["POST"]),
        Route(f"{base}/{{id}}/blocks/{{block_id}}/move", block_moved, methods=["POST"]),
        Route(f"{base}/{{id}}/blocks/{{block_id}}/delete", block_removed, methods=["POST"]),
        Route(f"{base}/{{id}}/export", report_exported),
    ]
