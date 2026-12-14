"""Edits to a report document as pure functions: each takes a document and returns a new one.

Each edit checks the invariant the document validates before it builds, and raises `Invalid`
naming it: a name the report holds already, a source naming no content hash, a source a block
still names, a block of another kind. The build itself is `ReportDocument.model_validate` over
the document's own fields, so an invariant an edit leaves to the model answers the model's
refusal, and a position is a 0-based index from 0 to the length of the list it lands in.
"""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, JsonValue, ValidationError

from ecosemantic.compute.edits import invalid
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import (
    NamedGroup,
    ReportBlock,
    ReportDocument,
    SourceRef,
    aliases_of,
)


def _dumped(value: object) -> object:
    """The value as the fields a build validates: a model and each model of a list as its own
    fields, since a build given a model instance trusts it and checks nothing inside it."""
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [_dumped(item) for item in value]
    return value


def _validated(document: ReportDocument, **fields: object) -> ReportDocument:
    """The document with the given fields replaced, built as a report; a validation the build
    raises is the typed error a tool renders."""
    payload = {
        **document.model_dump(),
        **{key: _dumped(value) for key, value in fields.items()},
    }
    try:
        return ReportDocument.model_validate(payload)
    except ValidationError as error:
        raise invalid(error) from error


def _index(position: int | None, length: int, what: str) -> int:
    """The index a position names in a list of this length: None appends at the end, and a value
    outside 0 to the length is Invalid."""
    if position is None:
        return length
    if not 0 <= position <= length:
        raise Invalid(f"position {position} is outside 0 to {length} in {what}")
    return position


def _replacing(sources: list[SourceRef], alias: str, fields: dict[str, object]) -> list[SourceRef]:
    """The sources with the one under this alias carrying the fields given."""
    return [
        source.model_copy(update=fields) if source.alias == alias else source for source in sources
    ]


def _with_blocks(
    document: ReportDocument, group_id: str, blocks: list[ReportBlock]
) -> ReportDocument:
    """The document with one group's blocks replaced by the ones given."""
    return _validated(
        document,
        groups=[
            group.model_copy(update={"blocks": blocks}) if group.id == group_id else group
            for group in document.groups
        ],
    )


def with_source(document: ReportDocument, source: SourceRef) -> ReportDocument:
    """The document with the source appended; Invalid for an alias the report holds and for a
    source naming no content hash."""
    if any(held.alias == source.alias for held in document.sources):
        raise Invalid(f"report {document.id} holds a source {source.alias!r} already")
    if source.content_hash is None:
        raise Invalid(f"source {source.alias!r} names no content hash")
    return _validated(document, sources=[*document.sources, source])


def with_source_changed(
    document: ReportDocument,
    alias: str,
    quantity: float | None,
    variant: str | None,
    role: str | None,
    metadata: dict[str, JsonValue] | None,
) -> ReportDocument:
    """The document with one source's fields replaced: a None leaves a field as it is, "" clears
    `variant` or `role`, and `metadata` replaces the whole mapping."""
    document.source(alias)
    fields: dict[str, object] = {}
    if quantity is not None:
        fields["quantity"] = quantity
    if variant is not None:
        fields["variant"] = variant or None
    if role is not None:
        fields["role"] = role or None
    if metadata is not None:
        fields["metadata"] = metadata
    return _validated(document, sources=_replacing(list(document.sources), alias, fields))


def without_source(document: ReportDocument, alias: str) -> ReportDocument:
    """The document without the source; Invalid while a block names the alias, naming those
    blocks."""
    document.source(alias)
    naming = [block.id for block in document.blocks() if alias in aliases_of(block)]
    if naming:
        raise Invalid(f"blocks {naming} name source {alias!r}; change those first")
    return _validated(
        document, sources=[source for source in document.sources if source.alias != alias]
    )


def with_hashes(document: ReportDocument, hashes: Mapping[str, str]) -> ReportDocument:
    """The document with each named source's content hash set to the hash given."""
    sources = list(document.sources)
    for alias, content_hash in hashes.items():
        document.source(alias)
        sources = _replacing(sources, alias, {"content_hash": content_hash})
    return _validated(document, sources=sources)


def with_group(document: ReportDocument, group: NamedGroup, position: int | None) -> ReportDocument:
    """The document with the group at the position given, appended where it names none; Invalid
    for a group id the report holds and for a group holding a block id the report holds."""
    if any(held.id == group.id for held in document.groups):
        raise Invalid(f"report {document.id} holds a group {group.id!r} already")
    taken = {block.id for block in document.blocks()}
    repeated = [block.id for block in group.blocks if block.id in taken]
    if repeated:
        raise Invalid(f"report {document.id} holds a block {repeated[0]!r} already")
    groups = [*document.groups]
    groups.insert(_index(position, len(groups), "the groups of the report"), group)
    return _validated(document, groups=groups)


def with_group_changed(
    document: ReportDocument,
    group_id: str,
    title: str | None,
    description: str | None,
    position: int | None,
) -> ReportDocument:
    """The document with a group's title or description replaced, and the group moved to the
    position given; a None leaves a field and the group's place as they are."""
    held = document.group(group_id)
    fields: dict[str, object] = {}
    if title is not None:
        fields["title"] = title
    if description is not None:
        fields["description"] = description
    changed = held.model_copy(update=fields)
    groups = [changed if group.id == group_id else group for group in document.groups]
    if position is not None:
        moved = [group for group in groups if group.id != group_id]
        moved.insert(_index(position, len(moved), "the groups of the report"), changed)
        groups = moved
    return _validated(document, groups=groups)


def without_group(document: ReportDocument, group_id: str) -> tuple[ReportDocument, list[str]]:
    """The document without the group, and the ids of the blocks removed with it."""
    held = document.group(group_id)
    removed = [block.id for block in held.blocks]
    return _validated(
        document, groups=[group for group in document.groups if group.id != group_id]
    ), removed


def with_block(
    document: ReportDocument, group_id: str, block: ReportBlock, position: int | None
) -> ReportDocument:
    """The document with the block placed in the group at the position given, appended where it
    names none; Invalid for a block id the report holds."""
    group = document.group(group_id)
    if any(held.id == block.id for held in document.blocks()):
        raise Invalid(f"report {document.id} holds a block {block.id!r} already")
    blocks = list(group.blocks)
    blocks.insert(_index(position, len(blocks), f"the blocks of group {group_id!r}"), block)
    return _with_blocks(document, group_id, blocks)


def with_block_replaced(document: ReportDocument, block: ReportBlock) -> ReportDocument:
    """The document with the block of this id replaced in place by the one given; Invalid for a
    block of another kind."""
    group, held = document.block(block.id)
    if held.kind != block.kind:
        raise Invalid(f"block {block.id!r} is a {held.kind} block, not a {block.kind} one")
    return _with_blocks(
        document, group.id, [block if one.id == block.id else one for one in group.blocks]
    )


def with_block_moved(
    document: ReportDocument, block_id: str, group_id: str, position: int | None
) -> ReportDocument:
    """The document with the block taken out of its group and placed in the group named, at the
    position given among the blocks that group holds without it; None appends."""
    source, block = document.block(block_id)
    target = document.group(group_id)
    landed = [one for one in target.blocks if one.id != block_id]
    landed.insert(_index(position, len(landed), f"the blocks of group {group_id!r}"), block)
    emptied = [one for one in source.blocks if one.id != block_id]
    return _validated(
        document,
        groups=[
            group.model_copy(update={"blocks": landed if group.id == target.id else emptied})
            if group.id in (source.id, target.id)
            else group
            for group in document.groups
        ],
    )


def without_block(document: ReportDocument, block_id: str) -> ReportDocument:
    """The document without the block."""
    group, _ = document.block(block_id)
    return _with_blocks(document, group.id, [one for one in group.blocks if one.id != block_id])
