"""What a product system counts when stages or avoided products stand beside its total."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from ecosemantic.compute.labels import avoided_word
from ecosemantic.compute.words import said
from ecosemantic.model.entities import Process, ProductSystem
from ecosemantic.model.refs import BackgroundRef, SystemRef
from ecosemantic.model.separate import Separate
from ecosemantic.model.stages import documents, stage_chain, stages_shown
from ecosemantic.ports.reports import Language, ReportedSeparately


class Counted(Protocol):
    """A side of a comparison together with what it counts and reports separately."""

    @property
    def stages_out(self) -> Sequence[str]: ...

    @property
    def counted(self) -> Sequence[str]: ...

    @property
    def counts_avoided(self) -> bool: ...

    @property
    def separates_avoided(self) -> bool: ...


class StatedCounts(Counted, Protocol):
    """A source that counts stages and states the unit of its product."""

    @property
    def unit(self) -> str | None: ...


def count_alike(one: Counted, other: Counted) -> bool:
    """Whether two sides leave out and count alike, and neither counts avoided products while
    the other separates some, unless each does both."""
    if bool(one.stages_out) != bool(other.stages_out):
        return False
    if (set(one.stages_out) & set(other.counted)) or (set(other.stages_out) & set(one.counted)):
        return False
    both = (
        one.counts_avoided
        and one.separates_avoided
        and other.counts_avoided
        and other.separates_avoided
    )
    if both:
        return set(one.stages_out) == set(other.stages_out)
    clash = (one.counts_avoided and other.separates_avoided) or (
        other.counts_avoided and one.separates_avoided
    )
    return not clash


def comparable(one: StatedCounts, other: StatedCounts) -> bool:
    """Whether two sources compare: they count alike and state the same product unit."""
    return count_alike(one, other) and one.unit == other.unit


def choice_of(separately: ReportedSeparately | None) -> ReportedSeparately:
    """The choice a source states, both questions open where it states none."""
    return ReportedSeparately() if separately is None else separately


class Holding(BaseModel):
    """What the model of a source holds: the avoided products it names, the stages it states,
    those holding avoided products alone, the stages the avoided products are taken in and
    whether a process has no stage."""

    model_config = ConfigDict(frozen=True)

    avoided: list[str]
    stages: list[str]
    only_avoided: list[str]
    avoided_in: list[str | None]
    unstaged: bool


@dataclass(frozen=True)
class CountedState:
    """What a source counts and reports separately, and whether it counts or separates
    avoided products."""

    stages_out: list[str]
    counted: list[str]
    counts_avoided: bool
    separates_avoided: bool


def _only_avoided_stage(processes: Sequence[Process]) -> bool:
    """Whether a stage holds avoided products and nothing else: none of its processes emits or
    takes an unmarked background or linked input, while a foreground input of its own system is
    ignored."""
    found = False
    for process in processes:
        for exchange in process.exchanges:
            if exchange.avoided:
                found = True
            if exchange.type == "elementary":
                return False
            if exchange.supplied() and not exchange.avoided:
                if isinstance(exchange.input, BackgroundRef | SystemRef):
                    return False
    return found


def holding(system: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem]) -> Holding:
    """The avoided products, stages and stages holding avoided products alone of the system and
    every system it links."""
    docs = documents(system, linked)
    shown = stages_shown(system, linked)
    avoided: list[str] = []
    avoided_in: list[str | None] = []
    for doc in docs:
        for process in doc.processes:
            stages_here = shown.get((doc.id, process.code), frozenset())
            for exchange in process.exchanges:
                if not exchange.avoided:
                    continue
                if not stages_here:
                    continue
                if exchange.name not in avoided:
                    avoided.append(exchange.name)
                ordered = sorted(stage for stage in stages_here if stage is not None)
                if None in stages_here:
                    ordered.append(None)
                for stage in ordered:
                    if stage not in avoided_in:
                        avoided_in.append(stage)
    stages = stage_chain(system, linked)
    only_avoided = []
    for stage in stages:
        processes = [
            process
            for doc in docs
            for process in doc.processes
            if stage in shown.get((doc.id, process.code), frozenset())
        ]
        if _only_avoided_stage(processes):
            only_avoided.append(stage)
    return Holding(
        avoided=avoided,
        stages=stages,
        only_avoided=only_avoided,
        avoided_in=avoided_in,
        unstaged=any(None in stages_here for stages_here in shown.values()),
    )


def counted_of(holding: Holding, separately: ReportedSeparately | None) -> CountedState:
    """What a source reports separately and counts, and whether it counts or separates avoided
    products, from what the model holds and the source's choice."""
    choice = choice_of(separately)
    named = list(choice.stages or [])
    avoided = bool(choice.avoided_products)
    stages_out = [stage for stage in named if stage not in holding.only_avoided]
    counted: list[str] = []
    for stage in holding.stages:
        if stage in stages_out:
            continue
        if stage in holding.only_avoided and (avoided or stage in named):
            continue
        counted.append(stage)
    reported = set(named)
    counts_avoided = any(not avoided and stage not in reported for stage in holding.avoided_in)
    separates_avoided = bool(holding.avoided) and (
        avoided or any(stage in reported for stage in holding.avoided_in)
    )
    return CountedState(
        stages_out=stages_out,
        counted=counted,
        counts_avoided=counts_avoided,
        separates_avoided=separates_avoided,
    )


def separate_of(holding: Holding, separately: ReportedSeparately | None) -> Separate:
    """The calculation choice a source's reported choices make, the named stages in the model's
    order and a stage holding avoided products alone left out where every avoided product
    already stands beside the total."""
    choice = choice_of(separately)
    avoided = bool(choice.avoided_products)
    named = set(choice.stages or [])
    stages = tuple(
        stage
        for stage in holding.stages
        if stage in named and not (avoided and stage in holding.only_avoided)
    )
    return Separate(avoided_products=avoided, stages=stages)


def avoided_label_of(
    holding: Holding, separately: ReportedSeparately | None, language: Language
) -> str | None:
    """The name avoided products standing beside the total are read by, and None where none
    stands beside it."""
    choice = choice_of(separately)
    named = list(choice.stages or [])
    named_set = set(named)
    if choice.avoided_products and any(stage not in named_set for stage in holding.avoided_in):
        return choice.label or said("avoided_products", language)
    only = [stage for stage in named if stage in holding.only_avoided]
    if only:
        return only[-1]
    return None


def _listed(names: Sequence[str]) -> str:
    """These names as prose lists them, with `and` before the last."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + f" and {names[-1]}"


def _avoided_refusal(holding: Holding, name: str) -> str:
    """Why a source of a model holding avoided products must say whether they are counted."""
    count = len(holding.avoided)
    noun = "avoided product" if count == 1 else "avoided products"
    lower = "it lowers" if count == 1 else "they lower"
    reported = "it is" if count == 1 else "they are"
    return (
        f"the model of {name} takes {count} {noun}, {_listed(holding.avoided)}. "
        f"Counted, {lower} the total. Say whether {reported} reported separately, as "
        'reported_separately={"avoided_products": true}, or counted, as false'
    )


def _stages_refusal(holding: Holding, name: str) -> str:
    """Why a source of a model stating stages must say which are reported separately."""
    return (
        f"the model of {name} states the stages {', '.join(holding.stages)}. "
        "Say which of them are reported separately, as "
        'reported_separately={"stages": ["<stage>"]}, or reported_separately={"stages": []} '
        "where every one counts."
    )


def decided(holding: Holding, separately: ReportedSeparately | None) -> bool:
    """Whether the choice answers every question the model asks."""
    choice = choice_of(separately)
    avoided_undecided = bool(holding.avoided) and choice.avoided_products is None
    stages_undecided = bool(holding.stages) and choice.stages is None
    return not (avoided_undecided or stages_undecided)


def missing_stages(
    holding: Holding,
    separately: ReportedSeparately | None,
    name: str,
    language: Language,
) -> str | None:
    """Why a name reported separately is no stage of the model, naming it and the stages held,
    and None where every name is held."""
    choice = choice_of(separately)
    named = list(choice.stages or [])
    missing = [stage for stage in named if stage not in holding.stages]
    if not missing:
        return None
    return said(
        "reason_stage_missing",
        language,
        system=name,
        named=", ".join(repr(stage) for stage in missing),
        held=", ".join(holding.stages) or said("separate_none", language),
    )


def nothing_counted(
    holding: Holding,
    separately: ReportedSeparately | None,
    name: str,
    language: Language,
) -> str | None:
    """Why the choice leaves nothing counted, and None where a process has no stage or a stage
    counts."""
    if not holding.stages or holding.unstaged:
        return None
    if counted_of(holding, separately).counted:
        return None
    return said("reason_nothing_counted", language, system=name)


def pinning_refusal(
    holding: Holding, separately: ReportedSeparately | None, name: str
) -> str | None:
    """Why a source of this model cannot be pinned with these choices, and None where it can:
    an undecided choice the model needs, a stage the model holds not, a label naming a counted
    stage, or nothing left counted."""
    choice = choice_of(separately)
    if not decided(holding, choice):
        undecided: list[str] = []
        if holding.avoided and choice.avoided_products is None:
            undecided.append(_avoided_refusal(holding, name))
        if holding.stages and choice.stages is None:
            undecided.append(_stages_refusal(holding, name))
        return ". ".join(undecided)
    refusal = missing_stages(holding, choice, name, "en")
    if refusal is not None:
        return refusal
    states = counted_of(holding, choice)
    if not choice.label and avoided_label_of(holding, choice, "en") == said(
        "avoided_products", "en"
    ):
        named_word = next((stage for stage in states.counted if avoided_word(stage)), None)
        if named_word is not None:
            return (
                f"the counted stage {named_word!r} has the name the avoided products are read "
                "by; give them a label of their own, or report that stage separately"
            )
    if choice.label and choice.label in states.counted:
        return (
            f"the counted stage {choice.label!r} is the name given as the label; give the avoided "
            "products another label, or report that stage separately"
        )
    return nothing_counted(holding, choice, name, "en")
