"""The systems a product system links through their functional units: the pins its base
exchanges carry, the closure they reach, and the systems that pin one."""

from __future__ import annotations

import uuid
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass

from ecosemantic.compute.overrides import apply_case, pin_under
from ecosemantic.compute.parameters import materialize
from ecosemantic.engine.foreground import off_background
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import ProductSystem, state_of
from ecosemantic.model.refs import SystemRef
from ecosemantic.model.validation import Pin, credit_loops, no_reference
from ecosemantic.ports.storage import StoragePort
from ecosemantic.ports.types import LinkedLoop

Reader = Callable[[uuid.UUID, str], Awaitable[ProductSystem | None]]


def pins(system: ProductSystem) -> list[SystemRef]:
    """The links on the system's exchanges, each once, in the order they appear."""
    found: list[SystemRef] = []
    for process in system.processes:
        for exchange in process.exchanges:
            if isinstance(exchange.input, SystemRef) and exchange.input not in found:
                found.append(exchange.input)
    return found


def pinned(ref: SystemRef) -> str:
    """The hash a stored link names."""
    if ref.at_hash is None:
        raise Invalid(f"the link to {ref.product_system_id} names no hash")
    return ref.at_hash


@dataclass(frozen=True)
class Closure:
    """The systems a root reaches through its links, each read at its one pin, the case of it
    the links name, and the system whose link reached each first."""

    documents: dict[uuid.UUID, ProductSystem]
    cases: dict[uuid.UUID, str | None]
    reached_from: dict[uuid.UUID, uuid.UUID]


@dataclass(frozen=True)
class Reach:
    """The systems a root reaches, each read at its pin and materialised, or the first link that
    stopped the walk: one the store does not hold (`missing`) or one it answers a reason for
    (`refused`)."""

    linked: dict[uuid.UUID, ProductSystem]
    missing: str | None = None
    refused: str | None = None


@dataclass(frozen=True)
class _Stopped:
    """Why a walk of the links stopped before it closed them, and whether a store held no
    document for one of them."""

    reason: str
    missing: bool = False


def _chain(root: ProductSystem, found: Closure, last: uuid.UUID) -> str:
    names = {root.id: root.name, **{k: d.name for k, d in found.documents.items()}}
    path = [last]
    while path[-1] != root.id:
        path.append(found.reached_from[path[-1]])
    return " → ".join(names[i] for i in [*reversed(path), root.id])


async def _walk(root: ProductSystem, read: Reader) -> Closure | _Stopped:
    """The systems the links of the root reach, each read once at its pin, or the first reason the
    walk stops: a link back to the root, one system reached at two hashes or under two cases, a
    link the reader answers no document for, or a document that names no reference process or
    another database than the root's."""
    found = Closure(documents={}, cases={}, reached_from={})
    names = {root.id: root.name}
    queue = deque((root.id, ref) for ref in pins(root))
    while queue:
        owner, ref = queue.popleft()
        target = ref.product_system_id
        if target == root.id:
            return _Stopped(f"a link closes a cycle: {_chain(root, found, owner)}")
        held = found.documents.get(target)
        if held is not None:
            if held.hash != ref.at_hash:
                return _Stopped(
                    f"{held.name} is reached at {held.hash} and at {ref.at_hash}; "
                    "rebase_links so every link names one state of it"
                )
            if found.cases[target] != ref.case:
                first = names[found.reached_from[target]]
                return _Stopped(
                    f"{held.name} is reached under case {found.cases[target]!r} from {first!r} "
                    f"and under case {ref.case!r} from {names[owner]!r}; a calculation merges "
                    "one case of a system"
                )
            continue
        document = await read(target, pinned(ref))
        if document is None:
            return _Stopped(
                f"{names[owner]} links {target} at {ref.at_hash}, which the store does not hold",
                missing=True,
            )
        stopped = no_reference(document, names[owner]) or off_background(
            document, root.database.name
        )
        if stopped is not None:
            return _Stopped(stopped)
        found.documents[target] = document
        found.cases[target] = ref.case
        found.reached_from[target] = owner
        names[target] = document.name
        queue.extend((target, onward) for onward in pins(document))
    return found


async def closure(root: ProductSystem, read: Reader) -> Closure:
    """The systems the root reaches through its links, each read at its pin. Invalid when a link
    leads back to the root, naming the chain, when one system is reached at two hashes or under
    two cases, naming both links, and when a system reached names no reference process or
    another database."""
    found = await _walk(root, read)
    if isinstance(found, _Stopped):
        raise Invalid(found.reason)
    return found


async def reachable(root: ProductSystem, storage: StoragePort) -> Reach:
    """The systems the root reaches, each read at its pin and materialised under the case its link
    names, or the first link the store holds not and the first it refuses."""
    found = await _walk(root, _held_reader(storage))
    if isinstance(found, _Stopped):
        if found.missing:
            return Reach(linked={}, missing=found.reason)
        return Reach(linked={}, refused=found.reason)
    return Reach(linked=_resolved_all(found))


def _held_reader(storage: StoragePort) -> Reader:
    """The reader a walk over a store takes: the version a pin names, and none for one the store
    holds not."""

    async def read(product_system_id: uuid.UUID, at_hash: str) -> ProductSystem | None:
        return await held_version(storage, product_system_id, at_hash)

    return read


async def linked_documents(root: ProductSystem, read: Reader) -> dict[uuid.UUID, ProductSystem]:
    """Every system the root reaches, at its pin and materialised under the case its links name,
    or its own parameters when they name none, for a calculation."""
    return _resolved_all(await closure(root, read))


def _resolved_all(found: Closure) -> dict[uuid.UUID, ProductSystem]:
    """The documents a walk reached, each materialised under the case its link names."""
    return {k: _resolved(d, found.cases[k]) for k, d in found.documents.items()}


def _resolved(document: ProductSystem, case: str | None) -> ProductSystem:
    if case is None:
        return materialize(document)
    return apply_case(document, document.case(case))


async def pinned_documents(root: ProductSystem, read: Reader) -> dict[uuid.UUID, ProductSystem]:
    """Every system the root reaches, each at its pin as stored, for a writer of the root and of
    the model package that carries them."""
    return (await closure(root, read)).documents


def linked_credit_loops(linked: Iterable[ProductSystem]) -> list[LinkedLoop]:
    """The loops holding a credit inside each linked system, named with the system and its pin."""
    return [
        LinkedLoop(product_system_id=d.id, at_hash=state_of(d), codes=codes)
        for d in linked
        for codes in credit_loops(d)
    ]


def link_pin(document: ProductSystem, ref: SystemRef) -> str | None:
    """The pin a link holds on the document it links: what the linking system merges of it, the
    case the link names or the base; None when the document does not carry that case."""
    if ref.case is not None and not document.carries_case(ref.case):
        return None
    return pin_under(document, ref.case)


def pinning(
    target: uuid.UUID, systems: Iterable[ProductSystem], case: str | None = None
) -> list[str]:
    """The names of the systems whose links name the target, at any of its versions, and under
    the case when one is given."""
    return sorted(
        s.name
        for s in systems
        if any(r.product_system_id == target and (case is None or r.case == case) for r in pins(s))
    )


async def held_version(
    storage: StoragePort, product_system_id: uuid.UUID, at_hash: str
) -> ProductSystem | None:
    """The version a pin names when the store lists the system and its log reaches that hash, and
    none when it holds neither."""
    if product_system_id not in {s.id for s in await storage.list_product_systems()}:
        return None
    if at_hash not in {entry.result_hash for entry in await storage.log(product_system_id)}:
        return None
    return await storage.get_version(product_system_id, at_hash)


async def held_pins(system: ProductSystem, storage: StoragePort) -> list[Pin]:
    """Each link of the system with what the store holds for it."""
    refs = pins(system)
    if not refs:
        return []
    held = {s.id: s for s in await storage.list_product_systems()}
    found: list[Pin] = []
    for ref in refs:
        summary = held.get(ref.product_system_id)
        if summary is None:
            found.append(Pin(ref=ref))
            continue
        now = await storage.get_product_system(ref.product_system_id)
        document = await held_version(storage, ref.product_system_id, pinned(ref))
        found.append(
            Pin(
                ref=ref,
                name=summary.name,
                current=link_pin(now, ref),
                at=None if document is None else link_pin(document, ref),
                document=document,
            )
        )
    return found
