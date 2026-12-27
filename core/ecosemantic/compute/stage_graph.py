"""A model read as its life-cycle stages and the arrows between them.

Every node is one stage of the product system, in the chain order the graph draws them and the
processes stating no stage last, carrying its score and, over a positive total with no stage below
zero by more than a billionth of it, its share of it. Every arrow is one ordered pair of stages
with a foreground input between them whose amount is not zero. A linked product system is no node:
its score counts in the stage that consumes it, and the graph counts how many such systems the
model draws from.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence

from pydantic import BaseModel

from ecosemantic.compute.labels import separate_label, stage_label
from ecosemantic.compute.stages import NEGLIGIBLE_SHARE, StagePart, StageSplit, stage_keys
from ecosemantic.compute.words import printed_number, printed_share, rendered
from ecosemantic.errors import Invalid
from ecosemantic.model.arrows import linked_code, links
from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.refs import SystemRef
from ecosemantic.model.stages import anchor_stage, documents, stage_chain, stages_shown
from ecosemantic.model.validation import anchors
from ecosemantic.ports.reports import Language
from ecosemantic.ports.types import fraction_of

AMOUNT_DIGITS = 4


class StageNode(BaseModel):
    """One life-cycle stage of a graph: the key its arrows join it by, the label it states,
    whether a process of the system names it, its score, its share of the total as a fraction
    where the graph prints shares and none where it prints amounts, the figure it prints, the
    figure a list prints for it, and whether it is reported separately."""

    key: str
    label: str
    named: bool
    score: float
    share: float | None
    printed: str
    listed: str
    separate: bool = False


class StageArrow(BaseModel):
    """One arrow of a graph: the node that provides and the node that consumes, by their keys."""

    provider: str
    consumer: str


class StageGraph(BaseModel):
    """A model's stages and the arrows between them, the node the reference product stands in,
    how many processes and linked systems it holds, whether the nodes print their share of the
    total rather than their own amount, the node of the avoided products where one stands, and
    the total and its unit."""

    nodes: list[StageNode]
    arrows: list[StageArrow]
    product: str
    avoided: str | None
    processes: int
    linked: int
    shares: bool
    total: float
    unit: str


def _scores(
    parts: Sequence[StagePart],
    named: list[str | None],
    scale: float,
    floor: float,
) -> dict[str | None, float]:
    """Each node's score, the stage's part of the split times the scale, and zero for a
    stage the split holds no part of; a negative part within `floor` of zero is held as zero, the
    solver's rounding being no credit."""
    scores: dict[str | None, float] = dict.fromkeys(named, 0.0)
    for part in parts:
        if part.stage not in scores:
            raise Invalid(
                f"the split holds the stage {part.stage!r} and the system states no process of it"
            )
        score = part.score * scale
        scores[part.stage] += 0.0 if -floor <= score < 0 else score
    return scores


def _node(
    key: str,
    name: str | None,
    score: float,
    total: float,
    shares: bool,
    unit: str,
    language: Language,
    named: bool,
    separate: bool = False,
) -> StageNode:
    """One node, printing its share of a positive total or else its own amount, the unit of which
    the graph states once; a node reported separately prints its amount and names itself reported
    separately, and
    a list prints that amount with the unit in a graph of shares."""
    if separate:
        share = None
        printed = printed_number(score, AMOUNT_DIGITS, language)
        listed = rendered(score, unit, AMOUNT_DIGITS, language) if shares else printed
        label = separate_label(name, language)
    else:
        share = fraction_of(score, total) if shares else None
        printed = (
            printed_share(share, language)
            if share is not None
            else printed_number(score, AMOUNT_DIGITS, language)
        )
        listed = printed
        label = stage_label(name, language)
    return StageNode(
        key=key,
        label=label,
        named=named,
        score=score,
        share=share,
        printed=printed,
        listed=listed,
        separate=separate,
    )


def _arrows(
    system: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    split: StageSplit,
    shown: Mapping[tuple[uuid.UUID, str], frozenset[str | None]],
    keys: Mapping[str | None, str],
    avoided_key: str | None,
    order: dict[str, int],
) -> list[StageArrow]:
    """One arrow per ordered pair of nodes a nonzero foreground input joins, the provider's node
    in the graph's order and then the consumer's; an input inside one node draws none, and so does
    one a linked system provides."""
    pairs: set[tuple[str, str]] = set()
    for doc in documents(system, linked):
        amounts = {
            exchange.id: exchange.amount
            for process in doc.processes
            for exchange in process.exchanges
        }
        for link in links(doc):
            if amounts[link.exchange_id] == 0:
                continue
            provider_stages = shown.get((doc.id, link.provider), frozenset())
            consumer_stages = shown.get((doc.id, link.consumer), frozenset())
            for provider_stage in provider_stages:
                if provider_stage not in keys:
                    continue
                for consumer_stage in consumer_stages:
                    if consumer_stage not in keys:
                        continue
                    provider = keys[provider_stage]
                    consumer = keys[consumer_stage]
                    if provider != consumer:
                        pairs.add((provider, consumer))
    if avoided_key is not None:
        for entry in split.avoided:
            if entry.stage in keys and keys[entry.stage] != avoided_key:
                pairs.add((keys[entry.stage], avoided_key))
    return [
        StageArrow(provider=provider, consumer=consumer)
        for provider, consumer in sorted(pairs, key=lambda pair: (order[pair[0]], order[pair[1]]))
    ]


def _linked(system: ProductSystem) -> int:
    """How many product systems this model draws from."""
    found: set[str] = set()
    for process in system.processes:
        for exchange in process.exchanges:
            if isinstance(exchange.input, SystemRef):
                found.add(linked_code(exchange.input))
    return len(found)


def stage_graph(
    system: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    split: StageSplit,
    unit: str,
    scale: float,
    language: Language,
) -> StageGraph | None:
    """The model as its stages and the arrows between them, and none where no process of the
    system states a stage."""
    chain = stage_chain(system, linked)
    if not chain:
        return None
    shown = stages_shown(system, linked)
    parts = [*split.counted, *split.separate]
    parts_by_stage = {part.stage: part for part in parts}
    avoided_part = split.separate[-1] if split.avoided and split.separate else None
    avoided_stage = None if avoided_part is None else avoided_part.stage
    named: list[str | None] = [
        stage for stage in chain if stage in parts_by_stage and stage != avoided_stage
    ]
    if None in parts_by_stage:
        named.append(None)
    if avoided_stage is not None:
        named.append(avoided_stage)
    model_named = {stage for stage in chain if stage is not None}
    ordered = [parts_by_stage[name] for name in named]
    keys = stage_keys(ordered)
    total = split.total * scale
    scores = _scores(ordered, named, scale, NEGLIGIBLE_SHARE * abs(total))
    separate_stages = {part.stage for part in split.separate}
    counted = [name for name in named if name not in separate_stages]
    shares = total > 0 and all(scores[name] >= 0 for name in counted)
    nodes = [
        _node(
            keys[name],
            name,
            scores[name],
            total,
            shares,
            unit,
            language,
            name in model_named,
            name in separate_stages,
        )
        for name in named
    ]
    anchored = anchors(system)
    if not anchored:
        raise Invalid(f"the system {system.name!r} anchors no process stating a stage")
    product_stage = anchor_stage(system, linked)
    if product_stage not in keys:
        raise Invalid(f"the system {system.name!r} anchors no process stating a stage")
    product = keys[product_stage]
    order = {key: index for index, key in enumerate(keys.values())}
    avoided_key = keys[avoided_stage] if avoided_stage is not None else None
    return StageGraph(
        nodes=nodes,
        arrows=_arrows(system, linked, split, shown, keys, avoided_key, order),
        product=product,
        avoided=avoided_key,
        processes=len(system.processes),
        linked=_linked(system),
        shares=shares,
        total=total,
        unit=unit,
    )
