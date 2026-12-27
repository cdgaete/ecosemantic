"""A product system as one model package, each system it links beside it at the pin: written from
the model, read back through a storage port."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import uuid
from collections.abc import Mapping
from pathlib import Path

from ecosemantic.compute.edits import worded
from ecosemantic.compute.links import pinned, pinned_documents, pins
from ecosemantic.compute.treatments import treatments_in
from ecosemantic.errors import Conflict, Invalid
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Actor, CopiedFrom, ProductSystem
from ecosemantic.model.refs import BackgroundRef, SystemRef
from ecosemantic.package.jsonld import DESCRIPTOR, Stated, read_jsonld
from ecosemantic.package.package import read_package, unzip_package, write_package, zip_package
from ecosemantic.package.sidecar import SIDECAR_DIR, read_sidecar
from ecosemantic.ports.inventory import InventoryPort
from ecosemantic.ports.resolver import Resolver
from ecosemantic.ports.storage import StoragePort
from ecosemantic.ports.types import LogEntry

LINKED_DIR = "linked"


def _merge_linked(root: Path, linked_root: Path, product_system_id: uuid.UUID) -> None:
    """A linked system's package merged into the model package's: its openLCA entities beside the
    root's, an entity both hold kept once, and its sidecar under linked/<id>/."""
    for path in sorted(linked_root.rglob("*")):
        relative = path.relative_to(linked_root)
        if not path.is_file() or relative.parts[0] == SIDECAR_DIR or relative.name == DESCRIPTOR:
            continue
        target = root / relative
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    shutil.copytree(
        linked_root / SIDECAR_DIR, root / LINKED_DIR / str(product_system_id) / SIDECAR_DIR
    )


def stated_at(system: ProductSystem, log: list[LogEntry]) -> Stated:
    """The log entry a stored system's state is, which its export's base tag names; Conflict
    when the log moved past the state read."""
    last = log[-1]
    if last.result_hash != system.hash:
        raise Conflict(f"{system.name!r} moved while it was read for export; export it again")
    return Stated(seq=last.seq, hash=last.result_hash)


def export_model_package(
    system: ProductSystem,
    destination: Path,
    actor: Actor,
    resolver: Resolver,
    linked: Mapping[uuid.UUID, ProductSystem] | None = None,
    at: Stated | None = None,
) -> LogEntry:
    """Write the system as a fresh package, zipped at the destination, with every system it
    reaches written beside it at its pin; the entry names the system's state. `linked` holds
    every system the system reaches, as it stood at the pin, and the base tag names `at`, the
    stored entry the system's state is, or else the package's own first entry."""
    reached = dict(linked or {})
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "root"
        entry = write_package(
            system.model_copy(update={"hash": None}),
            root,
            actor,
            "exported",
            resolver,
            linked=reached,
            tagged=at,
        )
        for product_system_id, document in reached.items():
            linked_root = Path(work) / str(product_system_id)
            write_package(
                document.model_copy(update={"hash": None}),
                linked_root,
                actor,
                "exported",
                resolver,
                linked=reached,
            )
            _merge_linked(root, linked_root, product_system_id)
        zip_package(root, destination)
    return entry


async def export_stored_model(
    storage: StoragePort,
    product_system_id: uuid.UUID,
    destination: Path,
    actor: Actor,
    resolver: Resolver,
) -> tuple[ProductSystem, LogEntry]:
    """Write the stored product system as a model package zipped at the destination, with every
    system it links as the store holds it at its pin; the system as the store read it and the
    entry the export records."""
    system = await storage.get_product_system(product_system_id)
    linked = await pinned_documents(system, storage.get_version)
    at = stated_at(system, await storage.log(system.id))
    entry = await asyncio.to_thread(
        export_model_package, system, destination, actor, resolver, linked=linked, at=at
    )
    return system, entry


def read_model_package(source: Path) -> tuple[ProductSystem, list[ProductSystem]]:
    """The root product system a model package holds and every system it links, each at its
    content hash; Invalid for a path that is not a file."""
    if not source.is_file():
        raise Invalid(f"{str(source)!r} is not a file")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        unzip_package(source, root)
        system, _ = read_package(root)
        folder = root / LINKED_DIR
        linked = []
        for path in sorted(folder.iterdir()) if folder.is_dir() else []:
            document = read_jsonld(root, read_sidecar(path))
            linked.append(document.model_copy(update={"hash": content_hash(document)}))
    return system.model_copy(update={"hash": content_hash(system)}), linked


def _in_link_order(linked: list[ProductSystem]) -> list[ProductSystem]:
    """The linked systems ordered so each comes after every system it links; Invalid for a set
    whose links close a cycle."""
    ordered: list[ProductSystem] = []
    pending = list(linked)
    while pending:
        waiting = {d.id for d in pending}
        ready = [d for d in pending if all(r.product_system_id not in waiting for r in pins(d))]
        if not ready:
            raise Invalid(f"the model package's linked systems link in a cycle: {sorted(waiting)}")
        ordered += ready
        pending = [d for d in pending if d not in ready]
    return ordered


async def _store_linked(
    system: ProductSystem, linked: list[ProductSystem], storage: StoragePort, actor: Actor
) -> None:
    """Each linked system the store lacks, stored as an import once its hash is its pin; one the
    store holds at the pin left as it is; Conflict for one the store holds at other states."""
    pinned_at = {r.product_system_id: pinned(r) for d in [system, *linked] for r in pins(d)}
    held = {summary.id for summary in await storage.list_product_systems()}
    for document in _in_link_order(linked):
        pin = pinned_at.get(document.id)
        if pin is None:
            raise Invalid(f"the model package carries {document.name!r}, which nothing in it links")
        if document.hash != pin:
            raise Invalid(
                f"{document.name!r} in the model package is at {document.hash}, "
                f"and its link pins {pin}"
            )
        if document.id in held:
            reached = {entry.result_hash for entry in await storage.log(document.id)}
            if pin not in reached:
                raise Conflict(
                    f"{document.name!r} ({document.id}) is stored, and its log never reached "
                    f"{pin}, the state the model package links"
                )
            continue
        await storage.put_product_system(
            document.model_copy(update={"hash": None}),
            actor,
            f"imported product system {document.name}",
            source="import",
        )


async def import_model_package(
    source: Path,
    storage: StoragePort,
    actor: Actor,
    *,
    copied_from: CopiedFrom | None = None,
) -> tuple[ProductSystem, LogEntry]:
    """Store the product system a model package carries as a new one, logged as an import,
    after each system it links that the store lacks. The root takes the copy origin a caller
    gives it, or else the one the package records; each linked system keeps its own. An import a
    caller gives an origin logs where the copy came from."""
    system, linked = await asyncio.to_thread(read_model_package, source)
    return await store_model_package(system, linked, storage, actor, copied_from=copied_from)


async def import_worded_package(
    source: Path, storage: StoragePort, inventory: InventoryPort, actor: Actor
) -> tuple[ProductSystem, LogEntry]:
    """Store the product system a model package carries as a new one, with its exchanges worded
    by the treatments its database holds and its links repinned to the worded systems."""
    system, linked = await asyncio.to_thread(read_model_package, source)
    treating = await treatments_in(inventory, [system, *linked])
    if treating is not None:
        system, linked = worded_package(system, linked, treating)
    return await store_model_package(system, linked, storage, actor)


async def store_model_package(
    system: ProductSystem,
    linked: list[ProductSystem],
    storage: StoragePort,
    actor: Actor,
    *,
    copied_from: CopiedFrom | None = None,
) -> tuple[ProductSystem, LogEntry]:
    """Store an already read model package as a new product system, logged as an import, after
    each system it links that the store lacks. The root takes the copy origin a caller gives it,
    or else the one the package records; each linked system keeps its own."""
    system = system.model_copy(update={"hash": None})
    if copied_from is None:
        message = f"imported product system {system.name}"
    else:
        system = system.model_copy(update={"copied_from": copied_from})
        message = (
            f"imported product system {system.name} from {copied_from.place} {copied_from.source}"
        )
    await _store_linked(system, linked, storage, actor)
    entry = await storage.put_product_system(system, actor, message, source="import")
    return system, entry


def _repinned(document: ProductSystem, current: Mapping[uuid.UUID, str]) -> ProductSystem:
    out = document.model_copy(deep=True)
    for process in out.processes:
        for exchange in process.exchanges:
            ref = exchange.input
            if (
                isinstance(ref, SystemRef)
                and ref.product_system_id in current
                and ref.at_hash != current[ref.product_system_id]
            ):
                exchange.input = ref.model_copy(update={"at_hash": current[ref.product_system_id]})
    return out


def worded_package(
    system: ProductSystem,
    linked: list[ProductSystem],
    treating: frozenset[BackgroundRef],
) -> tuple[ProductSystem, list[ProductSystem]]:
    """The root and linked systems worded, each link repinned to the content hash its target
    words to."""
    by_id = {document.id: worded(document, treating) for document in linked}
    hashes: dict[uuid.UUID, str] = {}
    for product_system_id in [d.id for d in _in_link_order(list(by_id.values()))]:
        document = _repinned(by_id[product_system_id], hashes)
        new_hash = content_hash(document)
        hashes[product_system_id] = new_hash
        by_id[product_system_id] = document.model_copy(update={"hash": new_hash})
    root = _repinned(worded(system, treating), hashes)
    return root, [by_id[document.id] for document in linked]
