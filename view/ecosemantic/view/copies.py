"""The page's copy routes: the pending copy a person reads from anywhere, and confirms and cancels
on the engine's own computer and on their page through the bridge."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ecosemantic.errors import NotSupported
from ecosemantic.mcp.context import Callers, ServerContext
from ecosemantic.mcp.copies import (
    CONFIRMING,
    cancelled,
    confirmation_advice,
    confirmed,
    waiting_copy,
)
from ecosemantic.mcp.reach import reach
from ecosemantic.view.handling import for_caller


def answerable(request: Request, context: ServerContext) -> str:
    """The pending copy a request names, refused as NotSupported when the request reached the engine
    across the network, naming the steps that open the copy where it is confirmed. A request
    through the bridge carries a proof of the page's door, which the bridge signs for a browser
    signed in as the engine's account and never for a chat."""
    pending = request.path_params["pending"]
    if reach(request.scope) not in CONFIRMING:
        raise NotSupported(confirmation_advice(context.accounts, pending).said())
    return pending


def routes(callers: Callers) -> list[Route]:
    """The pending copy, the confirmation that sends it and the cancel that forgets it, the two
    writes refused across the network."""

    @for_caller(callers)
    async def waiting(request: Request, context: ServerContext) -> Response:
        document = waiting_copy(context, request.path_params["pending"], reach(request.scope))
        return JSONResponse(document.model_dump(mode="json"))

    @for_caller(callers)
    async def sent(request: Request, context: ServerContext) -> Response:
        answer = await confirmed(context, answerable(request, context))
        return JSONResponse(answer.model_dump(mode="json"))

    @for_caller(callers)
    async def forgotten(request: Request, context: ServerContext) -> Response:
        document = await cancelled(context, answerable(request, context))
        return JSONResponse(document.model_dump(mode="json"))

    return [
        Route("/api/pending-copies/{pending}", waiting),
        Route("/api/pending-copies/{pending}/confirm", sent, methods=["POST"]),
        Route("/api/pending-copies/{pending}/cancel", forgotten, methods=["POST"]),
    ]
