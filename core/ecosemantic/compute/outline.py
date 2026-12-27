"""An outline of a report, and a report's groups filled from an outline, as pure functions."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import NamedTuple, cast

from pydantic import BaseModel, ConfigDict

from ecosemantic.compute.narrative import Ref, placeholders, prose_fault
from ecosemantic.compute.report_edits import with_block, with_group
from ecosemantic.compute.titles import cites
from ecosemantic.compute.words import said
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NamedGroup,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportBlock,
    ReportDocument,
    RollupBlock,
    SensitivityBlock,
    SourceTableBlock,
    StageMatrixBlock,
    methods_of,
)
from ecosemantic.ports.templates import (
    BASE,
    CASE,
    CASES,
    METHODS,
    MonteCarloEntry,
    Outline,
    StageInputsEntry,
    TemplateEntry,
    TemplateGroup,
    method_slot,
    slot_number,
)

_TOKEN_RE = re.compile(r"@[A-Za-z0-9_]+")


class Filling(BaseModel):
    """What a report holds to fill an outline with: its base source, its other sources in order,
    its methods and the newest finished run that fits for each source alias."""

    model_config = ConfigDict(frozen=True)

    base: str | None
    cases: list[str]
    methods: list[str]
    runs: Mapping[str, uuid.UUID]


class PlacedEntry(BaseModel):
    """The entry of an outline whose block was placed in this group."""

    group_id: str
    block_id: str


class WaitingEntry(BaseModel):
    """The entry of an outline whose block waits in this group, and what it lacks."""

    group_id: str
    block_id: str
    title: str
    waits_for: list[str]


class OutlineFilled(BaseModel):
    """The report after an outline was filled into it, the entries placed and those waiting."""

    document: ReportDocument
    placed: list[PlacedEntry]
    waiting: list[WaitingEntry]


class _Slots(NamedTuple):
    """The base source and method ids an outline's slots are numbered over."""

    base: str | None
    methods: list[str]

    def alias(self, name: str) -> str:
        """The source slot this alias is written as."""
        return BASE if name == self.base else CASE

    def aliases(self, names: Sequence[str]) -> list[str]:
        """The source slots a list of aliases is written as: the base first, then every other."""
        held: list[str] = []
        if self.base is not None and self.base in names:
            held.append(BASE)
        if any(name != self.base for name in names):
            held.append(CASES)
        return held

    def method(self, method_id: str) -> str:
        """The numbered method slot this method id is written as."""
        return method_slot(self.methods.index(method_id) + 1)


def base_of(document: ReportDocument) -> str | None:
    """The alias of the one source of role reference, the only source where the report pins one,
    or none where it pins none; Invalid for two of the role or several sources with none."""
    references = [source.alias for source in document.sources if source.role == "reference"]
    if len(references) > 1:
        raise Invalid(
            f"the sources {references[0]} and {references[1]} both have the role reference; "
            "one source is the base"
        )
    if references:
        return references[0]
    if not document.sources:
        return None
    if len(document.sources) == 1:
        return document.sources[0].alias
    aliases = ", ".join(source.alias for source in document.sources)
    raise Invalid(
        f"none of the sources {aliases} has the role reference; give it to the one the others "
        "are measured against"
    )


def filling_of(
    document: ReportDocument,
    method_ids: Sequence[str],
    runs: Mapping[str, uuid.UUID],
) -> Filling:
    """What the report holds to fill an outline with: its base, every other source in its order,
    these methods and these runs."""
    base = base_of(document)
    return Filling(
        base=base,
        cases=[source.alias for source in document.sources if source.alias != base],
        methods=list(method_ids),
        runs=dict(runs),
    )


def _lack(lacks: list[str], what: str) -> None:
    """Add a lack this entry waits for once."""
    if what not in lacks:
        lacks.append(what)


def _write_alias(slot: str, filling: Filling, lacks: list[str]) -> str | None:
    """The alias a source slot is filled with, or None where it lacks a source."""
    if slot == BASE:
        if filling.base is None:
            _lack(lacks, "a source")
            return None
        return filling.base
    if len(filling.cases) != 1:
        _lack(lacks, "one source beside the base")
        return None
    return filling.cases[0]


def _write_aliases(slots: list[str], filling: Filling, lacks: list[str]) -> list[str]:
    """The aliases a list of source slots is filled with."""
    written: list[str] = []
    for slot in slots:
        if slot == CASES:
            if not filling.cases:
                _lack(lacks, "a source beside the base")
            else:
                written.extend(filling.cases)
            continue
        value = _write_alias(slot, filling, lacks)
        if value is not None:
            written.append(value)
    return written


def _write_method(slot: str, filling: Filling, outline: Outline, lacks: list[str]) -> str | None:
    """The method id a method slot is filled with, or None where the filling lacks it."""
    number = slot_number(slot)
    if number is None:
        raise Invalid(f"{slot} names no method slot")
    if number > len(filling.methods):
        _lack(lacks, f"method {number}: {outline.methods[number - 1]}")
        return None
    return filling.methods[number - 1]


def _write_methods(
    slots: list[str], filling: Filling, outline: Outline, lacks: list[str]
) -> list[str]:
    """The method ids a list of method slots is filled with."""
    written: list[str] = []
    for slot in slots:
        if slot == METHODS:
            if not filling.methods:
                _lack(lacks, "a method")
            else:
                written.extend(filling.methods)
            continue
        value = _write_method(slot, filling, outline, lacks)
        if value is not None:
            written.append(value)
    return written


def _body_slot(slot: str, filling: Filling, outline: Outline, lacks: list[str]) -> str:
    """The text a slot inside a narrative placeholder is filled with."""
    if slot in (CASES, METHODS):
        raise Invalid(f"{slot} stands in a narrative body, which cites one source or method")
    if slot == CASE:
        value = _write_alias(slot, filling, lacks)
        return slot if value is None else value
    number = slot_number(slot)
    if number is not None:
        value = _write_method(slot, filling, outline, lacks)
        return slot if value is None else value
    value = _write_alias(slot, filling, lacks)
    return slot if value is None else value


def _written_body(body: str, filling: Filling, outline: Outline, lacks: list[str]) -> str:
    """The body with the slots inside its placeholders written out."""
    return _sub_slots(body, lambda slot: _body_slot(slot, filling, outline, lacks))


def _written_entry(
    entry: TemplateEntry, filling: Filling, outline: Outline
) -> tuple[ReportBlock | None, list[str]]:
    """The block an entry becomes with its slots written out, and what it lacks."""
    lacks: list[str] = []
    if isinstance(entry, MonteCarloEntry):
        alias = _write_alias(entry.alias, filling, lacks)
        run_id = None if alias is None else filling.runs.get(alias)
        if run_id is None:
            _lack(lacks, "a finished Monte Carlo run")
        if alias is None or run_id is None:
            return None, lacks
        return (
            SensitivityBlock(
                id=entry.id,
                title=entry.title,
                width=entry.width,
                show_as=entry.show_as,
                digits=entry.digits,
                alias=alias,
                mode="monte_carlo",
                run_id=run_id,
                draw=entry.draw,
            ),
            lacks,
        )
    if isinstance(entry, StageInputsEntry):
        _write_alias(entry.alias, filling, lacks)
        _write_method(entry.method_id, filling, outline, lacks)
        _lack(lacks, "the stage it lists")
        return None, lacks
    fields: dict[str, object] = {}
    if isinstance(entry, ComparisonBlock):
        fields["aliases"] = _write_aliases(entry.aliases, filling, lacks)
        fields["method_ids"] = _write_methods(entry.method_ids, filling, outline, lacks)
        if entry.base is not None:
            fields["base"] = _write_alias(entry.base, filling, lacks)
    elif isinstance(entry, RollupBlock):
        fields["aliases"] = _write_aliases(entry.aliases, filling, lacks)
        fields["method_id"] = _write_method(entry.method_id, filling, outline, lacks)
    elif isinstance(entry, ContributionBlock):
        fields["alias"] = _write_alias(entry.alias, filling, lacks)
        fields["method_id"] = _write_method(entry.method_id, filling, outline, lacks)
    elif isinstance(entry, AttributionBlock):
        fields["base_alias"] = _write_alias(entry.base_alias, filling, lacks)
        fields["other_alias"] = _write_alias(entry.other_alias, filling, lacks)
        fields["method_id"] = _write_method(entry.method_id, filling, outline, lacks)
    elif isinstance(entry, SensitivityBlock):
        fields["alias"] = _write_alias(entry.alias, filling, lacks)
    elif isinstance(entry, StageMatrixBlock):
        fields["alias"] = _write_alias(entry.alias, filling, lacks)
        fields["method_ids"] = _write_methods(entry.method_ids, filling, outline, lacks)
    elif isinstance(entry, ParameterTableBlock):
        fields["alias"] = _write_alias(entry.alias, filling, lacks)
    elif isinstance(entry, KeyResultBlock | ModelGraphBlock):
        fields["alias"] = _write_alias(entry.alias, filling, lacks)
        fields["method_id"] = _write_method(entry.method_id, filling, outline, lacks)
    elif isinstance(entry, NarrativeBlock):
        if "{{" in entry.body:
            fields["body"] = _written_body(entry.body, filling, outline, lacks)
    elif not isinstance(entry, GateBlock | SourceTableBlock | ProductImageBlock):
        raise Invalid(f"entry {entry.id} is no kind an outline fills")
    if lacks:
        return None, lacks
    return entry.model_copy(update=fields), lacks


def _entry_of(block: ReportBlock, slots: _Slots, language: Language) -> TemplateEntry:
    """The entry a block becomes, its aliases and methods turned to slots and its title dropped
    where it cites."""
    title = "" if cites(block.title) else block.title
    fields = block.model_dump()
    entry_type = type(block)
    changes: dict[str, object] = {}
    if isinstance(block, ContributionBlock) and block.stage is not None:
        fields = {
            name: getattr(block, name)
            for name in StageInputsEntry.model_fields
            if name not in {"kind", "title", "alias"}
        }
        entry_type = StageInputsEntry
        changes = {
            "alias": slots.alias(block.alias),
            "method_id": slots.method(block.method_id),
        }
    elif isinstance(block, SensitivityBlock) and block.mode == "monte_carlo":
        fields = {
            name: getattr(block, name)
            for name in MonteCarloEntry.model_fields
            if name not in {"kind", "title", "alias"}
        }
        entry_type = MonteCarloEntry
        changes = {"alias": slots.alias(block.alias)}
    elif isinstance(block, ComparisonBlock):
        if block.base is not None and block.base != slots.base:
            raise Invalid(
                f"block {block.id} compares against {block.base}, which is not the base of "
                "the report"
            )
        changes = {
            "aliases": slots.aliases(block.aliases),
            "method_ids": [slots.method(method_id) for method_id in block.method_ids],
            "base": BASE if block.base is not None else None,
            "bands": [],
        }
    elif isinstance(block, RollupBlock):
        changes = {
            "aliases": slots.aliases(block.aliases),
            "method_id": slots.method(block.method_id),
        }
    elif isinstance(block, KeyResultBlock | ModelGraphBlock | ContributionBlock):
        changes = {
            "alias": slots.alias(block.alias),
            "method_id": slots.method(block.method_id),
        }
    elif isinstance(block, AttributionBlock):
        if slots.base not in (block.base_alias, block.other_alias):
            raise Invalid(
                f"block {block.id} compares {block.base_alias} and {block.other_alias}, and "
                "neither is the base; a template compares the base with one other source"
            )
        changes = {
            "base_alias": slots.alias(block.base_alias),
            "other_alias": slots.alias(block.other_alias),
            "method_id": slots.method(block.method_id),
        }
    elif isinstance(block, SensitivityBlock):
        changes = {"alias": slots.alias(block.alias)}
    elif isinstance(block, StageMatrixBlock):
        changes = {
            "alias": slots.alias(block.alias),
            "method_ids": [slots.method(method_id) for method_id in block.method_ids],
            "stages": None,
            "labels": {},
        }
    elif isinstance(block, ParameterTableBlock):
        changes = {
            "alias": slots.alias(block.alias),
            "names": None,
            "labels": {},
        }
    elif isinstance(block, ProductImageBlock):
        changes = {"alt": said("image_of_product", language), "credit": ""}
    elif isinstance(block, GateBlock | SourceTableBlock):
        changes = {}
    else:
        raise Invalid(f"block {block.id} is a {block.kind} block, which becomes no entry")
    return entry_type.model_validate({**fields, "title": title, **changes})


def _in_slots(ref: Ref, slots: _Slots) -> str:
    """The ref written in slots from its fields, or its text where no slot names it."""
    if ref.kind == "score":
        if ref.owner != slots.base:
            return ref.text
        method_id = cast("str", ref.method_id)
        method = slots.method(method_id) if method_id in slots.methods else method_id
        return f"score:{BASE}:{method}"
    if ref.kind == "meta":
        if ref.owner != slots.base:
            return ref.text
        return f"meta:{BASE}:{cast('str', ref.name)}"
    if ref.kind == "total":
        if ref.method_id is None:
            return f"total:{ref.owner}"
        method = slots.method(ref.method_id) if ref.method_id in slots.methods else ref.method_id
        return f"total:{ref.owner}:{method}"
    return ref.text


def _body_in_slots(body: str, slots: _Slots) -> str:
    """The body with each placeholder's refs rewritten in slots, keeping its operator and
    significant figures."""
    written = body
    for placed in reversed(placeholders(body)):
        term = placed.term
        refs = [_in_slots(ref, slots) for ref in term.refs]
        head = f"{term.operator}({','.join(refs)})" if term.operator is not None else refs[0]
        suffix = body[placed.start + 2 + len(term.text) : placed.end - 2]
        written = f"{written[: placed.start]}{{{{{head}{suffix}}}}}{written[placed.end :]}"
    return written


def _sub_slots(body: str, replace: Callable[[str], str]) -> str:
    """The body with each at-sign token inside a placeholder replaced by what `replace`
    answers."""
    return re.sub(
        r"\{\{(.*?)\}\}",
        lambda match: (
            "{{" + _TOKEN_RE.sub(lambda token: replace(token.group(0)), match.group(1)) + "}}"
        ),
        body,
    )


def _prose_name(token: str) -> str:
    """The plain name a slot token stands for when a body is parsed for its prose."""
    if token in (BASE, CASE):
        return token[1:]
    if token == CASES:
        return "cases"
    if token == METHODS:
        return "methods"
    number = slot_number(token)
    if number is not None:
        return f"m{number}"
    return "base"


def _standins(body: str) -> tuple[str, dict[str, str]]:
    """The body with each distinct slot token replaced by a stand-in name, and the token each
    stand-in stands for."""
    origin: dict[str, str] = {}
    by_token: dict[str, str] = {}

    def replace(token: str) -> str:
        if token not in by_token:
            width = len(token) - 1
            digits = format(len(by_token), "x")
            standin = ("z" + digits.rjust(width, "0"))[: len(token)]
            by_token[token] = standin
            origin[standin] = token
        return by_token[token]

    return _sub_slots(body, replace), origin


def _restored(text: str, origin: Mapping[str, str]) -> str:
    """The text with each stand-in name written back as the slot token it stands for."""
    if not origin:
        return text
    names = "|".join(re.escape(name) for name in sorted(origin, key=len, reverse=True))
    pattern = re.compile(rf"(?<![A-Za-z0-9_])(?:{names})(?![A-Za-z0-9_])")
    return pattern.sub(lambda match: origin[match.group(0)], text)


def _slot_fault(name: str, outline: Outline) -> bool:
    """Whether this name is no method slot of the outline or past the methods it holds."""
    number = slot_number(name)
    return number is None or number > len(outline.methods)


def _names_fault(ref: str, name: str, outline: Outline) -> str:
    """The refusal of an alias or method in prose that names no slot of the outline."""
    return (
        f"{ref} names {name}; prose in an outline names @base, @case and @method1 to "
        f"@method{len(outline.methods)}"
    )


def standing_fault(body: str, outline: Outline) -> str | None:
    """Why a body cannot stand in this outline, or none where it can."""
    parsed, origin = _standins(body)
    found = placeholders(parsed)
    fault = prose_fault(_sub_slots(body, _prose_name))
    if fault is not None:
        return fault
    entries = {entry.id for group in outline.groups for entry in group.entries}
    for placed in found:
        for ref in placed.term.refs:
            text = _restored(ref.text, origin)
            if ref.kind in ("part", "share", "param", "run"):
                return f"{text} names a row, a parameter or a run, which belong to one report"
            if ref.kind in ("score", "meta"):
                alias = origin.get(ref.owner, ref.owner)
                if alias not in (BASE, CASE):
                    return _names_fault(text, alias, outline)
                if ref.kind == "score":
                    method = origin.get(ref.method_id or "", ref.method_id or "")
                    if ref.method_id is None or _slot_fault(method, outline):
                        return _names_fault(text, method, outline)
            if ref.kind == "total":
                if ref.method_id is not None:
                    method = origin.get(ref.method_id, ref.method_id)
                    if _slot_fault(method, outline):
                        return _names_fault(text, method, outline)
                owner = _restored(ref.owner, origin)
                if owner not in entries:
                    return f"{text} cites block {owner}, which the outline holds not"
    return None


def checked_outline(outline: Outline) -> Outline:
    """The outline, or Invalid naming the entry and the fault of the first narrative body that
    cannot stand."""
    for group in outline.groups:
        for entry in group.entries:
            if isinstance(entry, NarrativeBlock) and entry.body:
                fault = standing_fault(entry.body, outline)
                if fault is not None:
                    raise Invalid(f"entry {entry.id}: {fault}")
    return outline


def named_methods(document: ReportDocument, standing: Collection[str]) -> dict[str, str]:
    """Each method the report's blocks name, then those its standing bodies name, by the id of
    the block that first names it."""
    ordered: dict[str, str] = {}
    for group in document.groups:
        for block in group.blocks:
            for method_id in methods_of(block):
                ordered.setdefault(method_id, block.id)
    for group in document.groups:
        for block in group.blocks:
            if isinstance(block, NarrativeBlock) and block.id in standing:
                for placed in placeholders(block.body):
                    for ref in placed.term.refs:
                        if ref.kind in ("score", "total") and ref.method_id is not None:
                            ordered.setdefault(ref.method_id, block.id)
    return ordered


def outline_of(
    document: ReportDocument,
    method_words: Mapping[str, str],
    standing: Collection[str],
) -> Outline:
    """The outline a report is saved as: its groups and blocks as entries, methods numbered in the
    order they are named, and the prose named in standing kept in slots."""
    narratives = {
        block.id: block
        for group in document.groups
        for block in group.blocks
        if isinstance(block, NarrativeBlock)
    }
    for block_id in standing:
        narrative = narratives.get(block_id)
        if narrative is None or not narrative.body:
            raise Invalid(f"{block_id} is no prose of the report")
    ordered = list(named_methods(document, standing))
    slots = _Slots(base_of(document), ordered)
    groups: list[TemplateGroup] = []
    bodies: dict[str, str] = {}
    for group in document.groups:
        entries: list[TemplateEntry] = []
        for block in group.blocks:
            if isinstance(block, NarrativeBlock):
                title = "" if cites(block.title) else block.title
                if block.id in standing:
                    body = _body_in_slots(block.body, slots)
                    bodies[block.id] = body
                    entries.append(
                        NarrativeBlock(id=block.id, title=title, width=block.width, body=body)
                    )
                    continue
                if block.prompt:
                    prompt = block.prompt
                elif block.title.strip() and not cites(block.title):
                    prompt = block.title
                else:
                    prompt = group.title
                entries.append(
                    NarrativeBlock(id=block.id, title=title, width=block.width, prompt=prompt)
                )
                continue
            entries.append(_entry_of(block, slots, document.language))
        groups.append(
            TemplateGroup(
                id=group.id,
                title=group.title,
                description=group.description,
                place=group.place,
                entries=entries,
            )
        )
    outline = Outline(methods=[method_words[method_id] for method_id in ordered], groups=groups)
    for group in document.groups:
        for block in group.blocks:
            if isinstance(block, NarrativeBlock) and block.id in standing:
                fault = standing_fault(bodies[block.id], outline)
                if fault is not None:
                    raise Invalid(f"{block.id}: {fault}")
    return outline


def _group_position(document: ReportDocument, outline: Outline, index: int) -> int:
    """Where a group absent from the report lands: after the nearest earlier outline group the
    report holds, otherwise after its opening, and first where it has none."""
    positions = {group.id: place for place, group in enumerate(document.groups)}
    for previous in reversed(outline.groups[:index]):
        if previous.id in positions:
            return positions[previous.id] + 1
    opening = next(
        (place for place, group in enumerate(document.groups) if group.place == "opening"),
        None,
    )
    return 0 if opening is None else opening + 1


def _block_position(group: NamedGroup, before_ids: Sequence[str]) -> int:
    """Where a block lands in this group: after the nearest earlier outline entry that stands in
    the group, and at its start where none does."""
    standing = {block.id: index for index, block in enumerate(group.blocks)}
    for entry_id in reversed(before_ids):
        if entry_id in standing:
            return standing[entry_id] + 1
    return 0


def with_outline(document: ReportDocument, outline: Outline, filling: Filling) -> OutlineFilled:
    """The report with the outline's missing entries placed where their slots fill, and the entries
    that wait for what the filling lacks."""
    template_opening = next(
        (group.id for group in outline.groups if group.place == "opening"), None
    )
    report_opening = next((group.id for group in document.groups if group.place == "opening"), None)
    if (
        template_opening is not None
        and report_opening is not None
        and template_opening != report_opening
    ):
        raise Invalid(
            f"the report opens with {report_opening}, and the template with {template_opening}; "
            "a report has one opening"
        )
    placed: list[PlacedEntry] = []
    waiting: list[WaitingEntry] = []
    for group_index, outline_group in enumerate(outline.groups):
        for entry_index, entry in enumerate(outline_group.entries):
            if any(block.id == entry.id for block in document.blocks()):
                continue
            block, lacks = _written_entry(entry, filling, outline)
            if block is None:
                waiting.append(
                    WaitingEntry(
                        group_id=outline_group.id,
                        block_id=entry.id,
                        title=entry.title,
                        waits_for=lacks,
                    )
                )
                continue
            if not any(group.id == outline_group.id for group in document.groups):
                document = with_group(
                    document,
                    NamedGroup(
                        id=outline_group.id,
                        title=outline_group.title,
                        description=outline_group.description,
                        place=outline_group.place,
                        blocks=[],
                    ),
                    _group_position(document, outline, group_index),
                )
            before_ids = [
                previous.id
                for previous_group in outline.groups[:group_index]
                for previous in previous_group.entries
            ] + [previous.id for previous in outline_group.entries[:entry_index]]
            group = document.group(outline_group.id)
            position = _block_position(group, before_ids)
            document = with_block(document, outline_group.id, block, position)
            placed.append(PlacedEntry(group_id=outline_group.id, block_id=entry.id))
    return OutlineFilled(document=document, placed=placed, waiting=waiting)
