"""The split of a score by life-cycle stage: each stage's processes, their own parts and inputs."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel

from ecosemantic.compute.boundary import Holding, avoided_label_of, choice_of
from ecosemantic.compute.labels import distinct_keys, stage_key
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.refs import BackgroundRef, ForegroundRef, LinkedProcessRef
from ecosemantic.model.stages import stages_shown
from ecosemantic.ports.reports import Language, ReportedSeparately
from ecosemantic.ports.types import (
    AvoidedPart,
    Decomposition,
    InputPart,
    OwnPart,
    OwnParts,
    fraction_of,
)

StageInputKind = Literal["process", "remainder"]
NEGLIGIBLE_SHARE = 1e-9


class StageInput(BaseModel):
    """One input of a foreground process and its part of the score, or the one part standing for
    the inputs a cut-off folds away, which names no reference and no location."""

    kind: StageInputKind
    ref: BackgroundRef | ForegroundRef | LinkedProcessRef | None
    name: str
    location: str | None
    score: float
    fraction: float | None


class StageProcess(BaseModel):
    """One of the product system's own processes under its stage: its own part of the score, its
    direct emissions and its inputs, largest magnitude first."""

    ref: ForegroundRef | LinkedProcessRef
    name: str
    location: str | None
    score: float
    fraction: float | None
    direct: float
    inputs: list[StageInput]


class StagePart(BaseModel):
    """One life-cycle stage's part of the score and its processes; the part of a stage of None
    holds every process stating no stage."""

    stage: str | None
    score: float
    fraction: float | None
    processes: list[StageProcess]


class TakenAway(BaseModel):
    """One amount below zero a total counts: the label of its stage or process, its score and
    whether it is a substitution credit."""

    label: str
    score: float
    credit: bool


class StageSplit(BaseModel):
    """The stage parts counted in a total, those standing beside it, the total over the counted
    parts and the avoided products counted and standing beside it."""

    counted: list[StagePart]
    separate: list[StagePart]
    total: float
    avoided: list[AvoidedPart]
    counted_avoided: list[AvoidedPart]


def stage_keys(parts: Sequence[StagePart]) -> dict[str | None, str]:
    """Each stage's key, distinct over the whole model in the order of its parts."""
    keys = distinct_keys([stage_key(part.stage) for part in parts])
    return {part.stage: key for part, key in zip(parts, keys, strict=True)}


def _credits(avoided: Sequence[AvoidedPart], floor: float) -> list[TakenAway]:
    """Each stage's or unstaged process's counted avoided products summed, below zero and at
    least the floor, largest magnitude first."""
    grouped: dict[tuple[str, str], tuple[str, float]] = {}
    for entry in avoided:
        if entry.stage is not None:
            key = ("stage", entry.stage)
            label = entry.stage
        else:
            key = ("process", str(entry.taken_by))
            label = entry.taken_by_name
        _, total = grouped.get(key, (label, 0.0))
        grouped[key] = (label, total + entry.score)
    found = [
        TakenAway(label=label, score=total, credit=True)
        for label, total in grouped.values()
        if total < -floor
    ]
    return sorted(found, key=lambda one: abs(one.score), reverse=True)


def _others(
    parts: Sequence[StagePart], avoided: Sequence[AvoidedPart], floor: float
) -> list[TakenAway]:
    """Each stage or process below zero once its own counted avoided products are taken out,
    largest magnitude first."""
    found: list[TakenAway] = []
    for part in parts:
        in_stage = [entry.score for entry in avoided if entry.stage == part.stage]
        score = part.score - sum(in_stage)
        if part.stage is not None and score < -floor:
            found.append(TakenAway(label=part.stage, score=score, credit=False))
            continue
        for process in part.processes:
            take = sum(
                entry.score
                for entry in avoided
                if entry.stage == part.stage and entry.taken_by == process.ref
            )
            residual = process.score - take
            if residual < -floor:
                found.append(TakenAway(label=process.name, score=residual, credit=False))
    return sorted(found, key=lambda one: abs(one.score), reverse=True)


def taken_away(split: StageSplit) -> list[TakenAway]:
    """Each counted substitution credit and each other amount below zero the counted parts hold,
    each kind largest magnitude first with credits first: a credit is its counted avoided
    products below zero, and another amount is a stage below zero by its label or a process
    below zero by its name once its own counted avoided products are taken out; an amount within
    NEGLIGIBLE_SHARE of the gross is the solver's rounding and is none."""
    floor = NEGLIGIBLE_SHARE * sum(abs(part.score) for part in split.counted)
    return [
        *_credits(split.counted_avoided, floor),
        *_others(split.counted, split.counted_avoided, floor),
    ]


def _inputs(part: OwnPart, total: float, floor: float) -> list[StageInput]:
    """The process's inputs largest magnitude first, the ones under the floor summed into one."""
    kept = [one for one in part.inputs if abs(one.score) >= floor]
    folded = [one for one in part.inputs if abs(one.score) < floor]
    inputs = [
        StageInput(
            kind="process",
            ref=one.ref,
            name=one.name,
            location=one.location,
            score=one.score,
            fraction=fraction_of(one.score, total),
        )
        for one in sorted(kept, key=lambda one: abs(one.score), reverse=True)
    ]
    if folded:
        remainder = sum(one.score for one in folded)
        inputs.append(
            StageInput(
                kind="remainder",
                ref=None,
                name="remainder",
                location=None,
                score=remainder,
                fraction=fraction_of(remainder, total),
            )
        )
    return inputs


def _process(part: OwnPart, total: float, floor: float) -> StageProcess:
    """The process's own part under its stage."""
    return StageProcess(
        ref=part.ref,
        name=part.name,
        location=part.location,
        score=part.score,
        fraction=fraction_of(part.score, total),
        direct=part.direct,
        inputs=_inputs(part, total, floor),
    )


def _processes(parts: Sequence[OwnPart], total: float, floor: float) -> list[StageProcess]:
    """The processes of these own parts, largest magnitude first."""
    return sorted(
        (_process(part, total, floor) for part in parts),
        key=lambda one: abs(one.score),
        reverse=True,
    )


def default_decomposition(
    system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem]
) -> Decomposition:
    """The decomposition a caller naming none gets: by stage when any process of the system or
    its links states a life-cycle stage, by process otherwise."""
    shown = stages_shown(system, linked)
    if any(stage is not None for stages in shown.values() for stage in stages):
        return "stage"
    return "process"


def _passes_through(part: OwnPart) -> bool:
    """Whether a process of no stage holds no own part and passes a linked system through."""
    return part.stage is None and part.direct == 0 and not part.inputs and part.score == 0


def _only_avoided(part: OwnPart, avoided: Sequence[AvoidedPart]) -> bool:
    """Whether a process emits and takes nothing that is not avoided in its stage and holds an
    avoided exchange there the counted score leaves out."""
    return (
        part.direct == 0
        and not part.inputs
        and part.score == 0
        and any(
            not one.counted and one.taken_by == part.ref and one.stage == part.stage
            for one in avoided
        )
    )


def by_stage(parts: OwnParts, order: Sequence[str], cutoff: float) -> list[StagePart]:
    """The stages of the own parts in `order` and the processes of no stage last, each process
    and each input largest magnitude first, each input under `cutoff` of the total summed into
    one remainder, a counted avoided product among its taking process's inputs, and a process of
    no stage that only passes a linked system through or a process holding avoided products
    alone left out. Every fraction and the cut-off are of the counted score the stages add to."""
    total = parts.counted.value
    floor = cutoff * abs(total)
    stages: list[str | None] = [*order, None]
    grouped: dict[str | None, list[StageProcess]] = {stage: [] for stage in stages}
    counted = [entry for entry in parts.avoided if entry.counted]
    for part in _with_avoided(parts.parts, counted):
        if _passes_through(part) or _only_avoided(part, parts.avoided):
            continue
        grouped[part.stage].append(_process(part, total, floor))
    answer: list[StagePart] = []
    for stage in stages:
        processes = sorted(grouped[stage], key=lambda one: abs(one.score), reverse=True)
        if not processes:
            continue
        score = sum(process.score for process in processes)
        answer.append(
            StagePart(
                stage=stage,
                score=score,
                fraction=fraction_of(score, total),
                processes=processes,
            )
        )
    got = sum(part.score for part in answer)
    counted = parts.counted.value
    magnitudes = sum(abs(part.score) for part in parts.parts) + sum(
        abs(entry.score) for entry in parts.avoided if entry.counted
    )
    if abs(got - counted) > 1e-9 * magnitudes:
        raise Invalid(f"the split by stage sums to {got} and misses its total {counted}")
    return answer


def _with_avoided(parts: Sequence[OwnPart], entries: Sequence[AvoidedPart]) -> list[OwnPart]:
    """The own parts with each avoided product in the inputs and score of the part of its
    process at its stage, making a part for entries whose process has none there."""
    grouped: dict[tuple[ForegroundRef | LinkedProcessRef, str | None], list[AvoidedPart]] = {}
    for entry in entries:
        grouped.setdefault((entry.taken_by, entry.stage), []).append(entry)
    held = set((part.ref, part.stage) for part in parts)
    all_parts = list(parts)
    for (taken_by, stage), found in grouped.items():
        if (taken_by, stage) not in held:
            first = found[0]
            all_parts.append(
                OwnPart(
                    ref=taken_by,
                    stage=stage,
                    name=first.taken_by_name,
                    location=None,
                    direct=0.0,
                    inputs=[],
                    score=0.0,
                )
            )
    answer: list[OwnPart] = []
    for part in all_parts:
        found = grouped.get((part.ref, part.stage), [])
        taken = [
            InputPart(ref=one.ref, name=one.name, location=one.location, score=one.score)
            for one in found
        ]
        if not taken:
            answer.append(part)
            continue
        answer.append(
            part.model_copy(
                update={
                    "inputs": [*part.inputs, *taken],
                    "score": part.score + sum(one.score for one in taken),
                }
            )
        )
    return answer


def _separate_stage(
    stage: str,
    own_parts: Sequence[OwnPart],
    entries: Sequence[AvoidedPart],
    total: float,
    floor: float,
) -> StagePart:
    """The part of a stage reported separately, its own processes and the avoided products they
    take in it."""
    held = _with_avoided([part for part in own_parts if part.stage == stage], entries)
    processes = _processes(held, total, floor)
    score = sum(process.score for process in processes)
    return StagePart(
        stage=stage,
        score=score,
        fraction=fraction_of(score, total),
        processes=processes,
    )


def _avoided_stage(
    stage: str, entries: Sequence[AvoidedPart], total: float, floor: float
) -> StagePart:
    """The avoided products standing beside the total under one stage or label name."""
    processes = _processes(_with_avoided([], entries), total, floor)
    score = sum(process.score for process in processes)
    return StagePart(
        stage=stage,
        score=score,
        fraction=fraction_of(score, total),
        processes=processes,
    )


def stage_split(
    parts: OwnParts,
    holding: Holding,
    separately: ReportedSeparately | None,
    language: Language,
    cutoff: float = 0.0,
) -> StageSplit:
    """The split of a source's own parts: its counted stages with their counted avoided products
    inside them, the stages reported separately as declared with their avoided products inside
    them, and last the avoided products standing beside the total under their label."""
    choice = choice_of(separately)
    total = parts.counted.value
    floor = cutoff * abs(total)
    named = list(choice.stages or [])
    named_set = set(named)
    counted = [
        part for part in by_stage(parts, holding.stages, cutoff) if part.stage not in named_set
    ]
    last = avoided_label_of(holding, choice, language)
    own: dict[str, StagePart] = {}
    for stage in named:
        if stage in holding.only_avoided:
            entries = [
                entry for entry in parts.avoided if not entry.counted and entry.stage == stage
            ]
            own[stage] = _avoided_stage(stage, entries, total, floor)
        elif stage in holding.stages:
            own[stage] = _separate_stage(
                stage,
                parts.separate,
                [entry for entry in parts.avoided if not entry.counted and entry.stage == stage],
                total,
                floor,
            )
    outside = [
        entry for entry in parts.avoided if not entry.counted and entry.stage not in named_set
    ]
    separate = [own[stage] for stage in named if stage != last and stage in own]
    avoided: list[AvoidedPart] = []
    if last is not None:
        base = own.get(last)
        score = (base.score if base is not None else 0.0) + sum(entry.score for entry in outside)
        processes = [
            *(base.processes if base is not None else []),
            *_processes(_with_avoided([], outside), total, floor),
        ]
        processes.sort(key=lambda one: abs(one.score), reverse=True)
        separate.append(
            StagePart(
                stage=last,
                score=score,
                fraction=fraction_of(score, total),
                processes=processes,
            )
        )
        avoided = [
            entry
            for entry in parts.avoided
            if not entry.counted and (entry.stage not in named_set or entry.stage == last)
        ]
    counted_avoided = [entry for entry in parts.avoided if entry.counted]
    return StageSplit(
        counted=counted,
        separate=separate,
        total=total,
        avoided=avoided,
        counted_avoided=counted_avoided,
    )
