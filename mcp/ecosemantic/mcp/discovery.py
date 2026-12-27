"""The discovery tools: what a background database holds and what it is called."""

from __future__ import annotations

from typing import Literal, assert_never

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from ecosemantic.compute.labels import short_label
from ecosemantic.errors import Invalid
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import READ
from ecosemantic.mcp.envelopes import (
    Answer,
    Listing,
    applied_filters,
    bound,
    boundary,
    empty_search_hint,
    families_hint,
    listing,
    stranger,
)
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, Database, ElementaryFlowRef
from ecosemantic.ports.search import NO_TERM, has_term, require_term
from ecosemantic.ports.types import (
    BackgroundProcess,
    ElementaryFlow,
    ElementaryFlowHit,
    Factor,
    FlowType,
    Limit,
    Page,
    ProcessHit,
    Side,
)

VocabularyKind = Literal[
    "units", "locations", "compartments", "impact_methods", "impact_categories"
]

NO_DATABASE = (
    "No background database is installed; list_sources names the sources one installs from and "
    "what each needs, and install_database installs one."
)


class Term(BaseModel):
    """One entry of a database's vocabulary."""

    value: str
    detail: str | None = None


class LabelledMethod(Method):
    """An impact method with the short label a person picks it by."""

    short_label: str


class MethodListing(Listing[LabelledMethod]):
    """One page of impact methods, each with the short label it is picked by, and with each method
    family among the hits to the names of its weighting sets, in the bundle's order of them, none
    where the bundle names none."""

    weighting_sets: dict[str, list[str | None]] = Field(default_factory=dict)

    @classmethod
    def weighted(
        cls, page: Listing[LabelledMethod], weighting_sets: dict[str, list[str | None]]
    ) -> MethodListing:
        """The methods of a page with their families' weighting sets beside them."""
        return cls(**page.model_dump(), weighting_sets=weighting_sets)


class FactorListing(Listing[Factor]):
    """One page of a category's factors, each with the factor applied in calculation and the
    publisher's value, and the category's direction and caveat once above its rows."""

    direction: Side | None
    caveat: str | None


async def list_databases(context: ServerContext) -> Answer[list[Database]]:
    """The background databases this server serves, with the hint that leads an engine serving
    none to the sources it installs one from."""
    databases = await context.inventory.list_databases()
    return Answer[list[Database]](value=databases, hint=None if databases else NO_DATABASE)


async def strange_compartments(
    context: ServerContext, database: str, compartment: str | None, sub_compartment: str | None
) -> list[str]:
    """What a search is told of a compartment and a sub-compartment the database's flows are not
    filed under, each when it is given."""
    held = await context.inventory.list_compartments(database)
    found = []
    if compartment is not None and compartment not in {c.name for c in held}:
        found.append(stranger("compartment", compartment, database, "compartments"))
    if sub_compartment is not None and sub_compartment not in {
        sub.name for c in held for sub in c.sub_compartments
    }:
        found.append(stranger("sub_compartment", sub_compartment, database, "compartments"))
    return found


async def search_processes(
    context: ServerContext,
    database: str,
    query: str,
    location: str | None = None,
    unit: str | None = None,
    limit: Limit = 20,
    cursor: str | None = None,
) -> Listing[ProcessHit]:
    require_term(query)
    page = await context.search.processes(database, query, location, unit, limit, cursor)
    if page.items:
        return listing(page)
    strangers = []
    if location is not None and location not in {
        found.code for found in await context.inventory.list_locations(database)
    }:
        strangers.append(stranger("location", location, database, "locations"))
    if unit is not None and unit not in await context.inventory.list_units(database):
        strangers.append(stranger("unit", unit, database, "units"))
    if strangers:
        return listing(page, "; ".join(strangers))
    filters = {"location": location, "unit": unit}
    words = bool(applied_filters(filters)) and bool(
        (await context.search.processes(database, query, None, None, 1, None)).items
    )
    return listing(page, empty_search_hint(filters, words, query))


async def search_elementary_flows(
    context: ServerContext,
    database: str,
    query: str,
    compartment: str | None = None,
    sub_compartment: str | None = None,
    flow_type: FlowType | None = None,
    unit: str | None = None,
    limit: Limit = 20,
    cursor: str | None = None,
) -> Listing[ElementaryFlowHit]:
    database = (await context.inventory.get_database(database)).name
    require_term(query)
    page = await context.search.elementary_flows(
        database, query, compartment, sub_compartment, flow_type, unit, limit, cursor
    )
    if page.items:
        return listing(page)
    strangers = await strange_compartments(context, database, compartment, sub_compartment)
    if strangers:
        return listing(page, "; ".join(strangers))
    filters = {
        "compartment": compartment,
        "sub_compartment": sub_compartment,
        "flow_type": flow_type,
        "unit": unit,
    }
    words = bool(applied_filters(filters)) and bool(
        (
            await context.search.elementary_flows(database, query, None, None, None, None, 1, None)
        ).items
    )
    return listing(page, empty_search_hint(filters, words, query))


async def search_methods(
    context: ServerContext,
    database: str,
    query: str,
    limit: Limit = 20,
    cursor: str | None = None,
) -> MethodListing:
    """A page of a database's impact methods, each hit labelled by the short name it is picked
    by; a query that has no term, or matches nothing, is told the names to search."""
    if not has_term(query):
        families = await _method_families(context, database)
        raise Invalid(f"{NO_TERM}; {families_hint(database, list(families))}")
    page = await context.search.methods(database, query, limit, cursor)
    labelled = Page[LabelledMethod](
        items=[
            LabelledMethod(**one.model_dump(), short_label=short_label(one)) for one in page.items
        ],
        has_more=page.has_more,
        next_cursor=page.next_cursor,
        total=page.total,
        previous_cursor=page.previous_cursor,
    )
    weightings = {
        family: [
            weighting.name for weighting in await context.inventory.weighting_sets(database, family)
        ]
        for family in sorted({method.impact_method for method in page.items})
    }
    if not page.items:
        families = await _method_families(context, database)
        hint = f"no method matches {query!r}; {families_hint(database, list(families))}"
        return MethodListing.weighted(listing(labelled, hint), weightings)
    return MethodListing.weighted(listing(labelled), weightings)


async def list_factors(
    context: ServerContext,
    database: str,
    method_id: str,
    query: str | None = None,
    limit: Limit = 20,
    cursor: str | None = None,
) -> FactorListing:
    """One page of a category's characterisation factors, with the category's direction and
    caveat."""
    method = await context.inventory.resolve_method(database, method_id)
    page = await context.inventory.factors(database, method.id, query, limit, cursor)
    return FactorListing(
        **listing(page).model_dump(),
        direction=method.direction,
        caveat=method.caveat,
    )


async def get_background_process(
    context: ServerContext, database: str, process_id: str, exchanges: bool = False
) -> Answer[BackgroundProcess]:
    ref = BackgroundRef(database=database, id=process_id)
    return Answer[BackgroundProcess](
        value=await context.inventory.get_process(ref, exchanges=exchanges)
    )


async def get_elementary_flow(
    context: ServerContext, database: str, flow_id: str
) -> Answer[ElementaryFlow]:
    found = await context.inventory.get_database(database)
    ref = ElementaryFlowRef(database=found.elementary_flows, id=flow_id)
    return Answer[ElementaryFlow](value=await context.inventory.get_elementary_flow(ref))


async def _method_families(context: ServerContext, database: str) -> dict[str, int]:
    """A database's impact method families by name, each with how many methods it holds."""
    counts: dict[str, int] = {}
    for method in await context.inventory.list_methods(database):
        counts[method.impact_method] = counts.get(method.impact_method, 0) + 1
    return dict(sorted(counts.items()))


async def list_vocabulary(
    context: ServerContext, database: str, kind: VocabularyKind
) -> Answer[list[Term]]:
    match kind:
        case "units":
            terms = [Term(value=u) for u in await context.inventory.list_units(database)]
        case "locations":
            terms = [
                Term(value=location.code, detail=location.name)
                for location in await context.inventory.list_locations(database)
            ]
        case "compartments":
            terms = []
            for compartment in await context.inventory.list_compartments(database):
                terms.append(Term(value=compartment.name, detail=f"{compartment.flow_count} flows"))
                terms += [
                    Term(value=f"{compartment.name}/{sub.name}")
                    for sub in compartment.sub_compartments
                ]
        case "impact_methods":
            terms = []
            for name, n in (await _method_families(context, database)).items():
                sets = [
                    weighting.name or "an unnamed set"
                    for weighting in await context.inventory.weighting_sets(database, name)
                ]
                counted = f"{n} method" if n == 1 else f"{n} methods"
                detail = f"{counted}; weighting sets: {'; '.join(sets)}" if sets else counted
                terms.append(Term(value=name, detail=detail))
        case "impact_categories":
            seen: list[str] = []
            for method in await context.inventory.list_methods(database):
                pair = f"{method.impact_method} > {method.impact_category}"
                if pair not in seen:
                    seen.append(pair)
            terms = [Term(value=pair) for pair in seen]
        case _:
            assert_never(kind)
    return Answer[list[Term]](value=terms)


def register(server: FastMCP) -> None:
    """Register the eight discovery tools, in roster order."""
    server.tool(
        name="list_databases",
        annotations=READ,
        description=(
            "The background databases this server serves: name, scheme, version, system model, "
            "and the elementary_flows database that flow refs carry."
        ),
    )(boundary(bound(list_databases)))
    server.tool(
        name="search_processes",
        annotations=READ,
        description=(
            "Search a background database for unit processes by name and reference product. "
            "Each hit says in treats_waste whether the process treats a waste (send to it "
            "with type waste) or makes a product (take from it with type product), which its "
            "name may not. category is where the publisher files the dataset, null where it "
            "files it under codes alone: read it before choosing among hits named alike. For a "
            "grid's electricity search its market, its consumption mix or its supply mix; a hit "
            "filed under one class of plant, such as COAL, GAS or MIXED, is not the grid. "
            "Returns a page; pass next_cursor "
            "to continue. location matches an exact code, such "
            "as CH, RER or GLO, never a region that holds it: list_vocabulary with kind "
            "'locations' lists the codes, and get_background_process answers a dataset's "
            'comment, where its geography is qualified. Example: {"database": '
            '"ecoinvent-3.12-cutoff", "query": "electricity high voltage", '
            '"location": "CL"}.'
        ),
    )(boundary(bound(search_processes)))
    server.tool(
        name="search_elementary_flows",
        annotations=READ,
        description=(
            "Search elementary flows by name, compartment or CAS. database is the background "
            "database or its elementary_flows database; the hits are the same."
        ),
    )(boundary(bound(search_elementary_flows)))
    server.tool(
        name="search_methods",
        annotations=READ,
        description=(
            "Search a database's impact assessment methods by words in their names. Each hit "
            "carries an id; calculate_impact takes the id, never the specification string. "
            "list_vocabulary names every impact method family and every category. Pass "
            "next_cursor to continue."
        ),
    )(boundary(bound(search_methods)))
    server.tool(
        name="list_factors",
        annotations=READ,
        description=(
            "One category's characterisation factors, each with the factor applied in "
            "calculation and the publisher's value, which differ in sign where the category's "
            "direction opposes the flow's side; the category's direction and caveat are stated "
            "once. method_id is the id search_methods answers; pass next_cursor to continue."
        ),
    )(boundary(bound(list_factors)))
    server.tool(
        name="get_background_process",
        annotations=READ,
        description=(
            "One background process by its native id, saying whether it treats waste. With "
            "exchanges, every exchange of the dataset: its type, product, waste, elementary or "
            "production, its flow and its supplier apart, whether it is the dataset's own "
            "reference, and, for an input the install cut off, the reason it carries and no "
            "input. An amount that runs against its supplier is negative there, the "
            "publisher's credit or correction."
        ),
    )(boundary(bound(get_background_process)))
    server.tool(
        name="get_elementary_flow",
        annotations=READ,
        description=(
            "One elementary flow by its id, with compartment, unit, CAS and synonyms. database "
            "is the background database or its elementary_flows database."
        ),
    )(boundary(bound(get_elementary_flow)))
    server.tool(
        name="list_vocabulary",
        annotations=READ,
        description=(
            "A database's controlled vocabulary: units, locations, compartments, "
            "impact_methods or impact_categories. Use it to find the exact spelling a filter "
            "or calculate_impact takes."
        ),
    )(boundary(bound(list_vocabulary)))
