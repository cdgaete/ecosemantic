"""The run tools: a Monte Carlo that outlives its request, started, watched and stopped."""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP

from ecosemantic.compute.boundary import holding, pinning_refusal, separate_of
from ecosemantic.compute.links import linked_documents
from ecosemantic.compute.parameters import materialize
from ecosemantic.errors import Invalid, RunOpen
from ecosemantic.mcp.calculation import demand_of, methods_for, unit_hint
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import COMPUTE, READ, WRITE
from ecosemantic.mcp.envelopes import Answer, as_uuid, bound, boundary
from ecosemantic.mcp.watcher import reap, watch
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.refs import DemandItem
from ecosemantic.model.separate import counted_model
from ecosemantic.ports.reports import ReportedSeparately
from ecosemantic.ports.types import MonteCarloConfig, Run, RunDraft, RunPatch, RunState


def simulation_link(context: ServerContext, run: Run) -> str | None:
    """The simulation page that shows a run."""
    return context.page_link(run.product_system_id, f"/simulations/{run.id}")


async def start_monte_carlo(
    context: ServerContext,
    product_system_id: str,
    method_id: str | None = None,
    impact_method: str | None = None,
    demand: list[DemandItem] | None = None,
    monte_carlo: MonteCarloConfig | None = None,
    reported_separately: ReportedSeparately | None = None,
) -> Answer[Run]:
    system_id = as_uuid(product_system_id)
    async with context.runs.slot():
        for existing in await context.runs.list_runs():
            settled = await reap(context.runs, context.launcher, existing)
            if settled.open:
                raise RunOpen(settled.id, settled.product_system_id, settled.status)
        stored = await context.storage.get_product_system(system_id)
        base = materialize(stored)
        if reported_separately is not None and reported_separately.label != "":
            raise Invalid("a run has no use for a label; give reported_separately without a label")
        stated = reported_separately or ReportedSeparately()
        choice = ReportedSeparately(
            avoided_products=bool(stated.avoided_products),
            stages=list(stated.stages or []),
            label="",
        )
        linked = await linked_documents(base, context.storage.get_version)
        found = holding(base, linked)
        refusal = pinning_refusal(found, choice, stored.name)
        if refusal is not None:
            raise Invalid(refusal)
        separate = separate_of(found, choice)
        counted_model(base, linked, separate)
        methods, _ = await methods_for(
            context.inventory, stored.database.name, method_id, impact_method
        )
        weightings = (
            await context.inventory.weighting_sets(stored.database.name, impact_method)
            if impact_method is not None
            else []
        )
        posted = await context.runs.post_run(
            RunDraft(
                product_system_id=system_id,
                at_hash=content_hash(stored),
                demand=demand_of(stored, demand),
                methods=methods,
                weighting_sets=weightings,
                config=monte_carlo or MonteCarloConfig(),
                separate=separate,
            )
        )
        pid = await asyncio.to_thread(context.launcher.start, posted.id)
        watched = await context.runs.update_run(posted.id, RunPatch(pid=pid))
        context.keep_watching(watch(context.events, context.runs, context.launcher, posted.id))
        return Answer[Run](
            value=watched,
            hint=None if demand else unit_hint(base, "demand"),
            view_url=simulation_link(context, watched),
        )


async def get_run(context: ServerContext, run_id: str, samples: bool = False) -> Answer[Run]:
    """One run, its result answered without each category's draws unless `samples` asks for
    them."""
    run = await reap(context.runs, context.launcher, await context.runs.get_run(as_uuid(run_id)))
    if run.result is not None and not samples:
        run = run.model_copy(update={"result": run.result.without_samples()})
    return Answer[Run](value=run, view_url=simulation_link(context, run))


async def list_runs(
    context: ServerContext, product_system_id: str | None = None
) -> Answer[list[RunState]]:
    found = await context.runs.list_runs(
        as_uuid(product_system_id) if product_system_id is not None else None
    )
    reaped = [await reap(context.runs, context.launcher, run) for run in found]
    return Answer[list[RunState]](value=[run.state() for run in reaped])


async def cancel_run(context: ServerContext, run_id: str) -> Answer[Run]:
    run = await context.runs.cancel_run(as_uuid(run_id))
    return Answer[Run](value=run, view_url=simulation_link(context, run))


def register(server: FastMCP) -> None:
    """Register the four run tools, in roster order."""
    server.tool(
        name="start_monte_carlo",
        annotations=WRITE,
        tags={COMPUTE},
        description=(
            "Start a Monte Carlo that outlives this call, pinned to the product system's "
            "current hash, and answer the run. reported_separately says what the run leaves out "
            "of its total: avoided_products, true or false, and stages, with no label; what it "
            "leaves unsaid is counted, so a run that says nothing samples the whole model. get_run "
            "polls it, cancel_run stops it. One run at a time: a second start is refused while one "
            "is open. calculate_impact takes a monte_carlo block instead when the iterations fit "
            "in one call."
        ),
    )(boundary(bound(start_monte_carlo)))
    server.tool(
        name="get_run",
        annotations=READ,
        description=(
            "One run: its status, how many iterations it has taken, and its result once it "
            "is done. A run whose worker is gone answers as failed. samples adds every "
            "category's draws; without it each category carries its summary and a histogram of "
            "twenty bins. methods names every method the run sampled once, and each result "
            "category names one of them by method_id."
        ),
    )(boundary(bound(get_run)))
    server.tool(
        name="list_runs",
        annotations=READ,
        description=(
            "The runs of a product system, newest first, or every run without one, each "
            "without its result, which get_run answers. start_monte_carlo makes them."
        ),
    )(boundary(bound(list_runs)))
    server.tool(
        name="cancel_run",
        annotations=WRITE,
        description=(
            "Ask a run to stop. It finishes the iteration it is on and keeps the samples it "
            "has, so the answer is cancelled rather than lost. A finished run is refused."
        ),
    )(boundary(bound(cancel_run)))
