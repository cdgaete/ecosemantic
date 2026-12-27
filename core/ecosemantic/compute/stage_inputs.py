"""What one stage of a product system takes in and emits, as a table."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ecosemantic.compute.labels import stage_key, stage_label
from ecosemantic.compute.reports import (
    HydratedSource,
    HydratedTable,
    computed_row,
    keyed,
    located,
    process_key,
    rest_row,
    score_column,
    scored_table,
    share_kind,
    unavailable_table,
)
from ecosemantic.compute.stages import NEGLIGIBLE_SHARE, StagePart, StageProcess, StageSplit
from ecosemantic.compute.words import said
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, ForegroundRef, LinkedProcessRef
from ecosemantic.ports.reports import ContributionBlock, Language
from ecosemantic.ports.types import listed


@dataclass(frozen=True)
class _Entry:
    """One row of a stage's inputs before its cut and its scale."""

    key: str
    label: str
    score: float


def _supplier_entries(processes: Sequence[StageProcess]) -> list[_Entry]:
    """One entry per supplier the stage's processes draw on, its score summed over them."""
    summed: dict[
        BackgroundRef | ForegroundRef | LinkedProcessRef, tuple[float, str, str | None]
    ] = {}
    for process in processes:
        for one in process.inputs:
            if one.ref is None:
                raise Invalid(f"the input {one.name!r} of {process.name!r} names no reference")
            held = summed.get(one.ref)
            if held is None:
                summed[one.ref] = (one.score, one.name, one.location)
            else:
                summed[one.ref] = (held[0] + one.score, held[1], held[2])
    return [
        _Entry(process_key(ref), located(name, location), score)
        for ref, (score, name, location) in summed.items()
    ]


def _direct_entries(processes: Sequence[StageProcess], language: Language) -> list[_Entry]:
    """One entry per process of the stage with direct emissions."""
    return [
        _Entry(
            f"direct_{process_key(process.ref)}",
            said(
                "stage_direct",
                language,
                process=located(process.name, process.location),
            ),
            process.direct,
        )
        for process in processes
    ]


def _entries(part: StagePart, language: Language) -> list[_Entry]:
    """The stage's supplier and direct rows, largest magnitude first."""
    entries = [
        *_supplier_entries(part.processes),
        *_direct_entries(part.processes, language),
    ]
    ordered = sorted(entries, key=lambda one: abs(one.score), reverse=True)
    if not ordered:
        return []
    floor = NEGLIGIBLE_SHARE * abs(ordered[0].score)
    return [one for one in ordered if one.score != 0 and abs(one.score) >= floor]


def stage_inputs_table(
    block: ContributionBlock,
    source: HydratedSource,
    split: StageSplit,
    method: Method,
    language: Language,
) -> HydratedTable:
    """One stage's suppliers and direct emissions, each times the source's quantity, with the
    stage's own score as the total and its shares withheld where a credit hides the net total."""
    stages = [*split.counted, *split.separate]
    part = next(
        (one for one in stages if one.stage == block.stage or stage_key(one.stage) == block.stage),
        None,
    )
    if part is None and any(entry.stage == block.stage for entry in split.avoided):
        last = split.separate[-1]
        return unavailable_table(
            block,
            "unavailable",
            ["stage_missing"],
            f"{block.stage!r} holds avoided products alone, reported separately as "
            f"{stage_label(last.stage, language)!r}",
        )
    if part is None:
        held = ", ".join(stage_label(one.stage, language) for one in stages)
        return unavailable_table(
            block,
            "unavailable",
            ["stage_missing"],
            f"the model of {block.alias} holds no stage {block.stage!r}; it holds {held}",
        )
    scale = source.quantity
    total = part.score * scale
    entries = _entries(part, language)
    shown, cut = listed(
        [entry.score for entry in entries],
        part.score,
        block.top_n,
        block.cutoff,
    )
    rows = [
        computed_row(entry.key, entry.label, entry.score * scale, total)
        for entry in entries[:shown]
    ]
    rows.extend(rest_row(cut, scale, total, language))
    rows = keyed(rows)
    columns = score_column(method, method.unit, share_kind(block), language)
    return scored_table(
        block=block,
        rows=rows,
        columns=columns,
        total=total,
        cut=cut,
        first_note=said("line_stage", language, stage=stage_label(part.stage, language)),
        noun=said("rest_input", language),
        nouns=said("rest_inputs", language),
        scale=scale,
        unit=method.unit,
        language=language,
        split=None,
        separate_lines=[],
    )
