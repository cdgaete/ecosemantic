"""What a case changes, split over life-cycle stages: each stage's amount in the case less its
amount in the base, its share of the whole change and the running total after it."""

from __future__ import annotations

from collections.abc import Sequence

from ecosemantic.compute.boundary import count_alike
from ecosemantic.compute.labels import separate_label, stage_key, stage_label
from ecosemantic.compute.montecarlo import UNCHANGED
from ecosemantic.compute.reports import (
    BlockCause,
    HydratedSource,
    HydratedTable,
    TableColumn,
    TableRow,
    cited,
    keyed,
    printed_cell,
    separate_amounts,
    separate_by_none,
    separate_names,
    stage_entries,
    state_of_printed,
    unavailable_table,
)
from ecosemantic.compute.stages import StageSplit, stage_keys
from ecosemantic.compute.words import printed_literal, printed_number, printed_signed, said
from ecosemantic.errors import build_label
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import Database
from ecosemantic.ports.reports import AttributionBlock, Language

CLOSING = 1e-6


def _text(value: str | None) -> str:
    """A text as a reason prints it, empty where it states none."""
    return "" if value is None else value


def _database_text(database: Database | None, language: Language) -> str:
    """A database named by its name and build as a reason prints it."""
    if database is None:
        return said("workbook_no_database", language)
    return f"{database.name} {build_label(database.fingerprint)}"


def _separate_text(separate: Sequence[str], language: Language) -> str:
    """The stages a source leaves out as its labels join, and the word for none."""
    if not separate:
        return said("separate_none", language)
    return ", ".join(stage_label(stage, language) for stage in separate)


def _differing(base: HydratedSource, other: HydratedSource, language: Language) -> str | None:
    """Why the two sources are not compared, naming each field that differs with both values,
    and none where they are compared."""
    differences: list[str] = []
    if base.unit != other.unit:
        differences.append(
            said(
                "attribution_differs_unit",
                language,
                base=_text(base.unit),
                other=_text(other.unit),
            )
        )
    if base.quantity != other.quantity:
        differences.append(
            said(
                "attribution_differs_quantity",
                language,
                base=printed_literal(base.quantity, language),
                other=printed_literal(other.quantity, language),
            )
        )
    if base.reference_product != other.reference_product:
        differences.append(
            said(
                "attribution_differs_product",
                language,
                base=_text(base.reference_product),
                other=_text(other.reference_product),
            )
        )
    if base.database != other.database:
        differences.append(
            said(
                "attribution_differs_database",
                language,
                base=_database_text(base.database, language),
                other=_database_text(other.database, language),
            )
        )
    if not count_alike(base, other):
        differences.append(
            said(
                "attribution_differs_separate",
                language,
                base=_separate_text(separate_names(base), language),
                other=_separate_text(separate_names(other), language),
            )
        )
    return ", ".join(differences) or None


def _staged_amounts(split: StageSplit, scale: float) -> dict[str | None, float]:
    """Each counted stage's score times the scale."""
    return {part.stage: part.score * scale for part in split.counted}


def _separate_stage_names(*splits: StageSplit) -> list[str]:
    """Each stage reported separately across these splits, once, in the order met."""
    return list(
        dict.fromkeys(
            part.stage for split in splits for part in split.separate if part.stage is not None
        )
    )


def _separate_notes(
    base: HydratedSource,
    other: HydratedSource,
    base_split: StageSplit,
    other_split: StageSplit,
    unit: str,
    digits: int,
    language: Language,
    margin: float,
) -> list[str]:
    """The notes stating each stage reported separately with its amounts in both sources where they
    differ and once where they are equal."""
    base_amounts = {part.stage: part.score * base.quantity for part in base_split.separate}
    other_amounts = {part.stage: part.score * other.quantity for part in other_split.separate}
    avoided = {
        split.separate[-1].stage
        for split in (base_split, other_split)
        if split.avoided and split.separate
    }
    held = [name for name in _separate_stage_names(base_split, other_split) if name not in avoided]
    base_stages = base_split.model_copy(
        update={"separate": [part for part in base_split.separate if part.stage not in avoided]}
    )
    other_stages = other_split.model_copy(
        update={"separate": [part for part in other_split.separate if part.stage not in avoided]}
    )
    notes: list[str] = []
    if held:
        equal = all(
            name in base_amounts
            and name in other_amounts
            and abs(base_amounts[name] - other_amounts[name]) <= margin
            for name in held
        )
        if equal:
            stages = ", ".join(separate_amounts(base_stages, base.quantity, unit, digits, language))
            notes.append(said("separate_note", language, stages=stages))
        else:
            if base_stages.separate:
                stages = ", ".join(
                    separate_amounts(base_stages, base.quantity, unit, digits, language)
                )
                notes.append(
                    said("separate_note_source", language, source=base.label, stages=stages)
                )
            if other_stages.separate:
                stages = ", ".join(
                    separate_amounts(other_stages, other.quantity, unit, digits, language)
                )
                notes.append(
                    said("separate_note_source", language, source=other.label, stages=stages)
                )
    return notes


def _avoided_row(
    base_split: StageSplit,
    other_split: StageSplit,
    base: HydratedSource,
    other: HydratedSource,
    digits: int,
    language: Language,
) -> TableRow | None:
    """The row avoided products reported separately by either source state beside the total, and
    none where neither reports them."""
    base_part = base_split.separate[-1] if base_split.avoided and base_split.separate else None
    other_part = other_split.separate[-1] if other_split.avoided and other_split.separate else None
    if base_part is None and other_part is None:
        return None
    part = base_part if base_part is not None else other_part
    if part is None:
        return None
    label = part.stage
    base_amount = 0.0 if base_part is None else base_part.score * base.quantity
    other_amount = 0.0 if other_part is None else other_part.score * other.quantity
    change = other_amount - base_amount
    return TableRow(
        key=stage_key(label),
        label=separate_label(label, language),
        cells=[change, None, None],
        printed=[printed_signed(change, digits, language), "", ""],
        separate=True,
    )


def attribution_table(
    block: AttributionBlock,
    base: HydratedSource,
    other: HydratedSource,
    base_split: StageSplit,
    other_split: StageSplit,
    method: Method,
    language: Language,
) -> HydratedTable:
    """Each stage of either source's split, its change from the base to the other, its share of
    the whole change and the running total after it; unavailable where the sources differ or the
    stages do not close on the difference of the totals."""
    differing = _differing(base, other, language)
    if differing is not None:
        return unavailable_table(block, "unavailable", ["sources_differ"], differing)
    base_stages = base_split
    other_stages = other_split
    base_counted = base_stages.total * base.quantity
    other_counted = other_stages.total * other.quantity
    base_amounts = _staged_amounts(base_stages, base.quantity)
    other_amounts = _staged_amounts(other_stages, other.quantity)
    base_total = base_counted
    other_total = other_counted
    difference = other_total - base_total
    larger = max(
        abs(base_total),
        abs(other_total),
        sum(abs(amount) for amount in base_amounts.values()),
        sum(abs(amount) for amount in other_amounts.values()),
    )
    margin = UNCHANGED * larger
    closing = max(CLOSING * max(abs(base_total), abs(other_total)), margin)
    stages = list(dict.fromkeys([*base_amounts, *other_amounts]))
    base_parts = [*base_split.counted, *base_split.separate]
    other_parts = [*other_split.counted, *other_split.separate]
    known = {part.stage for part in base_parts}
    keys = stage_keys([*base_parts, *[part for part in other_parts if part.stage not in known]])
    entries = stage_entries(
        [
            (stage, (stage, base_amounts.get(stage, 0.0), other_amounts.get(stage, 0.0)))
            for stage in stages
        ],
        language,
        keys,
        by=lambda value: (value[1], value[2]),
    )
    ordered = [
        (key, label, base_amount, other_amount)
        for key, label, (_stage, base_amount, other_amount) in entries
    ]
    changes = [
        (
            key,
            label,
            0.0 if abs(other_amount - base_amount) <= margin else other_amount - base_amount,
        )
        for key, label, base_amount, other_amount in ordered
    ]
    if abs(sum(change for _key, _label, change in changes) - difference) > closing:
        return unavailable_table(
            block, "unavailable", ["does_not_close"], said("gap_does_not_close", language)
        )
    unprinted = ["share"]
    change_label = said("attribution_change", language)
    share_label = said("attribution_share", language)
    running_label = said("attribution_running", language)
    columns = [
        TableColumn(key="change", label=change_label, short_label=change_label, unit=method.unit),
        TableColumn(key="share", label=share_label, short_label=share_label, unit="%"),
        TableColumn(
            key="running", label=running_label, short_label=running_label, unit=method.unit
        ),
    ]
    rows: list[TableRow] = []
    running = base_total
    for index, (key, label, change) in enumerate(changes):
        running += change
        if index == len(changes) - 1:
            running = other_total
        if abs(running) <= margin:
            running = 0.0
        share = None if abs(difference) <= margin else 100 * change / difference
        cells: list[float | str | None] = [change, share, running]
        printed = [
            printed_signed(change, block.digits, language),
            printed_cell(share, columns[1], block.digits, language),
            printed_number(running, block.digits, language),
        ]
        rows.append(TableRow(key=key, label=label, cells=cells, printed=printed))
    avoided = _avoided_row(base_stages, other_stages, base, other, block.digits, language)
    rows = keyed([*rows, *([avoided] if avoided is not None else [])])
    changed = any(row.cells[0] != 0 for row in rows)
    unchanged = [row.label for row in rows if row.cells[0] == 0]
    notes: list[str] = []
    if not changed:
        if rows:
            notes.append(said("attribution_no_change", language))
    elif unchanged:
        notes.append(said("attribution_unchanged", language, stages=", ".join(unchanged)))
    notes.extend(
        _separate_notes(
            base, other, base_stages, other_stages, method.unit, block.digits, language, margin
        )
    )
    notes.extend(
        said("counts_every_stage_avoided", language, source=side.label)
        for side in (base, other)
        if side.counts_avoided and not separate_names(side)
    )
    causes: list[BlockCause] = [] if rows else ["no_rows"]
    reason = None if rows else said("reason_no_row", language, block=block.id)
    held = separate_by_none([base, other])
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=state_of_printed([row for row in rows if not row.separate], columns, unprinted),
            causes=causes,
            reason=reason,
            method_id=block.method_id,
            total=difference,
            columns=columns,
            rows=rows,
            unprinted=unprinted,
            notes=notes,
            separate=held,
        )
    )
