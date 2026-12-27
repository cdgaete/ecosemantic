"""One source's impact under several methods, one life-cycle stage a column."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ecosemantic.compute.labels import (
    avoided_word,
    separate_label,
    short_label,
    stage_key,
    stage_label,
)
from ecosemantic.compute.reports import (
    BlockCause,
    Cell,
    HydratedSource,
    HydratedTable,
    TableColumn,
    TableRow,
    cited,
    family_of,
    printed_rows,
    unavailable_table,
)
from ecosemantic.compute.stages import StagePart, StageSplit, stage_keys
from ecosemantic.compute.words import said
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.ports.reports import Language, StageMatrixBlock

_TOTAL_HEAD_LIMIT = 60


@dataclass(frozen=True)
class _HeldMethod:
    """One method the database holds under a stage matrix: the method, its parts by stage and the
    split over the shown stages."""

    method: Method
    parts: Mapping[str | None, StagePart]
    split: StageSplit


def _shown_stages(block: StageMatrixBlock, model: Sequence[str | None]) -> list[str]:
    """The stage columns the block shows: the declared ones in their order, else the named stages
    of the chain."""
    if block.stages is not None:
        return list(block.stages)
    return [stage for stage in model if stage is not None]


def _split_of(split: StageSplit, shown: Sequence[str]) -> StageSplit:
    """The shown parts of each side of a split, its total where every counted part is shown and
    the sum of the shown ones otherwise."""
    counted_by_stage = {part.stage: part for part in split.counted}
    separate_by_stage = {part.stage: part for part in split.separate}
    counted = [counted_by_stage[stage] for stage in shown if stage in counted_by_stage]
    separate = [separate_by_stage[stage] for stage in shown if stage in separate_by_stage]
    total = (
        split.total if len(counted) == len(split.counted) else sum(part.score for part in counted)
    )
    shown_set = set(shown)
    return StageSplit(
        counted=counted,
        separate=separate,
        total=total,
        avoided=list(split.avoided),
        counted_avoided=[entry for entry in split.counted_avoided if entry.stage in shown_set],
    )


def _reading(
    block: StageMatrixBlock,
    method_id: str,
    methods: Mapping[str, Method],
    splits: Mapping[str, StageSplit],
) -> tuple[Method, StageSplit] | None:
    """The method the database holds under this id and its stage split, or None where it holds
    none; Invalid for a held method the splits hold none of."""
    method = methods.get(method_id)
    if method is None:
        return None
    split = splits.get(method_id)
    if split is None:
        raise Invalid(f"the stage matrix holds no split of {block.alias} under {method_id}")
    return method, split


def _column_stage_keys(shown: Sequence[str], model_keys: Mapping[str | None, str]) -> list[str]:
    """The key of each shown stage, over the model's keys with the table's own unit and total
    keys taken first."""
    taken = {"unit", "total"}
    answer: list[str] = []
    for stage in shown:
        base = model_keys.get(stage, stage_key(stage))
        key = base
        index = 2
        while key in taken:
            key = f"{base}_{index}"
            index += 1
        taken.add(key)
        answer.append(key)
    return answer


def _stage_columns(
    shown: Sequence[str],
    model_keys: Mapping[str | None, str],
    separate: Sequence[str],
    language: Language,
) -> list[TableColumn]:
    """One column per shown stage, its key taken over the model and its head naming a stage
    reported separately."""
    keys = _column_stage_keys(shown, model_keys)
    columns: list[TableColumn] = []
    for stage, key in zip(shown, keys, strict=True):
        label = (
            separate_label(stage, language) if stage in separate else stage_label(stage, language)
        )
        columns.append(
            TableColumn(key=key, label=label, short_label=label, separate=stage in separate)
        )
    return columns


def _resolved_shown(shown: Sequence[str], split: StageSplit | None) -> list[str]:
    """Each declared stage as the split names it: a declared avoided products key or word names
    the avoided label's column where its key is the shared one."""
    if split is None:
        return list(shown)
    actual = {part.stage for part in [*split.counted, *split.separate] if part.stage is not None}
    avoided = split.separate[-1].stage if split.avoided and split.separate else None
    answer: list[str] = []
    for stage in shown:
        if stage in actual:
            answer.append(stage)
        elif (
            avoided is not None
            and stage_key(avoided) == "avoided_products"
            and (stage == "avoided_products" or avoided_word(stage))
        ):
            answer.append(avoided)
        else:
            answer.append(stage)
    return answer


def _ordered_shown(shown: Sequence[str], split: StageSplit | None) -> list[str]:
    """The shown stages with the counted ones first and the parts beside the total last, each
    keeping the author's order."""
    if split is None:
        return list(shown)
    separate = {part.stage for part in split.separate if part.stage is not None}
    return [
        *(stage for stage in shown if stage not in separate),
        *(stage for stage in shown if stage in separate),
    ]


def _total_head(
    shown: Sequence[str],
    model: Sequence[str | None],
    counted: Sequence[str],
    separate: Sequence[str],
    language: Language,
) -> tuple[str, str, str | None]:
    """The word a total column is headed by, its full words, and the stages a note names where
    the head states no stage: Total alone where every part of the split is in it, a range where
    the counted stages stand side by side with no named stage of the model left out, and every
    counted stage named otherwise, while the words run past sixty characters the head reads
    Total and the note names them."""
    total = said("total", language)
    if not counted:
        return total, total, None
    named = [stage for stage in model if stage is not None]
    shown_held = [stage for stage in shown if stage in named]
    complete = (
        None not in model
        and set(shown_held) == set(named)
        and not set(separate).intersection(shown_held)
    )
    if complete:
        return total, total, None
    stages = ", ".join(stage_label(stage, language) for stage in counted)
    if len(counted) == 1:
        head = said("matrix_total_of", language, stages=stage_label(counted[0], language))
    else:
        indices = [shown.index(stage) for stage in counted]
        first, last = min(indices), max(indices)
        counted_set = set(counted)
        no_named_left_out = set(named).issubset(set(shown))
        side_by_side = no_named_left_out and all(
            shown[index] in counted_set for index in range(first, last + 1)
        )
        if side_by_side:
            head = said(
                "matrix_total",
                language,
                first=stage_label(counted[0], language),
                last=stage_label(counted[-1], language),
            )
        else:
            head = said("matrix_total_of", language, stages=stages)
    if len(head) > _TOTAL_HEAD_LIMIT:
        return total, head, stages
    return head, head, None


def _labels(block: StageMatrixBlock, method_id: str, method: Method | None) -> str:
    """The label of a method row: the block's own, else the category's short label, else the
    method id where the database holds no method."""
    if method_id in block.labels:
        return block.labels[method_id]
    return method_id if method is None else short_label(method)


def _row_cells(
    read: _HeldMethod | None,
    model: Sequence[str] | None,
    shown: Sequence[str],
    separate: Sequence[str],
    scale: float,
    language: Language,
    with_total: bool,
) -> list[Cell]:
    """The unit, each shown stage's scaled score or the word for a stage the model holds not, and
    the total scaled over the counted stages where a total column stands."""
    unit_cell: Cell = None if read is None else read.method.unit
    cells: list[Cell] = [unit_cell]
    separate_set = set(separate)

    def stage_cell(stage: str) -> Cell:
        if read is not None and stage in read.parts:
            return read.parts[stage].score * scale
        if (model is not None and stage not in model) or read is not None:
            return said("not_declared", language)
        return None

    cells.extend(stage_cell(stage) for stage in shown if stage not in separate_set)
    if with_total:
        if read is None or not read.split.counted:
            cells.append(None)
        else:
            cells.append(read.split.total * scale)
    cells.extend(stage_cell(stage) for stage in shown if stage in separate_set)
    return cells


def _row(
    block: StageMatrixBlock,
    method_id: str,
    read: _HeldMethod | None,
    model: Sequence[str] | None,
    shown: Sequence[str],
    separate: Sequence[str],
    scale: float,
    language: Language,
    with_total: bool,
) -> TableRow:
    """One method's row of the matrix."""
    method = None if read is None else read.method
    return TableRow(
        key=method_id,
        label=_labels(block, method_id, method),
        cells=_row_cells(read, model, shown, separate, scale, language, with_total),
        printed=[],
        unit=None if method is None else method.unit,
        method_id=method_id,
        family=None if method is None else family_of(method),
    )


def matrix_table(
    block: StageMatrixBlock,
    source: HydratedSource,
    splits: Mapping[str, StageSplit],
    methods: Mapping[str, Method],
    language: Language,
) -> HydratedTable:
    """One source's impact under the block's methods, one row each, with its unit, one column a
    shown life-cycle stage and a total column over the stages counted among those shown, none
    where every shown stage is reported separately. A method the database holds not stands as a
    row with no figure and no unit, a declared stage the model holds not prints `not_declared`,
    and the stages and processes left out are named under the table."""
    if source.state != "ok":
        return unavailable_table(
            block,
            "unavailable",
            ["source_unread"],
            f"{block.alias} is {source.state}: {source.reason}",
        )
    model: list[str | None] = []
    model_parts: list[StagePart] = []
    first_split: StageSplit | None = None
    for method_id in block.method_ids:
        reading = _reading(block, method_id, methods, splits)
        if reading is None:
            continue
        first_split = reading[1]
        model = [
            *(part.stage for part in first_split.counted),
            *(part.stage for part in first_split.separate),
        ]
        model_parts = [*first_split.counted, *first_split.separate]
        break
    if any(method_id in methods for method_id in block.method_ids) and not any(
        stage is not None for stage in model
    ):
        name = source.name if source.name is not None else block.alias
        return unavailable_table(
            block,
            "unavailable",
            ["no_stages"],
            f"no process of {name} states a life_cycle_stage; "
            "state life_cycle_stage on the processes of the model",
        )
    missing = [method_id for method_id in block.method_ids if method_id not in methods]
    model_named = [stage for stage in model if stage is not None]
    model_keys = stage_keys(model_parts)
    shown = _ordered_shown(_resolved_shown(_shown_stages(block, model), first_split), first_split)
    read: dict[str, _HeldMethod] = {}
    for method_id in block.method_ids:
        reading = _reading(block, method_id, methods, splits)
        if reading is None:
            continue
        method, split = reading
        read[method_id] = _HeldMethod(
            method=method,
            parts={part.stage: part for part in [*split.counted, *split.separate]},
            split=_split_of(split, shown),
        )
    first_read = next(iter(read.values()), None)
    separate = (
        [part.stage for part in first_read.split.separate if part.stage is not None]
        if first_read is not None
        else []
    )
    shown_held = [stage for stage in shown if stage in model_named]
    all_separate = (
        first_read is not None
        and bool(shown_held)
        and not first_read.split.counted
        and bool(first_read.split.separate)
    )
    with_total = block.total and not all_separate
    unit = said("source_unit", language)
    stage_columns = _stage_columns(shown, model_keys, separate, language)
    separate_set = set(separate)
    columns = [TableColumn(key="unit", label=unit, short_label=unit)]
    columns.extend(
        column
        for stage, column in zip(shown, stage_columns, strict=True)
        if stage not in separate_set
    )
    counted = (
        []
        if first_read is None
        else [part.stage for part in first_read.split.counted if part.stage is not None]
    )
    adds: str | None = None
    if with_total:
        head, full, adds = _total_head(shown, model, counted, separate, language)
        columns.append(TableColumn(key="total", label=full, short_label=head))
    columns.extend(
        column for stage, column in zip(shown, stage_columns, strict=True) if stage in separate_set
    )
    rows: list[TableRow] = []
    for method_id in block.method_ids:
        rows.append(
            _row(
                block,
                method_id,
                read.get(method_id),
                model_named if read else None,
                shown,
                separate,
                source.quantity,
                language,
                with_total,
            )
        )
    notes: list[str] = []
    if adds is not None:
        notes.append(said("matrix_total_adds", language, stages=adds))
    if all_separate:
        notes.append(said("matrix_all_separate", language))
    left_out = [stage_label(stage, language) for stage in model if stage not in shown]
    if left_out:
        notes.append(said("matrix_left_out", language, stages=", ".join(left_out)))
    causes: list[BlockCause] = []
    reasons: list[str] = []
    if missing:
        causes.append("method_missing")
        reasons.extend(
            f"the database of {block.alias} holds no method {method_id}" for method_id in missing
        )
    no_declared_held = block.stages is not None and not shown_held and first_read is not None
    if block.total and no_declared_held:
        causes.append("stage_missing")
        absent_declared = [stage for stage in shown if stage not in model_named]
        reasons.append(
            f"the model of {block.alias} holds no stage named {', '.join(absent_declared)}"
        )
    if not read or "stage_missing" in causes:
        state = "unavailable"
    elif causes:
        state = "partial"
    else:
        state = "ok"
    printed = printed_rows(rows, columns, block.digits, language)
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=state,
            causes=causes,
            reason="; ".join(reasons) or None,
            columns=columns,
            rows=printed,
            missing=missing,
            notes=notes,
            separate=separate,
        )
    )
