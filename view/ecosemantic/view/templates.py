"""The report template routes: the templates a store holds and the writes that change them."""

from __future__ import annotations

from fastmcp import FastMCP
from pydantic import JsonValue, TypeAdapter
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ecosemantic.mcp.context import Callers, ServerContext
from ecosemantic.mcp.envelopes import as_uuid
from ecosemantic.mcp.templates import saved_template, updated_template
from ecosemantic.ports.templates import Outline
from ecosemantic.tables.looks import held_looks
from ecosemantic.view.api import call_tool
from ecosemantic.view.handling import (
    FLAG,
    MAYBE_LANGUAGE,
    MAYBE_TEXT,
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

_OUTLINE = TypeAdapter(Outline | None)
_STANDING = TypeAdapter(list[str] | None)


async def _template_written(context: ServerContext, body: dict[str, JsonValue]) -> JSONResponse:
    """A template created from a body, answering the 201 a created report answers."""
    written = await saved_template(
        context,
        read(TEXT, body.get("name"), "the template name"),
        read(TEXT, body.get("description", ""), "the template description"),
        read(MAYBE_TEXT, body.get("report_id"), "the report the template is saved from"),
        read(_STANDING, body.get("standing"), "the narratives the template keeps standing"),
        read(MAYBE_LANGUAGE, body.get("language"), "the template language"),
        read(MAYBE_TEXT, body.get("look"), "the template look"),
        read(SETTINGS, body.get("settings"), "the template settings"),
        read(_OUTLINE, body.get("outline"), "the template outline"),
        actor=actor(context, body),
    )
    return created(written)


def routes(server: FastMCP, callers: Callers) -> list[Route]:
    """The report templates a store holds, each answered over its caller's context."""

    @for_caller(callers)
    async def templates_listed(request: Request, context: ServerContext) -> Response:
        arguments: dict[str, JsonValue] = {}
        if wanted(request.query_params.get("retired"), "retired"):
            arguments["retired"] = True
        return await call_tool(server, context, "list_report_templates", arguments)

    @for_caller(callers)
    async def template_read(request: Request, context: ServerContext) -> Response:
        arguments: dict[str, JsonValue] = {"template_id": request.path_params["id"]}
        revision = version(request.query_params.get("revision"), "the revision of the template")
        if revision is not None:
            arguments["revision"] = revision
        return await call_tool(server, context, "get_report_template", arguments)

    @for_caller(callers)
    async def template_created(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request,
            frozenset(
                {
                    "actor",
                    "name",
                    "description",
                    "report_id",
                    "standing",
                    "language",
                    "look",
                    "settings",
                    "outline",
                }
            ),
        )
        return await _template_written(context, body)

    @for_caller(callers)
    async def template_changed(request: Request, context: ServerContext) -> Response:
        body = await read_body(
            request,
            frozenset(
                {
                    "actor",
                    "base",
                    "name",
                    "description",
                    "language",
                    "look",
                    "settings",
                    "outline",
                    "retired",
                }
            ),
        )
        written = await updated_template(
            context,
            as_uuid(request.path_params["id"]),
            name=read(MAYBE_TEXT, body.get("name"), "the template name"),
            description=read(MAYBE_TEXT, body.get("description"), "the template description"),
            language=read(MAYBE_LANGUAGE, body.get("language"), "the template language"),
            look=read(MAYBE_TEXT, body.get("look"), "the template look"),
            settings=read(SETTINGS, body.get("settings"), "the template settings"),
            outline=read(_OUTLINE, body.get("outline"), "the template outline"),
            retired=read(FLAG, body.get("retired"), "the retired flag"),
            actor=actor(context, body),
            base=base(body),
        )
        return JSONResponse(written.model_dump(mode="json"))

    @for_caller(callers)
    async def looks_held(request: Request, context: ServerContext) -> Response:
        return JSONResponse({"looks": held_looks()})

    prefix = "/api/report-templates"
    return [
        Route(prefix, templates_listed),
        Route(prefix, template_created, methods=["POST"]),
        Route(f"{prefix}/{{id}}", template_read),
        Route(f"{prefix}/{{id}}", template_changed, methods=["POST"]),
        Route("/api/report-looks", looks_held),
    ]
