"""The calculation tools: an impact, its contributions, and its inventory."""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence

from fastmcp import FastMCP
from pydantic import Field

from ecosemantic.compute.links import held_pins, linked_credit_loops, linked_documents, pinned
from ecosemantic.compute.montecarlo import paired_delta, paired_samples
from ecosemantic.compute.overrides import apply_variant
from ecosemantic.compute.parameters import materialize
from ecosemantic.compute.results import (
    ContributionResult,
    ImpactResult,
    InventoryResult,
    PinBehind,
    VariantScores,
)
from ecosemantic.compute.stages import by_stage, default_decomposition
from ecosemantic.compute.totals import total_deltas, totals_of, with_totals
from ecosemantic.errors import Invalid, NotFound, StaleScenario
from ecosemantic.mcp.calls import Read, reading
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import COMPUTE, READ
from ecosemantic.mcp.envelopes import (
    Answer,
    Listing,
    applied_filters,
    as_uuid,
    bound,
    boundary,
    empty_search_hint,
    joined,
    listing,
    stranger,
    suggestion_hint,
)
from ecosemantic.mcp.linking import moved_by
from ecosemantic.mcp.panels import panel
from ecosemantic.mcp.treatments import credits_inside
from ecosemantic.model.canonical import base_pin, stale
from ecosemantic.model.entities import Method, ProductSystem, nearest_names
from ecosemantic.model.refs import Database, DemandItem, ForegroundRef
from ecosemantic.model.separate import Separate
from ecosemantic.model.stages import stage_chain
from ecosemantic.model.validation import credit_loops, reference_of
from ecosemantic.ports.calculation import CUTOFF, MAX_LEVEL, MAX_NODES, TOP_N, CalculationPort
from ecosemantic.ports.inventory import InventoryPort
from ecosemantic.ports.storage import StoragePort
from ecosemantic.ports.types import (
    MAX_DRAWS,
    N_HELP,
    N_MAX,
    N_MAX_HELP,
    N_MIN,
    N_MIN_HELP,
    Decomposition,
    InventoryOrder,
    InventoryRow,
    Limit,
    LinkedLoop,
    MonteCarloConfig,
    Page,
    Score,
    Side,
    System,
    WeightingSet,
    page_start,
)

MAX_ITERATIONS = 200

DECOMPOSITION_PAGES: dict[Decomposition, str] = {
    "process": "processes",
    "path": "tree",
    "flow": "impact",
    "stage": "stages",
}


class ImpactMonteCarlo(MonteCarloConfig):
    """What `calculate_impact` samples: `MonteCarloConfig`, with every count capped at the draws
    one call takes. `start_monte_carlo` takes the config whole."""

    n_min: int = Field(default=N_MIN, ge=1, le=MAX_ITERATIONS, description=N_MIN_HELP)
    n_max: int = Field(default=N_MAX, ge=1, le=MAX_ITERATIONS, description=N_MAX_HELP)
    n: int | None = Field(default=None, ge=1, le=MAX_ITERATIONS, description=N_HELP)


class InventoryListing(Listing[InventoryRow]):
    """One page of inventory rows over the database build `database` names, with the processes
    of each loop holding a credit, whose delivery no check decides, and the amounts set aside as
    float64 residue: those at or below `floor`, which `dropped` counts."""

    database: Database
    credit_loops: list[list[str]]
    floor: float
    dropped: int
    linked_credit_loops: list[LinkedLoop] = Field(default_factory=list)
    variant: str | None = None


def inventory_page(
    rows: list[InventoryRow],
    side: Side | None,
    order: InventoryOrder,
    compartment: str | None,
    query: str | None,
    limit: int,
    offset: int,
) -> Page[InventoryRow]:
    """The rows of one side, or of both with inputs first, that pass the filters, from the offset:
    by compartment, name and flow id, or by falling magnitude of the amount and then name."""
    terms = [t.lower() for t in (query or "").split()]
    kept = [
        r
        for r in rows
        if (side is None or r.side == side)
        and (compartment is None or r.compartment == compartment)
        and all(t in r.name.lower() for t in terms)
    ]
    if order == "compartment":
        kept.sort(key=lambda r: (r.side == "output", r.compartment, r.name, r.flow.id))
    else:
        kept.sort(key=lambda r: (r.side == "output", -abs(r.amount), r.name))
    return Page.at_offset(kept[offset : offset + limit], len(kept) > offset + limit, offset, limit)


def demand_of(system: ProductSystem, demand: list[DemandItem] | None) -> list[DemandItem]:
    """The demand as the port takes it; without one, a unit of the reference process."""
    if not demand:
        return [DemandItem(ref=ForegroundRef(code=reference_of(system, "demand")), amount=1.0)]
    return demand


def unit_hint(system: ProductSystem, asked: str) -> str | None:
    """That a calculation told no amount is for one unit of the reference product, where its
    process makes or treats another, with the `asked` that answers for all of it: a system that
    models two kilograms and is scored for one validates, and nothing else says so."""
    process = system.process(reference_of(system, asked))
    amounts = [one.amount for one in process.exchanges if one.type == "production"]
    if not amounts or math.isclose(amounts[0], 1.0):
        return None
    whole = f"{amounts[0]:.15g}"
    return (
        f"this is for 1 {process.unit} of {process.reference_product}, and its process "
        f"{process.code!r} {'treats' if process.treats_waste else 'makes'} {whole}: "
        f"a {asked} of {whole} answers for all of it"
    )


async def methods_for(
    inventory: InventoryPort, database: str, method_id: str | None, impact_method: str | None
) -> tuple[list[Method], str | None]:
    """The methods to characterise with, and a hint when a specification was used for an id."""
    if method_id is None:
        if impact_method is None:
            raise Invalid("name exactly one of method_id or impact_method")
        found = await inventory.list_methods(database, impact_method)
        if not found:
            families = sorted({m.impact_method for m in await inventory.list_methods(database)})
            nearest = ", ".join(repr(name) for name in nearest_names(families, impact_method))
            raise NotFound(
                f"no impact method {impact_method!r} in {database!r}; "
                + (
                    f"the nearest are {nearest}"
                    if nearest
                    else "list_vocabulary with kind 'impact_methods' lists them"
                )
            )
        return found, None
    if impact_method is not None:
        raise Invalid("name exactly one of method_id or impact_method")
    method = await inventory.resolve_method(database, method_id)
    hint = None if method_id == method.id else suggestion_hint(method_id, method.id)
    return [method], hint


async def one_method(
    inventory: InventoryPort, database: str, method_id: str | None, impact_method: str | None
) -> tuple[Method, str | None]:
    """Exactly one method, for the tools that decompose a single total."""
    methods, hint = await methods_for(inventory, database, method_id, impact_method)
    if len(methods) != 1:
        raise Invalid(f"a decomposition takes one method; {impact_method!r} names {len(methods)}")
    return methods[0], hint


def named_by_store[T: (ContributionResult, ImpactResult)](result: T, base: ProductSystem) -> T:
    """The result, naming the stored system it was read from and the hash it was calculated at,
    both None for a system no store holds."""
    result.product_system_id = None if base.hash is None else base.id
    result.at_hash = base.hash
    return result


async def impact_of(
    calculation: CalculationPort,
    base: ProductSystem,
    methods: list[Method],
    demand: list[DemandItem] | None = None,
    variants: Sequence[str] = (),
    monte_carlo: MonteCarloConfig | None = None,
    linked: dict[uuid.UUID, ProductSystem] | None = None,
    weightings: Sequence[WeightingSet] = (),
    credit_inside: Sequence[str] = (),
) -> ImpactResult:
    """The scores of a materialised product system and of each named variant against them, for
    the demand as the port takes it: the one given, or a unit of the base's reference process,
    which the answer carries. The uncertainty of both is scored when a Monte Carlo block is
    given. `linked` holds every system the base reaches through its links, each at its pin and
    materialised. Each weighting set among `weightings` gives one total over the scores, both
    for the base and for each variant, and over the draws of a Monte Carlo block; each variant
    also answers how far each of its totals moved from the base's."""
    linked = linked or {}
    inside = linked_credit_loops(linked.values())
    items = demand_of(base, demand)
    system = System.of(base, linked)
    scores = await calculation.scores(system, items, methods)
    base_totals = totals_of(weightings, methods, scores)
    uncertainty = (
        with_totals(
            await calculation.monte_carlo(system, items, methods, monte_carlo),
            weightings,
            methods,
        )
        if monte_carlo is not None
        else None
    )
    result = ImpactResult(
        product_system=base.name,
        database=base.database,
        methods=methods,
        scores=scores,
        demand=items,
        totals=base_totals,
        credit_loops=credit_loops(base),
        linked_credit_loops=inside,
        credit_inside=list(credit_inside),
        uncertainty=uncertainty,
    )
    for name in variants:
        varied = apply_variant(base, name)
        varied_system = System.of(varied, linked)
        varied_items = demand_of(varied, demand)
        varied_scores = await calculation.scores(varied_system, varied_items, methods)
        varied_totals = totals_of(weightings, methods, varied_scores)
        varied_mc = None
        paired = None
        if monte_carlo is not None and uncertainty is not None:
            varied_mc = with_totals(
                await calculation.monte_carlo(varied_system, varied_items, methods, monte_carlo),
                weightings,
                methods,
            )
            paired = [
                paired_delta(*paired_samples(uncertainty, varied_mc, c))
                for c in range(len(uncertainty.categories))
            ]
        deltas = [v.value - b.value for b, v in zip(scores, varied_scores, strict=True)]
        result.variants.append(
            VariantScores(
                name=name,
                scores=varied_scores,
                deltas=deltas,
                totals=varied_totals,
                total_deltas=total_deltas(base_totals, varied_totals),
                credit_loops=credit_loops(varied),
                linked_credit_loops=inside,
                uncertainty=varied_mc,
                paired_deltas=paired,
            )
        )
    return named_by_store(result, base)


def result_link(
    context: ServerContext,
    system: ProductSystem,
    page: str,
    method_id: str | None = None,
    impact_method: str | None = None,
    variants: Sequence[str] = (),
    demand: list[DemandItem] | None = None,
    variant: str | None = None,
) -> str | None:
    """The result page that reproduces a calculation: the method, the variants and the amount of
    the reference process when the demand is that process alone, in the query parameters the
    page's results editor reads; and `variant`, naming the case or the scenario a decomposition
    or an inventory read."""
    params = [("method_id", method_id), ("impact_method", impact_method)]
    params.extend(("variants", name) for name in variants)
    if (
        demand is not None
        and len(demand) == 1
        and isinstance(demand[0].ref, ForegroundRef)
        and demand[0].ref.code == system.reference_process
    ):
        params.append(("amount", str(demand[0].amount)))
    params.append(("variant", variant))
    given = [(k, v) for k, v in params if v is not None]
    return context.page_link(system.id, f"/results/{page}", given)


async def refuse_stale(
    context: ServerContext, stored: ProductSystem, variants: Sequence[str]
) -> None:
    """StaleScenario for the first named scenario pinned to a base the system has left, naming
    the entry of its log that moved the base."""
    for scenario in stored.scenarios:
        if scenario.name in variants and stale(stored, scenario):
            entry = await moved_by(context.storage, stored.id, scenario.base_hash)
            raise StaleScenario(
                scenario.name,
                scenario.base_hash,
                base_pin(stored),
                None if entry is None else f"entry {entry.seq} ({entry.message})",
            )


async def variant_of(context: ServerContext, stored: ProductSystem, name: str) -> ProductSystem:
    """The system with the named scenario or case applied, refusing a stale scenario by the log
    entry that moved its base."""
    await refuse_stale(context, stored, [name])
    return apply_variant(stored, name)


async def links_behind(stored: ProductSystem, storage: StoragePort) -> list[PinBehind]:
    """The linked systems whose pinned state no longer buys what each now offers."""
    return [
        PinBehind(product_system_id=p.ref.product_system_id, name=p.name, at_hash=pinned(p.ref))
        for p in await held_pins(stored, storage)
        if p.name is not None and p.current != p.at
    ]


async def calculate_impact(
    context: ServerContext,
    product_system_id: str,
    method_id: str | None = None,
    impact_method: str | None = None,
    demand: list[DemandItem] | None = None,
    variants: list[str] | None = None,
    monte_carlo: ImpactMonteCarlo | None = None,
    samples: bool = False,
) -> Answer[ImpactResult]:
    """The characterised impact of a stored product system, its uncertainty and each variant's
    answered without the draws unless `samples` asks for them, with one total per weighting set of
    a family the caller names whole."""
    stored = await context.storage.get_product_system(as_uuid(product_system_id))
    await refuse_stale(context, stored, variants or ())
    linked = await linked_documents(stored, context.storage.get_version)
    base = materialize(stored)
    methods, hint = await methods_for(
        context.inventory, stored.database.name, method_id, impact_method
    )
    weightings = (
        await context.inventory.weighting_sets(stored.database.name, impact_method)
        if impact_method is not None
        else []
    )
    credits = await credits_inside(context.calculation, context.inventory, base, linked, methods)
    result = await impact_of(
        context.calculation,
        base,
        methods,
        demand=demand,
        variants=variants or (),
        monte_carlo=monte_carlo,
        linked=linked,
        weightings=weightings,
        credit_inside=credits,
    )
    result.links_behind = await links_behind(stored, context.storage)
    reading(
        Read(
            label=stored.name,
            base=base,
            linked=linked,
            demand=result.demand,
            quantity=1.0,
            methods=methods,
        )
    )
    if not samples:
        if result.uncertainty is not None:
            result.uncertainty = result.uncertainty.without_samples()
        for variant in result.variants:
            if variant.uncertainty is not None:
                variant.uncertainty = variant.uncertainty.without_samples()
    link = result_link(context, stored, "impact", method_id, impact_method, variants or (), demand)
    unit = None if demand else unit_hint(base, "demand")
    return Answer[ImpactResult](value=result, hint=joined(unit, hint), view_url=link)


async def contributions_of(
    calculation: CalculationPort,
    base: ProductSystem,
    linked: dict[uuid.UUID, ProductSystem],
    method: Method,
    items: list[DemandItem],
    separate: Separate,
    by: Decomposition = "process",
    top_n: int = TOP_N,
    max_level: int = MAX_LEVEL,
    max_nodes: int = MAX_NODES,
    cutoff: float = CUTOFF,
    variant: str | None = None,
    credit_inside: Sequence[str] = (),
) -> ContributionResult:
    """One score of a materialised product system, decomposed along `by`, with the loops holding
    a credit and the case or scenario `variant` names when it decomposed one. A flat list keeps
    the `top_n` largest items whose fraction reaches `cutoff` and says what it leaves out."""
    system = System.of(base, linked)
    named = credit_loops(base)
    inside = linked_credit_loops(linked.values())
    credits = list(credit_inside)
    if by == "process":
        found = await calculation.hotspots(system, items, method, top_n, cutoff)
        value = ContributionResult(
            database=base.database,
            by=by,
            method=method,
            total=found.total,
            processes=found.items,
            cut=found.cut,
            credit_loops=named,
            linked_credit_loops=inside,
            credit_inside=credits,
            variant=variant,
        )
    elif by == "flow":
        flows = await calculation.flow_hotspots(system, items, method, top_n, cutoff)
        value = ContributionResult(
            database=base.database,
            by=by,
            method=method,
            total=flows.total,
            flows=flows.items,
            cut=flows.cut,
            credit_loops=named,
            linked_credit_loops=inside,
            credit_inside=credits,
            variant=variant,
        )
    elif by == "stage":
        parts = await calculation.own_parts(system, items, method, separate)
        avoided = [one for one in parts.avoided if not one.counted]
        avoided_total = (
            Score(
                value=sum(one.score for one in avoided),
                unit=method.unit,
                method_id=method.id,
            )
            if avoided
            else None
        )
        value = ContributionResult(
            database=base.database,
            by=by,
            method=method,
            total=parts.total,
            stages=by_stage(parts, stage_chain(base, linked), cutoff),
            avoided_products=avoided,
            without_avoided=parts.counted if avoided else None,
            avoided_total=avoided_total,
            credit_loops=named,
            linked_credit_loops=inside,
            credit_inside=credits,
            variant=variant,
        )
    else:
        tree = await calculation.contribution_tree(
            system, items, method, max_level, max_nodes, cutoff
        )
        value = ContributionResult(
            database=base.database,
            by=by,
            method=method,
            total=tree.total,
            root=tree.root,
            truncated=tree.truncated,
            credit_loops=named,
            linked_credit_loops=inside,
            credit_inside=credits,
            variant=variant,
        )
    return named_by_store(value, base)


async def contribution_analysis(
    context: ServerContext,
    product_system_id: str,
    by: Decomposition | None = None,
    method_id: str | None = None,
    impact_method: str | None = None,
    demand: list[DemandItem] | None = None,
    top_n: int = TOP_N,
    max_level: int = MAX_LEVEL,
    max_nodes: int = MAX_NODES,
    cutoff: float = CUTOFF,
    variant: str | None = None,
) -> Answer[ContributionResult]:
    stored = await context.storage.get_product_system(as_uuid(product_system_id))
    linked = await linked_documents(stored, context.storage.get_version)
    base = materialize(stored) if variant is None else await variant_of(context, stored, variant)
    chosen = default_decomposition(base, linked) if by is None else by
    method, hint = await one_method(
        context.inventory, stored.database.name, method_id, impact_method
    )
    items = demand_of(base, demand)
    credits = await credits_inside(context.calculation, context.inventory, base, linked, [method])
    value = await contributions_of(
        context.calculation,
        base,
        linked,
        method,
        items,
        Separate(avoided_products=chosen == "stage"),
        chosen,
        top_n,
        max_level,
        max_nodes,
        cutoff,
        variant,
        credits,
    )
    link = result_link(
        context,
        stored,
        DECOMPOSITION_PAGES[chosen],
        method_id,
        impact_method,
        demand=demand,
        variant=variant,
    )
    reading(
        Read(
            label=stored.name,
            base=base,
            linked=linked,
            demand=items,
            quantity=1.0,
            methods=[method],
        )
    )
    unit = None if demand else unit_hint(base, "demand")
    return Answer[ContributionResult](value=value, hint=joined(unit, hint), view_url=link)


async def inventory_of(
    calculation: CalculationPort,
    base: ProductSystem,
    linked: dict[uuid.UUID, ProductSystem],
    items: list[DemandItem],
) -> tuple[InventoryResult, list[InventoryRow]]:
    """Every elementary flow of a materialised product system, with the loops holding a credit
    and the residue the floor set aside."""
    found = await calculation.inventory(System.of(base, linked), items)
    result = InventoryResult(
        database=base.database,
        credit_loops=credit_loops(base),
        floor=found.floor,
        dropped=found.dropped,
        linked_credit_loops=linked_credit_loops(linked.values()),
    )
    return result, found.rows


async def calculate_inventory(
    context: ServerContext,
    product_system_id: str,
    demand: list[DemandItem] | None = None,
    side: Side | None = None,
    order: InventoryOrder = "compartment",
    compartment: str | None = None,
    query: str | None = None,
    limit: Limit = 100,
    cursor: str | None = None,
    variant: str | None = None,
) -> InventoryListing:
    stored = await context.storage.get_product_system(as_uuid(product_system_id))
    linked = await linked_documents(stored, context.storage.get_version)
    base = materialize(stored) if variant is None else await variant_of(context, stored, variant)
    items = demand_of(base, demand)
    result, rows = await inventory_of(context.calculation, base, linked, items)
    page = inventory_page(rows, side, order, compartment, query, limit, page_start(cursor, limit))
    out = listing(page)
    if not page.items and inventory_page(rows, side, order, None, None, 1, 0).items:
        held = {c.name for c in await context.inventory.list_compartments(base.database.name)}
        filters = {"compartment": compartment}
        words = bool(applied_filters(filters)) and bool(
            inventory_page(rows, side, order, None, query, 1, 0).items
        )
        out = listing(
            page,
            stranger("compartment", compartment, base.database.name, "compartments")
            if compartment is not None and compartment not in held
            else empty_search_hint(filters, words, query),
        )
    reading(
        Read(
            label=stored.name,
            base=base,
            linked=linked,
            demand=items,
            quantity=1.0,
            methods=[],
        )
    )
    return InventoryListing(
        database=result.database,
        items=out.items,
        has_more=out.has_more,
        next_cursor=out.next_cursor,
        hint=joined(None if demand else unit_hint(base, "demand"), out.hint),
        view_url=result_link(context, stored, "inventory", demand=demand, variant=variant),
        credit_loops=result.credit_loops,
        linked_credit_loops=result.linked_credit_loops,
        floor=result.floor,
        dropped=result.dropped,
        variant=variant,
    )


def register(server: FastMCP) -> None:
    """Register the three calculation tools, in roster order."""
    server.tool(
        name="calculate_impact",
        annotations=READ,
        tags={COMPUTE},
        description=(
            "The characterised impact of a stored product system. Name one method_id from "
            "search_methods, or one impact_method to score all of its categories. Add "
            "variants to compare scenarios or cases against the base under one seed: each "
            "variant answers its point scores and its deltas, its score less the base's, "
            "method by method, and total_deltas holds how far each total of its weighting "
            "sets moved from the base's. A monte_carlo block adds uncertainty and takes at most "
            f"{MAX_ITERATIONS} draws; start_monte_carlo runs up to {MAX_DRAWS} outside the "
            "call. Under that block a "
            "pair is the base's and the variant's draws at one position, over the first "
            "draws of each up to the shorter run, since each run's own stop rule ends it, "
            "and paired_deltas holds each difference's median, interval and percentage. "
            "samples adds every category's draws to the base's answer and to each variant's; "
            "without it each category carries its summary and a histogram of twenty bins. "
            "methods names every method scored once, and each score, each variant's score and "
            "each uncertainty category names one of them by method_id. Without a demand every "
            "score is for one unit of the reference product, whatever amount its process makes. "
            "A demand on a process "
            "that treats waste is the amount treated, positive. credit_inside names a "
            "treatment whose dataset already credits what it recovers, beside an avoided "
            "product of the same process."
        ),
        app=panel("impact"),
    )(boundary(bound(calculate_impact)))
    server.tool(
        name="contribution_analysis",
        annotations=READ,
        tags={COMPUTE},
        description=(
            "Decompose one impact. by='process' partitions the total over the processes "
            "that emit it, each appearing once. "
            "by='path' nests it under the demanded process along the supply chain that "
            "caused it, with elementary flows itemised at each node. by='flow' partitions "
            "it over the substances emitted or drawn, ranked by characterised score. "
            "by='stage' splits it over the life-cycle stages the processes' life_cycle_stage "
            "metadata names, in the order a walk from the functional unit meets them, processes "
            "of no stage last: each stage holds each of its processes' own part, its direct "
            "emissions and each input's cumulative score, and the stages are what the score is "
            "without its avoided products, which every share and the cut-off are of. The avoided "
            "products are reported separately, by the process that takes each, with its stage, "
            "supplier "
            "and part, and state an amount and no share; the stages and the list add to the "
            "total. Without by it splits by stage where any process names a stage, through "
            "the links too, which is the split the page's cards draw, and by process where none "
            "does. "
            "variant names a case or a scenario to decompose in place of the base. Same "
            f"total every way. by='path' stops at max_level (default {MAX_LEVEL}) and "
            f"max_nodes (default {MAX_NODES}) and folds a branch below cutoff (default "
            f"{CUTOFF}) of the total into a remainder; by='process' and by='flow' answer the "
            f"top_n (default {TOP_N}) largest parts that reach cutoff, and cut says what the "
            "list leaves out: below, the parts under the cut-off, and unlisted, the parts that "
            "reach it past top_n, each counted, with below_burdens and below_credits the sums of "
            "the positive and of the negative scores under the cut-off, and unlisted_burdens and "
            "unlisted_credits those past top_n, so the rows listed plus these four make the "
            "total. Every fraction and share is none "
            "where the total is 0, which nothing is a share of. "
            "method names the method once and total names it by method_id. Example: "
            '{"product_system_id": '
            '"…", "by": "path", "method_id": "m_…", "max_level": 4}.'
        ),
        app=panel("contribution"),
    )(boundary(bound(contribution_analysis)))
    server.tool(
        name="calculate_inventory",
        annotations=READ,
        tags={COMPUTE},
        description=(
            "The life cycle inventory: every elementary flow the demand draws or emits, "
            "with the foreground process that dominates each row. side='input' or "
            "side='output' names one side of the process; without one each row carries its "
            "side and inputs come first. Rows are ordered by compartment then name, or by "
            "order='amount' by falling magnitude, and paged; filter by compartment or by "
            "words in the flow name. contribution_analysis by='flow' ranks them by "
            "characterised score. variant names a case or a scenario to list in place of the "
            "base."
        ),
        app=panel("inventory"),
    )(boundary(bound(calculate_inventory)))
