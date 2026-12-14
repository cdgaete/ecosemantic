"""The brand's routes: the organisation's name and colours, and the logo every look draws."""

from __future__ import annotations

from pydantic import JsonValue, TypeAdapter, ValidationError
from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ecosemantic.errors import Invalid
from ecosemantic.mcp.context import Callers, ServerContext
from ecosemantic.ports.brand import LOGO_BYTES, LOGO_MEDIA, Brand
from ecosemantic.view.handling import for_caller, read_body

_BRAND = TypeAdapter(Brand)
LOGO_FIELD = "file"
READS = frozenset({"name", "primary", "accent"})


def _stated(body: dict[str, JsonValue]) -> Brand:
    """The identity a body states, Invalid naming each field it leaves out and one it holds that
    is no name and no colour."""
    missing = sorted(READS - set(body))
    if missing:
        raise Invalid(f"the body names no {', '.join(missing)}")
    stated = {key: body[key] for key in sorted(READS)}
    try:
        return _BRAND.validate_python(stated)
    except ValidationError as error:
        raise Invalid(f"the brand: {error}") from error


def routes(callers: Callers) -> list[Route]:
    """The brand a caller's engine holds, and the writes that set it, each over the context the
    request's caller resolves to."""

    @for_caller(callers)
    async def brand(request: Request, context: ServerContext) -> Response:
        return JSONResponse((await context.brand.get()).model_dump(mode="json"))

    @for_caller(callers)
    async def identity_set(request: Request, context: ServerContext) -> Response:
        body = await read_body(request, READS)
        stated = _stated(body)
        held = await context.brand.set_identity(stated.name, stated.primary, stated.accent)
        return JSONResponse(held.model_dump(mode="json"))

    @for_caller(callers)
    async def logo_set(request: Request, context: ServerContext) -> Response:
        form = await request.form()
        upload = form.get(LOGO_FIELD)
        if not isinstance(upload, UploadFile):
            raise Invalid(f"the form field {LOGO_FIELD!r} carries the logo image")
        held = await context.brand.set_logo(await upload.read(LOGO_BYTES + 1))
        return JSONResponse(held.model_dump(mode="json"))

    @for_caller(callers)
    async def logo_cleared(request: Request, context: ServerContext) -> Response:
        return JSONResponse((await context.brand.clear_logo()).model_dump(mode="json"))

    @for_caller(callers)
    async def logo(request: Request, context: ServerContext) -> Response:
        content, kind = await context.brand.logo()
        return Response(content, media_type=LOGO_MEDIA[kind])

    base = "/api/brand"
    return [
        Route(base, brand),
        Route(base, identity_set, methods=["POST"]),
        Route(f"{base}/logo", logo),
        Route(f"{base}/logo", logo_set, methods=["POST"]),
        Route(f"{base}/logo/delete", logo_cleared, methods=["POST"]),
    ]
