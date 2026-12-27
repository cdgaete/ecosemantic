"""What a chat's panel is handed beside a tool's result: the place the server answers from,
whether the place keeps reports, the words that name the result to an agent, the body it draws and
the call that answers its next page."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from mcp.types import CallToolRequestParams
from pydantic import BaseModel, JsonValue

from ecosemantic.compute.labels import column_labels, full_label
from ecosemantic.compute.links import linked_credit_loops, pins
from ecosemantic.compute.panels import (
    Body,
    DemandLine,
    Listed,
    caveat_warnings,
    comparison_body,
    contribution_body,
    impact_body,
    inventory_body,
    per_line,
    warnings_of,
    with_places,
)
from ecosemantic.compute.reports import Comparison, HydratedReport
from ecosemantic.compute.results import ContributionResult, ImpactResult, PinBehind
from ecosemantic.mcp.calculation import InventoryListing, links_behind
from ecosemantic.mcp.callers import reached
from ecosemantic.mcp.calls import Read, current
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.door import Door
from ecosemantic.mcp.envelopes import Answer
from ecosemantic.mcp.panels import CARRIED_BY, PANEL_KEY
from ecosemantic.mcp.treatments import credits_inside
from ecosemantic.model.entities import Method, ProductSystem, Side, state_of
from ecosemantic.model.refs import BackgroundRef, DemandItem, ForegroundRef, SystemRef
from ecosemantic.model.validation import credit_loops
from ecosemantic.ports.types import InventoryOrder


class Again(BaseModel):
    """The call that answers the next page of a listing, its cursor set."""

    name: str
    arguments: dict[str, JsonValue]


class Panel(BaseModel):
    """Where an answer came from, whether that place keeps reports, the words naming the result
    to an agent, the body it draws and the call that answers its next page."""

    place: str
    reports: bool
    result: str | None
    body: Body | None
    again: Again | None


def _case(variant: str | None) -> str:
    """The words naming a case: its variant, or the base case."""
    return "Base case" if variant is None else variant


def _system(name: str, system_id: uuid.UUID, content_hash: str) -> str:
    """A product system named by its name, id and content hash."""
    return f"{name} (product system {system_id}, hash {content_hash})"


def _identified(
    system_id: uuid.UUID | None, content_hash: str | None, what: str
) -> tuple[uuid.UUID, str]:
    """The id and hash a result names, or RuntimeError where it names none."""
    if system_id is None or content_hash is None:
        raise RuntimeError(f"a {what} answer names no stored product system")
    return system_id, content_hash


def result_words(answer: object, reads: Sequence[Read]) -> str | None:
    """The words naming a tool's answer to an agent, or none for a report."""
    if isinstance(answer, InventoryListing):
        if not reads:
            raise RuntimeError("an inventory answer names no product system")
        read = reads[0]
        named = _system(read.label, read.base.id, state_of(read.base))
        return f"the inventory of {named}, case {_case(answer.variant)}"
    if not isinstance(answer, Answer):
        raise RuntimeError(f"no panel names an answer of {type(answer).__name__}")
    value = answer.value
    if isinstance(value, ImpactResult):
        system_id, content_hash = _identified(value.product_system_id, value.at_hash, "impact")
        method = (
            full_label(value.methods[0])
            if len(value.methods) == 1
            else value.methods[0].impact_method
        )
        cases = ", ".join(["Base case", *(variant.name for variant in value.variants)])
        named = _system(value.product_system, system_id, content_hash)
        return f"the impact of {named} by {method}, case {cases}"
    if isinstance(value, ContributionResult):
        system_id, content_hash = _identified(
            value.product_system_id, value.at_hash, "contribution"
        )
        if not reads:
            raise RuntimeError("a contribution answer names no stored product system")
        named = _system(reads[0].label, system_id, content_hash)
        return (
            f"the contribution by {value.by} to the impact of {named} by "
            f"{full_label(value.method)}, case {_case(value.variant)}"
        )
    if isinstance(value, Comparison):
        methods = "; ".join(column.label for column in value.table.columns)
        sources = "; ".join(
            f"{source.label} (product system {source.product_system_id}, hash "
            f"{source.content_hash}, case {_case(source.variant)})"
            for source in value.sources
        )
        return f"the comparison by {methods} of {sources}"
    if isinstance(value, HydratedReport):
        return None
    raise RuntimeError(f"no panel names an answer of {type(value).__name__}")


async def demand_lines(
    context: ServerContext, system: ProductSystem, demand: Sequence[DemandItem]
) -> list[DemandLine]:
    """What each demanded item asks of, by the system's process or the inventory's background
    dataset."""
    lines: list[DemandLine] = []
    for item in demand:
        ref = item.ref
        if isinstance(ref, ForegroundRef):
            process = system.process(ref.code)
            lines.append(
                DemandLine(
                    amount=item.amount,
                    unit=process.unit,
                    product=process.reference_product,
                    treated=process.treats_waste,
                )
            )
        elif isinstance(ref, BackgroundRef):
            background = await context.inventory.get_process(ref)
            lines.append(
                DemandLine(
                    amount=item.amount,
                    unit=background.unit,
                    product=background.reference_product,
                    treated=background.treats_waste,
                )
            )
        else:
            raise RuntimeError(f"no demand line names a reference of {type(ref).__name__}")
    return lines


def _text_argument(arguments: Mapping[str, JsonValue], name: str) -> str | None:
    """A call's string argument under this name, and none where it states none."""
    held = arguments.get(name)
    if held is None:
        return None
    if not isinstance(held, str):
        raise RuntimeError(f"the {name} argument is no text")
    return held


def _side_argument(arguments: Mapping[str, JsonValue]) -> Side | None:
    """A call's side argument, and none where it names neither side."""
    held = _text_argument(arguments, "side")
    if held is None:
        return None
    if held != "input" and held != "output":
        raise RuntimeError(f"the side argument {held!r} names no side")
    return held


def _order_argument(arguments: Mapping[str, JsonValue]) -> InventoryOrder:
    """A call's order argument, the default the tool states laid over the caller's arguments."""
    held = _text_argument(arguments, "order")
    if held != "compartment" and held != "amount":
        raise RuntimeError(f"the order argument {held!r} names no inventory order")
    return held


async def _comparison_warnings(reads: Sequence[Read], context: ServerContext) -> list[str]:
    """The warnings a comparison carries: each method's caveat once first, then each read's
    warnings after its label."""
    methods: list[Method] = []
    seen: set[str] = set()
    for read in reads:
        for method in read.methods:
            if method.id not in seen:
                seen.add(method.id)
                methods.append(method)
    sentences = caveat_warnings(methods, column_labels(methods), len(methods) > 1)
    behind_by_links: dict[frozenset[SystemRef], list[PinBehind]] = {}
    for read in reads:
        inside = (
            await credits_inside(
                context.calculation,
                context.inventory,
                read.base,
                read.linked,
                read.methods,
            )
            if read.methods
            else []
        )
        links = frozenset(pins(read.base))
        if links not in behind_by_links:
            behind_by_links[links] = await links_behind(read.base, context.storage)
        behind = behind_by_links[links]
        found = warnings_of(
            credit_loops(read.base),
            linked_credit_loops(read.linked.values()),
            inside,
            behind,
            "en",
        )
        sentences.extend(f"{read.label}: {sentence}" for sentence in found)
    return sentences


def _comparison_families(value: Comparison, reads: Sequence[Read]) -> list[str]:
    """The family of each column's method, once each, in the columns' order."""
    methods = [method for read in reads for method in read.methods]
    families: list[str] = []
    for column in value.table.columns:
        for method in methods:
            if method.id == column.key or method.spec == column.key:
                if method.impact_method not in families:
                    families.append(method.impact_method)
                break
    return families


async def _comparison_demands(
    reads: Sequence[Read], context: ServerContext
) -> list[list[DemandLine]]:
    """What each read asks, each amount times the read's quantity."""
    demands: list[list[DemandLine]] = []
    for read in reads:
        lines = await demand_lines(context, read.base, read.demand)
        demands.append(
            [
                DemandLine(
                    amount=line.amount * read.quantity,
                    unit=line.unit,
                    product=line.product,
                    treated=line.treated,
                )
                for line in lines
            ]
        )
    return demands


async def drawn(
    answer: object,
    arguments: Mapping[str, JsonValue],
    reads: Sequence[Read],
    context: ServerContext,
) -> Body | None:
    """The panel body a tool's answer draws, and none for a tool whose panel draws its own
    answer."""
    if isinstance(answer, InventoryListing):
        if not reads:
            raise RuntimeError("an inventory answer names no stored product system")
        read = reads[0]
        per = per_line(await demand_lines(context, read.base, read.demand), "en")
        behind = await links_behind(read.base, context.storage)
        warnings = warnings_of(
            answer.credit_loops,
            answer.linked_credit_loops,
            [],
            behind,
            "en",
        )
        listed = Listed(
            order=_order_argument(arguments),
            side=_side_argument(arguments),
            compartment=_text_argument(arguments, "compartment"),
            query=_text_argument(arguments, "query"),
            variant=answer.variant,
            more=answer.has_more,
        )
        return inventory_body(
            read.label,
            per,
            answer.database.name,
            answer.items,
            listed,
            warnings,
            "en",
        )
    if not isinstance(answer, Answer):
        raise RuntimeError(f"no panel names an answer of {type(answer).__name__}")
    value = answer.value
    if isinstance(value, ImpactResult):
        if not reads:
            raise RuntimeError("an impact answer names no stored product system")
        read = reads[0]
        per = per_line(await demand_lines(context, read.base, read.demand), "en")
        return impact_body(value.product_system, per, value, "en")
    if isinstance(value, ContributionResult):
        if not reads:
            raise RuntimeError("a contribution answer names no stored product system")
        read = reads[0]
        per = per_line(await demand_lines(context, read.base, read.demand), "en")
        behind = await links_behind(read.base, context.storage)
        named = await context.inventory.list_locations(value.database.name)
        placed = with_places(value, {place.code: place.name for place in named})
        return contribution_body(read.label, per, placed, behind, "en")
    if isinstance(value, Comparison):
        warnings = await _comparison_warnings(reads, context)
        families = _comparison_families(value, reads)
        demands = await _comparison_demands(reads, context)
        return comparison_body(
            value,
            families,
            "en",
            warnings=warnings,
            demands=demands,
        )
    if isinstance(value, HydratedReport):
        return None
    raise RuntimeError(f"no panel names an answer of {type(value).__name__}")


def _again_of(answer: object, arguments: Mapping[str, JsonValue]) -> Again | None:
    """The call answering the next page of an inventory with more, and none otherwise."""
    if not isinstance(answer, InventoryListing) or not answer.has_more:
        return None
    if answer.next_cursor is None:
        raise RuntimeError("an inventory page holding more names no next cursor")
    return Again(
        name="calculate_inventory",
        arguments={**arguments, "cursor": answer.next_cursor},
    )


class Drawing(Middleware):
    """Writes the panel of a carried tool into the metadata of its result: the place the door
    serves, whether it keeps reports, the words naming the answer, the body it draws and the call
    that answers its next page."""

    def __init__(self, door: Door) -> None:
        self.door = door

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        result = await call_next(context)
        call = current()
        if call is None:
            raise RuntimeError("a tool call answered outside a call in progress")
        if context.message.name not in CARRIED_BY.values():
            return result
        caller_arguments = dict(context.message.arguments or {})
        served = context.fastmcp_context
        if served is None:
            raise RuntimeError("a tool call arrived without its server context")
        tool = await served.fastmcp.get_tool(context.message.name)
        if tool is None:
            raise RuntimeError(f"no tool {context.message.name!r} names a panel")
        properties = tool.parameters.get("properties", {})
        defaults: dict[str, JsonValue] = {
            name: schema["default"] for name, schema in properties.items() if "default" in schema
        }
        arguments = {**defaults, **caller_arguments}
        panel = Panel(
            place=self.door.place(reached()),
            reports=self.door.reports,
            result=result_words(call.answer, call.read),
            body=await drawn(call.answer, arguments, call.read, call.context),
            again=_again_of(call.answer, caller_arguments),
        )
        result.meta = {**(result.meta or {}), PANEL_KEY: panel.model_dump(mode="json")}
        return result
