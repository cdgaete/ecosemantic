"""A portable product system on disk: openLCA half, sidecar, change log and version snapshots."""

from __future__ import annotations

import uuid
import zipfile
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from ecosemantic.compute.edits import positive_at_base
from ecosemantic.compute.parameters import refuse_double_spread, require_centred
from ecosemantic.errors import Conflict, Invalid
from ecosemantic.model.canonical import content_hash, is_content_hash
from ecosemantic.model.entities import Actor, ProductSystem
from ecosemantic.package.jsonld import (
    BASE_TAG,
    Stated,
    read_documents,
    read_jsonld,
    read_rendered,
    render_package,
    stated_base,
    write_documents,
)
from ecosemantic.package.log import changes_nothing, next_entry, read_log, refuse_base, write_log
from ecosemantic.package.requests import read_requests, write_requests
from ecosemantic.package.sidecar import (
    SIDECAR_DIR,
    ActivityRecord,
    ProjectRecord,
    Sidecar,
    read_layout,
    read_sidecar,
    write_layout,
    write_sidecar,
)
from ecosemantic.ports.records import Commit, Head, History, Identities
from ecosemantic.ports.resolver import Resolver
from ecosemantic.ports.storage import no_version
from ecosemantic.ports.types import LogEntry, ProductSystemSummary, Source

VERSIONS_DIR = "versions"


def holds_package(root: Path) -> bool:
    """Whether a directory holds a package: it carries the sidecar folder, which a write creates
    beside the openLCA half it has just rendered."""
    return (root / SIDECAR_DIR).is_dir()


def _versions(root: Path) -> Path:
    return root / SIDECAR_DIR / VERSIONS_DIR


def write_version(root: Path, product_system: ProductSystem) -> None:
    """Write the state a content hash names as a version of the package, which read_version
    answers by that hash."""
    _versions(root).mkdir(parents=True, exist_ok=True)
    (_versions(root) / f"{product_system.hash}.json").write_text(
        product_system.model_dump_json(), encoding="utf-8", newline="\n"
    )


def read_version(root: Path, product_system_id: uuid.UUID, version_hash: str) -> ProductSystem:
    """The product system state a content hash names, as the package snapshotted it. A caller
    states the hash, so a text of another shape names no version and is never joined into a
    path."""
    if not is_content_hash(version_hash):
        raise no_version(product_system_id, version_hash)
    path = _versions(root) / f"{version_hash}.json"
    if not path.is_file():
        raise no_version(product_system_id, version_hash)
    return ProductSystem.model_validate_json(path.read_text(encoding="utf-8"))


def _state(root: Path) -> tuple[ProductSystem, Sidecar]:
    """The state a package's files read back as, its hash set to the state read, and the sidecar
    they are read under."""
    sidecar = read_sidecar(root)
    product_system = read_jsonld(root, sidecar)
    product_system.hash = content_hash(product_system)
    return product_system, sidecar


def read_package(root: Path) -> tuple[ProductSystem, list[LogEntry]]:
    """The product system a package holds, its hash set to the state read, and its log."""
    product_system, _ = _state(root)
    return product_system, read_log(root)


def read_head(root: Path) -> Head:
    """A package as its current state: the state read, the sidecar's identities and the log's
    last entry. Invalid for a package whose log holds no entry."""
    product_system, sidecar = _state(root)
    log = read_log(root)
    if not log:
        raise Invalid(f"the package at {root} holds no log entry")
    return Head(product_system=product_system, identities=sidecar.identities, entry=log[-1])


def read_summary(root: Path) -> ProductSystemSummary:
    """A package as a listing shows it, read from the sidecar's record of the state: its name,
    description, database and hash, without reading the openLCA half."""
    return ProductSystemSummary.of(read_sidecar(root).product_system)


def read_history(root: Path) -> History:
    """A package whole: its head, the documents that head's commit carried, its log, each version
    the log's entries name, its requests and its layout. Invalid, naming the hash, for a package
    whose state is not its log's last entry, and for a version the log names that the package
    lacks, holds at another state, or holds for another system."""
    head = read_head(root)
    log = read_log(root)
    held = head.product_system.id
    if head.product_system.hash != head.entry.result_hash:
        raise Invalid(
            f"the package at {root} reads as {head.product_system.hash}, "
            f"not at entry #{head.entry.seq}'s {head.entry.result_hash}"
        )
    versions: dict[str, ProductSystem] = {}
    for entry in log:
        version_hash = entry.result_hash
        if not (_versions(root) / f"{version_hash}.json").is_file():
            raise Invalid(
                f"the package names version {version_hash} at entry #{entry.seq} and does not "
                "hold it"
            )
        version = read_version(root, held, version_hash)
        if version.id != held:
            raise Invalid(
                f"version {version_hash} of the package holds product system {version.id}, "
                f"not {held}"
            )
        if content_hash(version) != version_hash:
            raise Invalid(
                f"version {version_hash} of product system {held} reads as {content_hash(version)}"
            )
        versions[version_hash] = version.model_copy(update={"hash": version_hash})
    return History(
        head=head,
        documents=read_documents(root),
        log=log,
        versions=versions,
        requests=read_requests(root),
        layout=read_layout(root),
    )


def sidecar_of(product_system: ProductSystem, entry: LogEntry, identities: Identities) -> Sidecar:
    """What openLCA cannot hold for one stored state, keyed to the log entry's result hash."""
    return Sidecar(
        product_system=ProjectRecord(
            id=product_system.id,
            name=product_system.name,
            description=product_system.description,
            notes=product_system.notes,
            database=product_system.database,
            hash=entry.result_hash,
            treats_waste=product_system.treats_waste,
            protected=product_system.protected,
            copied_from=product_system.copied_from,
            processes=[ActivityRecord(id=a.id, code=a.code) for a in product_system.processes],
        ),
        identities=identities,
        scenarios=product_system.scenarios,
        metadata={a.id: a.metadata for a in product_system.processes},
    )


def commit_of(
    head: Head | None,
    product_system: ProductSystem,
    actor: Actor,
    message: str,
    source: Source,
    resolver: Resolver,
    linked: Mapping[uuid.UUID, ProductSystem] | None,
    *,
    tagged: Stated | None = None,
    now: datetime | None = None,
) -> Commit:
    """The one decision of a save: the write's base refused against the head's state, the entry
    chained after the head's entry, the package rendered under the base tag `tagged` or else the
    entry's, and the state those documents read back as, at the entry's hash. `linked` holds each
    system it links, as it stood at the pin. Invalid when the read-back does not hash to the
    entry's result."""
    before = None if head is None else head.product_system
    refuse_base(before, product_system)
    entry = next_entry(
        [] if head is None else [head.entry],
        actor,
        source,
        before,
        product_system,
        message,
        now,
    )
    stated = tagged if tagged is not None else Stated(seq=entry.seq, hash=entry.result_hash)
    rendered = render_package(product_system, resolver, linked, state=stated)
    read = read_rendered(rendered.documents, sidecar_of(product_system, entry, rendered.identities))
    if content_hash(read) != entry.result_hash:
        raise Invalid(
            f"the package rendered for product system {product_system.id} reads back as "
            f"{content_hash(read)}, not at entry #{entry.seq}'s {entry.result_hash}"
        )
    return Commit(
        product_system=read.model_copy(update={"hash": entry.result_hash}),
        identities=rendered.identities,
        documents=rendered.documents,
        entry=entry,
        base=None if head is None else head.entry.seq,
    )


def write_commit(root: Path, commit: Commit) -> None:
    """Land one commit's files in a package directory: the documents rendered for it, the sidecar
    of its entry, the log with that entry appended and the version of the state it carries."""
    write_documents(root, commit.documents)
    write_sidecar(root, sidecar_of(commit.product_system, commit.entry, commit.identities))
    write_log(root, [*read_log(root), commit.entry])
    write_version(root, commit.product_system)


def write_history(root: Path, history: History) -> None:
    """Write a whole package directory: the head's documents and sidecar, its log, every version
    it names, its requests and its layout."""
    write_documents(root, history.documents)
    write_sidecar(
        root,
        sidecar_of(history.head.product_system, history.head.entry, history.head.identities),
    )
    write_log(root, history.log)
    for version in history.versions.values():
        write_version(root, version)
    write_requests(root, history.requests)
    write_layout(root, history.layout)


def write_package(
    product_system: ProductSystem,
    root: Path,
    actor: Actor,
    message: str,
    resolver: Resolver,
    source: Source = "mcp",
    now: datetime | None = None,
    linked: Mapping[uuid.UUID, ProductSystem] | None = None,
    tagged: Stated | None = None,
) -> LogEntry:
    """Write the system as a package and append one log entry; its hash names the stored state.
    `linked` holds each system it links, as it stood at the pin. The base tag names `tagged`,
    or else the entry appended."""
    head = read_head(root) if holds_package(root) else None
    commit = commit_of(
        head, product_system, actor, message, source, resolver, linked, tagged=tagged, now=now
    )
    write_commit(root, commit)
    return commit.entry


def _refuse_drifted_spreads(before: ProductSystem, after: ProductSystem) -> None:
    """Nothing, or Invalid naming each parameter and exchange the return changed whose
    distribution is not centred on the value it now carries. A distribution the return leaves as
    it was written is taken as it stands, wherever its centre lies."""
    written_parameters = {p.name: p for p in before.parameters}
    for parameter in after.parameters:
        stored = written_parameters.get(parameter.name)
        unchanged = stored is not None and (
            parameter.value == stored.value
            and parameter.formula == stored.formula
            and parameter.uncertainty == stored.uncertainty
        )
        if unchanged or parameter.uncertainty is None:
            continue
        require_centred(
            parameter.uncertainty,
            float(parameter.value or 0.0),
            f"parameter {parameter.name!r}",
        )
    written_exchanges = {e.id: e for process in before.processes for e in process.exchanges}
    for process in after.processes:
        for exchange in process.exchanges:
            stored = written_exchanges.get(exchange.id)
            unchanged = stored is not None and (
                exchange.amount == stored.amount
                and exchange.formula == stored.formula
                and exchange.uncertainty == stored.uncertainty
            )
            if unchanged or exchange.uncertainty is None:
                continue
            require_centred(
                exchange.uncertainty,
                exchange.amount,
                f"exchange {after.exchange_named(exchange.id)}",
            )


def returned(
    head: Head, log: list[LogEntry], exported_root: Path, at_entry: int | None
) -> ProductSystem | None:
    """The checks of a returned export, over a head and its log: the state the export carries,
    based on the head's hash, or None for an export that changes nothing. The export was taken at
    the log entry `at_entry` states, or else the one its base tag names; Invalid when neither
    names one, and Conflict for an entry the log does not hold at that hash and for any write
    since it. Invalid too for a returned document that gives an amount a second spread and for a
    parameter or exchange it changes whose distribution is not centred on the value it now
    carries."""
    before = head.product_system
    last = log[-1].seq
    exported_at = at_entry
    if exported_at is None:
        stated = stated_base(exported_root, before.id)
        if stated is None:
            raise Invalid(
                f"the returned package names no entry it was exported at: its product system "
                f"{before.id} carries no {BASE_TAG} tag"
            )
        held = next((entry for entry in log if entry.seq == stated.seq), None)
        if held is None or held.result_hash != stated.hash:
            raise Conflict(f"{before.name!r} never reached entry #{stated.seq} at {stated.hash}")
        exported_at = stated.seq
    if not 1 <= exported_at <= last:
        raise Conflict(f"{before.name!r} has no entry #{exported_at}; its last is #{last}")
    since = [entry for entry in log if entry.seq > exported_at]
    if since:
        writes = "; ".join(f"#{entry.seq} {entry.message}" for entry in since)
        raise Conflict(
            f"{before.name!r} moved since the export at entry #{exported_at}: {writes}; "
            f"it is at entry #{last}"
        )
    after = positive_at_base(
        read_jsonld(exported_root, sidecar_of(head.product_system, head.entry, head.identities))
    )
    refuse_double_spread(after)
    _refuse_drifted_spreads(before, after)
    if changes_nothing(before, after):
        return None
    return after.model_copy(update={"hash": before.hash})


def zip_package(root: Path, zip_path: Path) -> None:
    """The package directory as one zip file."""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                zipped.write(path, path.relative_to(root).as_posix())


def unzip_package(zip_path: Path, root: Path) -> None:
    """A zip file as a package directory; Invalid for a file that is no zip."""
    try:
        with zipfile.ZipFile(zip_path) as zipped:
            zipped.extractall(root)
    except zipfile.BadZipFile as error:
        raise Invalid(f"{str(zip_path)!r} is not a zip file") from error
