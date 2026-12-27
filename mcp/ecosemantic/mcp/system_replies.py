"""The reply shapes the product system tools answer: the compact overview of one system and one
process read of it, each list in a page with its total and the count it left out."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, JsonValue

from ecosemantic.compute.parameters import uncertain_reads
from ecosemantic.mcp.envelopes import CompactKind
from ecosemantic.mcp.graph_replies import bounded, cursor_after
from ecosemantic.model.entities import (
    Case,
    CopiedFrom,
    Exchange,
    Parameter,
    Process,
    ProductSystem,
    Scenario,
)
from ecosemantic.model.refs import Database
from ecosemantic.model.stages import stage_of
from ecosemantic.ports.types import page_start

SystemDetail = Literal["compact", "full"]

PROCESSES_PAGE = 15
PARAMETERS_PAGE = 25
EXCHANGES_PAGE = 25


class ExchangeCounts(BaseModel):
    """How many exchanges a process holds of each type, and in all."""

    production: int
    product: int
    waste: int
    elementary: int
    total: int


class ProcessOverview(BaseModel):
    """One process as a compact read names it: what it makes, in what unit and where, the stage it
    states, whether it treats waste, its comment and how many exchanges it holds of each type."""

    code: str
    name: str
    unit: str
    location: str
    reference_product: str
    treats_waste: bool
    life_cycle_stage: str | None
    comment: str
    exchanges: ExchangeCounts


class CompactSystem(BaseModel):
    """One product system as a compact overview: its metadata, reference process, protection,
    whether its functional unit is a waste treated, the copy origin it records and its stored
    hash, the open requests on it, a page of its process summaries with their exchange counts, a
    page of its parameters with each one's value, formula, unit, description and uncertainty, its
    cases and scenarios, and the cursor of the page that follows."""

    kind: CompactKind = "compact"
    id: uuid.UUID
    name: str
    description: str
    notes: str
    database: Database
    reference_process: str | None
    treats_waste: bool
    protected: bool
    copied_from: CopiedFrom | None = None
    hash: str | None
    variant: str | None
    open_requests: int
    processes_total: int
    processes_omitted: int
    processes: list[ProcessOverview]
    parameters_total: int
    parameters_omitted: int
    parameters: list[Parameter]
    cases: list[Case]
    scenarios: list[Scenario]
    next_cursor: str | None
    view_url: str | None = None


class ProcessRead(BaseModel):
    """One process of a product system: its metadata and metadata fields, a page of its exchanges
    and the uncertain parameters each exchange of that page reads, saying whether it treats
    waste."""

    kind: Literal["process"] = "process"
    id: uuid.UUID
    name: str
    hash: str | None
    variant: str | None
    code: str
    process_name: str
    unit: str
    location: str
    reference_product: str
    treats_waste: bool
    comment: str
    metadata: dict[str, JsonValue]
    exchanges_total: int
    exchanges_omitted: int
    exchanges: list[Exchange]
    uncertain_reads: dict[uuid.UUID, list[str]]
    next_cursor: str | None
    view_url: str | None = None


def _counts(process: Process) -> ExchangeCounts:
    """How many exchanges `process` holds of each type, and in all."""
    held = {"production": 0, "product": 0, "waste": 0, "elementary": 0}
    for exchange in process.exchanges:
        held[exchange.type] += 1
    return ExchangeCounts(**held, total=len(process.exchanges))


def _overview(process: Process) -> ProcessOverview:
    """One process as the compact overview names it."""
    return ProcessOverview(
        code=process.code,
        name=process.name,
        unit=process.unit,
        location=process.location,
        reference_product=process.reference_product,
        treats_waste=process.treats_waste,
        life_cycle_stage=stage_of(process),
        comment=process.comment or "",
        exchanges=_counts(process),
    )


def compact_system(
    system: ProductSystem,
    *,
    open_requests: int,
    variant: str | None = None,
    cursor: str | None = None,
    view_url: str | None = None,
) -> CompactSystem:
    """One page of `system` as a compact overview: a page of `PROCESSES_PAGE` process summaries and
    one of `PARAMETERS_PAGE` parameters, each with the list's total and the count it left out,
    every case and scenario, and the cursor of the page that follows while either list continues.
    The cursor is the page's number, counted from 0."""
    page = page_start(cursor, 1)
    processes = bounded([_overview(process) for process in system.processes], page, PROCESSES_PAGE)
    parameters = bounded(list(system.parameters), page, PARAMETERS_PAGE)
    return CompactSystem(
        id=system.id,
        name=system.name,
        description=system.description,
        notes=system.notes,
        database=system.database,
        reference_process=system.reference_process,
        treats_waste=system.treats_waste,
        protected=system.protected,
        copied_from=system.copied_from,
        hash=system.hash,
        variant=variant,
        open_requests=open_requests,
        processes_total=processes.total,
        processes_omitted=processes.omitted,
        processes=processes.items,
        parameters_total=parameters.total,
        parameters_omitted=parameters.omitted,
        parameters=parameters.items,
        cases=list(system.cases),
        scenarios=list(system.scenarios),
        next_cursor=cursor_after(page, processes, parameters),
        view_url=view_url,
    )


def process_read(
    system: ProductSystem,
    code: str,
    *,
    variant: str | None = None,
    cursor: str | None = None,
    view_url: str | None = None,
) -> ProcessRead:
    """One page of the process `code` of `system`: its metadata, a page of `EXCHANGES_PAGE`
    exchanges with the list's total and the count it left out, the uncertain parameters each of
    those exchanges reads, and the cursor of the page that follows while exchanges continue.
    NotFound names a code the system holds no process of."""
    process = system.process(code)
    page = page_start(cursor, 1)
    exchanges = bounded(list(process.exchanges), page, EXCHANGES_PAGE)
    held = {exchange.id for exchange in exchanges.items}
    reads = {
        exchange_id: names
        for exchange_id, names in uncertain_reads(system).items()
        if exchange_id in held
    }
    return ProcessRead(
        id=system.id,
        name=system.name,
        hash=system.hash,
        variant=variant,
        code=process.code,
        process_name=process.name,
        unit=process.unit,
        location=process.location,
        reference_product=process.reference_product,
        treats_waste=process.treats_waste,
        comment=process.comment or "",
        metadata=dict(process.metadata),
        exchanges_total=exchanges.total,
        exchanges_omitted=exchanges.omitted,
        exchanges=exchanges.items,
        uncertain_reads=reads,
        next_cursor=cursor_after(page, exchanges),
        view_url=view_url,
    )
