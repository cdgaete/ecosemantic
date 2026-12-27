"""The life-cycle stage a process states, and the order a product system's stages come in."""

from __future__ import annotations

import uuid
from collections import deque
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from pydantic import JsonValue

from ecosemantic.model.arrows import links
from ecosemantic.model.entities import Process, ProductSystem
from ecosemantic.model.refs import ForegroundRef, SystemRef
from ecosemantic.model.validation import anchors

Node = tuple[uuid.UUID, str]


@dataclass(frozen=True)
class SharedTaking:
    """A linked system holding a named stage, and a process that takes it otherwise."""

    system: str
    stage: str
    taker: str


def stage_of(process: Process) -> str | None:
    """The stage the process states, unchanged, or None when it states none. A stage that is
    not a string, or holds no character but space, is none."""
    stage: JsonValue = process.metadata["life_cycle_stage"]
    if isinstance(stage, str) and stage.strip():
        return stage
    return None


def documents(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem]
) -> list[ProductSystem]:
    """The system and the systems it links, each once, linked systems ordered by id."""
    others = sorted(linked.values(), key=lambda doc: str(doc.id))
    return [system, *[doc for doc in others if doc.id != system.id]]


def _taking(docs: list[ProductSystem]) -> dict[uuid.UUID, list[Node]]:
    """The process nodes that take each linked system through an input of its reference
    product, in document order."""
    by_id = {doc.id for doc in docs}
    found: dict[uuid.UUID, list[Node]] = {}
    for doc in docs:
        for process in doc.processes:
            node = (doc.id, process.code)
            for exchange in process.exchanges:
                if exchange.avoided:
                    continue
                ref = exchange.input
                if isinstance(ref, SystemRef) and ref.product_system_id in by_id:
                    taking = found.setdefault(ref.product_system_id, [])
                    if node not in taking:
                        taking.append(node)
    return found


def passing(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem]
) -> frozenset[uuid.UUID]:
    """The ids of the documents whose own stages show: the system itself, and each linked one
    taken by at least one process of a passing document that states no stage."""
    docs = documents(system, linked)
    by_id = {doc.id: doc for doc in docs}
    passed = {system.id}
    changed = True
    while changed:
        changed = False
        for doc in docs:
            if doc.id not in passed:
                continue
            for process in doc.processes:
                if stage_of(process) is not None:
                    continue
                for exchange in process.exchanges:
                    if exchange.avoided:
                        continue
                    ref = exchange.input
                    if (
                        isinstance(ref, SystemRef)
                        and ref.product_system_id in by_id
                        and ref.product_system_id not in passed
                    ):
                        passed.add(ref.product_system_id)
                        changed = True
    return frozenset(passed)


def stages_shown(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem]
) -> dict[Node, frozenset[str | None]]:
    """Every stage a process shows at: a process of the system at its own stage alone, a process
    of a linked system at each stage its takers show at, its own where a taker shows none, empty
    where nothing takes it."""
    docs = documents(system, linked)
    taking = _taking(docs)
    own: dict[Node, str | None] = {
        (doc.id, process.code): stage_of(process) for doc in docs for process in doc.processes
    }
    shown: dict[Node, set[str | None]] = {node: set() for node in own}
    for process in docs[0].processes:
        node = (docs[0].id, process.code)
        shown[node].add(own[node])
    changed = True
    while changed:
        changed = False
        for doc in docs[1:]:
            consumers = taking.get(doc.id, [])
            if not consumers:
                continue
            for process in doc.processes:
                node = (doc.id, process.code)
                additions = {
                    own[node] if stage is None else stage
                    for consumer in consumers
                    for stage in shown.get(consumer, ())
                }
                if not additions <= shown[node]:
                    shown[node].update(additions)
                    changed = True
    return {node: frozenset(stages) for node, stages in shown.items()}


def stages_through(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem]
) -> dict[Node, str | None]:
    """The one stage every process of the system and the systems it links shows at, and None
    where it shows at several or none."""
    return {
        node: next(iter(stages)) if len(stages) == 1 else None
        for node, stages in stages_shown(system, linked).items()
    }


def stage_order(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem] | None = None
) -> list[str]:
    """Every named stage of the system and its links, each once, in the order the walk from the
    system's anchors meets the processes carrying them, the processes the walk misses following
    in document order."""
    linked_map = {} if linked is None else linked
    shown = stages_shown(system, linked_map)
    docs = documents(system, linked_map)
    by_id = {doc.id: doc for doc in docs}
    order: list[str] = []
    seen: set[Node] = set()

    def record(node: Node) -> None:
        for stage in sorted(stage for stage in shown.get(node, ()) if stage is not None):
            if stage not in order:
                order.append(stage)

    queue: deque[Node] = deque((system.id, code) for code in anchors(system))
    while queue:
        node = queue.popleft()
        doc = by_id.get(node[0])
        if doc is None or node in seen:
            continue
        process = next((one for one in doc.processes if one.code == node[1]), None)
        if process is None:
            continue
        seen.add(node)
        record(node)
        for exchange in process.exchanges:
            ref = exchange.input
            if isinstance(ref, ForegroundRef):
                queue.append((doc.id, ref.code))
            elif isinstance(ref, SystemRef):
                if exchange.avoided:
                    continue
                target = by_id.get(ref.product_system_id)
                if target is not None:
                    queue.extend((target.id, code) for code in anchors(target))
    for doc in docs:
        for process in doc.processes:
            record((doc.id, process.code))
    return order


def card_stages(system: ProductSystem) -> dict[str, str | None]:
    """The stage every card of a drawing belongs to: a process's own, and a linked system's the
    one its consuming processes share, None when they share none or hold several."""
    found: dict[str, str | None] = {p.code: stage_of(p) for p in system.processes}
    consumers: dict[str, list[str]] = {}
    for arrow in links(system):
        consumers.setdefault(arrow.provider, []).append(arrow.consumer)
    by_code = {p.code: p for p in system.processes}
    for provider, taking in consumers.items():
        if provider in found:
            continue
        held = {stage_of(by_code[code]) for code in taking}
        found[provider] = held.pop() if len(held) == 1 else None
    return found


def _anchor_in(
    doc: ProductSystem, by_id: Mapping[uuid.UUID, ProductSystem], seen: set[uuid.UUID]
) -> str | None:
    """The stage of the doc's anchor, following the links an unstaged anchor takes at every
    depth when the anchor itself states none."""
    if doc.id in seen:
        return None
    seen.add(doc.id)
    for code in anchors(doc):
        process = doc.process(code)
        stage = stage_of(process)
        if stage is not None:
            return stage
        for exchange in process.exchanges:
            ref = exchange.input
            if not isinstance(ref, SystemRef) or exchange.avoided:
                continue
            target = by_id.get(ref.product_system_id)
            if target is None:
                continue
            found = _anchor_in(target, by_id, seen)
            if found is not None:
                return found
    return None


def anchor_stage(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem] | None = None
) -> str | None:
    """The stage the system's anchor states, following the anchors of the linked systems it
    takes where it states none, at every depth."""
    linked_map = {} if linked is None else linked
    by_id = {doc.id: doc for doc in documents(system, linked_map)}
    return _anchor_in(system, by_id, set())


def stage_bands(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem] | None = None
) -> dict[str, int]:
    """Each stage's band, counted from the right: the functional unit's stage holds band zero and
    every next band to its left is the stage carrying the fewest arrows into the stages still
    unplaced, ties by `stage_order`."""
    linked_map = {} if linked is None else linked
    order = stage_order(system, linked_map)
    through = stages_through(system, linked_map)
    into: dict[tuple[str, str], int] = {}
    for doc in documents(system, linked_map):
        for process in doc.processes:
            consumer = through.get((doc.id, process.code))
            for exchange in process.exchanges:
                if not isinstance(exchange.input, ForegroundRef):
                    continue
                provider = through.get((doc.id, exchange.input.code))
                if provider is None or consumer is None or provider == consumer:
                    continue
                into[provider, consumer] = into.get((provider, consumer), 0) + 1
    bands: dict[str, int] = {}
    remaining = set(order)
    unit = anchor_stage(system, linked_map)
    if unit is not None:
        bands[unit] = 0
        remaining.discard(unit)

    def into_rest(stage: str) -> int:
        return sum(n for (a, b), n in into.items() if a == stage and b in remaining)

    while remaining:
        chosen = min(remaining, key=lambda stage: (into_rest(stage), order.index(stage)))
        remaining.discard(chosen)
        bands[chosen] = len(bands)
    return bands


def stage_chain(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem] | None = None
) -> list[str]:
    """The named stages ordered from the highest band to band zero, so the chain reads left to
    right as the graph draws it and ends with the reference product's stage."""
    bands = stage_bands(system, linked)
    return sorted(stage_order(system, linked), key=lambda stage: bands[stage], reverse=True)


def shared_taking(
    system: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    stages: Collection[str],
    avoided_products: bool,
) -> SharedTaking | None:
    """The named stage of a linked system that another taking shows elsewhere or credits, and
    None where every named stage can be left out."""
    docs = documents(system, linked)
    by_id = {doc.id: doc for doc in docs}
    named = set(stages)
    shown = stages_shown(system, linked)

    def elsewhere(node: Node) -> bool:
        return any(stage not in named for stage in shown.get(node, frozenset()))

    def systems_taken(doc: ProductSystem) -> list[uuid.UUID]:
        return [
            exchange.input.product_system_id
            for process in doc.processes
            for exchange in process.exchanges
            if isinstance(exchange.input, SystemRef)
        ]

    credited: set[uuid.UUID] = set()
    credited_by: dict[uuid.UUID, Process] = {}
    if not avoided_products:
        for doc in docs:
            for process in doc.processes:
                node = (doc.id, process.code)
                if not elsewhere(node):
                    continue
                for exchange in process.exchanges:
                    ref = exchange.input
                    if not exchange.avoided or not isinstance(ref, SystemRef):
                        continue
                    pending = [ref.product_system_id]
                    while pending:
                        target_id = pending.pop()
                        if target_id in credited:
                            continue
                        credited.add(target_id)
                        credited_by.setdefault(target_id, process)
                        target = by_id.get(target_id)
                        if target is not None:
                            pending.extend(systems_taken(target))

    def taker_of(target_id: uuid.UUID) -> str:
        for stated_only in (True, False):
            for doc in docs:
                for process in doc.processes:
                    node = (doc.id, process.code)
                    stages_here = shown.get(node, frozenset())
                    if stated_only:
                        if not any(
                            stage is not None and stage not in named for stage in stages_here
                        ):
                            continue
                    elif not elsewhere(node):
                        continue
                    if any(
                        not exchange.avoided
                        and isinstance(exchange.input, SystemRef)
                        and exchange.input.product_system_id == target_id
                        for exchange in process.exchanges
                    ):
                        return process.name
        return credited_by[target_id].name

    for document in docs[1:]:
        for process in document.processes:
            own = stage_of(process)
            if own not in named:
                continue
            node = (document.id, process.code)
            if document.id in credited or elsewhere(node):
                return SharedTaking(
                    system=document.name,
                    stage=own,
                    taker=taker_of(document.id),
                )
    return None
