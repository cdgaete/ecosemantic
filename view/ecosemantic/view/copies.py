"""The page's copy routes: the pending copy a person reads, confirms and cancels, each of them on
the engine's own computer alone."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ecosemantic.errors import NotSupported
from ecosemantic.mcp.accounts import ARRIVAL
from ecosemantic.mcp.context import Callers, ServerContext
from ecosemantic.mcp.copies import cancelled, confirmed, pending_copy
from ecosemantic.mcp.reach import reach
from ecosemantic.view.handling import for_caller


def here(request: Request) -> None:
    """Refuse as NotSupported a request that did not reach the engine on its own computer: a copy
    is confirmed where the person sits at that computer."""
    reached = reach(request.scope)
    if reached != "here":
        raise NotSupported(
            "a copy is confirmed on the computer where EcoSemantic runs, and this request "
            f"reaches it {ARRIVAL[reached]}"
        )


def routes(callers: Callers) -> list[Route]:
    """The pending copy, the confirmation that sends it and the cancel that forgets it, the two
    writes from this computer alone."""

    @for_caller(callers)
    async def waiting(request: Request, context: ServerContext) -> Response:
        document = pending_copy(context, request.path_params["pending"])
        return JSONResponse(document.model_dump(mode="json"))

    @for_caller(callers)
    async def sent(request: Request, context: ServerContext) -> Response:
        here(request)
        answer = await confirmed(context, request.path_params["pending"])
        return JSONResponse(answer.model_dump(mode="json"))

    @for_caller(callers)
    async def forgotten(request: Request, context: ServerContext) -> Response:
        here(request)
        document = await cancelled(context, request.path_params["pending"])
        return JSONResponse(document.model_dump(mode="json"))

    return [
        Route("/api/pending-copies/{pending}", waiting),
        Route("/api/pending-copies/{pending}/confirm", sent, methods=["POST"]),
        Route("/api/pending-copies/{pending}/cancel", forgotten, methods=["POST"]),
    ]
