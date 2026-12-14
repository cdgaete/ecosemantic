"""The table routes: the folder a person downloads and returns, and a result as a run folder."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fastmcp import FastMCP
from pydantic import JsonValue, TypeAdapter
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.routing import Route

from ecosemantic.compute.results import ContributionResult, ImpactResult, InventoryResult
from ecosemantic.mcp.context import Callers, ServerContext
from ecosemantic.mcp.envelopes import as_uuid
from ecosemantic.mcp.tables import apply_tables, result_key, write_tables
from ecosemantic.model.refs import DemandItem
from ecosemantic.package.package import zip_package
from ecosemantic.ports.types import InventoryRow, Page
from ecosemantic.tables.results import (
    ResultKey,
    write_contribution,
    write_impact,
    write_inventory,
)
from ecosemantic.view.api import structured
from ecosemantic.view.handling import (
    ContextHandler,
    DownloadContent,
    created,
    download_name,
    for_caller,
    json_object,
    sent,
    unchanged,
    uploaded,
    working,
)

Payload = dict[str, JsonValue]
Render = Callable[[Path, ResultKey, Payload, datetime], Path]
_DEMAND = TypeAdapter(list[DemandItem])
_NAMES = TypeAdapter(list[str])
_NAME = TypeAdapter(str | None)


def _zipped(folder: Path, work: Path, filename: str) -> FileResponse:
    zipped = work / filename
    zip_package(folder, zipped)
    return sent(zipped, work, filename)


def _impact(work: Path, key: ResultKey, payload: Payload, at: datetime) -> Path:
    return write_impact(work, key, ImpactResult.model_validate(payload["value"]), at)


def _contribution(work: Path, key: ResultKey, payload: Payload, at: datetime) -> Path:
    return write_contribution(work, key, ContributionResult.model_validate(payload["value"]), at)


def _inventory(work: Path, key: ResultKey, payload: Payload, at: datetime) -> Path:
    return write_inventory(
        work,
        key,
        InventoryResult.model_validate(payload),
        Page[InventoryRow].model_validate(payload),
        at,
    )


def routes(server: FastMCP, callers: Callers) -> list[Route]:
    """The folder download and return, and a run folder for each calculation, each over the
    context the request's caller resolves to."""

    @for_caller(callers)
    async def tables_zip(request: Request, context: ServerContext) -> Response:
        with working("ecosemantic-tables-", keep=True) as work:
            folder, system = await write_tables(context, as_uuid(request.path_params["id"]), work)
            return _zipped(folder, work, download_name(system, "tables"))

    @for_caller(callers)
    async def tables_returned(request: Request, context: ServerContext) -> Response:
        system_id = as_uuid(request.path_params["id"])
        with working("ecosemantic-tables-return-") as work:
            folder, stated = await uploaded(request, "tables", "the edited folder, zipped", work)
            _, _, entry = await apply_tables(
                context, system_id, folder, context.posted_by(stated), "returned tables"
            )
        if entry is None:
            return unchanged("The returned folder changes nothing; no entry was written.")
        return created(entry)

    def calculation(
        tool: str, render: Render, content: DownloadContent, **fixed: JsonValue
    ) -> ContextHandler:
        async def handler(request: Request, context: ServerContext) -> Response:
            body = await json_object(request)
            system_id = as_uuid(request.path_params["id"])
            stored = await context.storage.get_product_system(system_id)
            answered = await structured(
                server,
                context,
                tool,
                {"product_system_id": str(system_id), **body, **fixed},
            )
            key = result_key(
                stored,
                _NAME.validate_python(body.get("method_id")),
                _NAME.validate_python(body.get("impact_method")),
                _DEMAND.validate_python(body.get("demand") or []),
                _NAMES.validate_python(body.get("variants") or []),
            )
            with working("ecosemantic-result-", keep=True) as work:
                folder = await asyncio.to_thread(render, work, key, answered, datetime.now(UTC))
                return _zipped(folder, work, download_name(stored, content))

        return handler

    resolve = for_caller(callers)
    base = "/api/product-systems/{id}"
    return [
        Route(f"{base}/tables.zip", tables_zip),
        Route(f"{base}/tables", tables_returned, methods=["POST"]),
        Route(
            f"{base}/impact.zip",
            resolve(calculation("calculate_impact", _impact, "impact", samples=True)),
            methods=["POST"],
        ),
        Route(
            f"{base}/contributions.zip",
            resolve(calculation("contribution_analysis", _contribution, "contributions")),
            methods=["POST"],
        ),
        Route(
            f"{base}/inventory.zip",
            resolve(calculation("calculate_inventory", _inventory, "inventory")),
            methods=["POST"],
        ),
    ]
