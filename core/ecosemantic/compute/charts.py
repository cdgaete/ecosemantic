"""A hydrated table as the chart its marks draw: scales, ticks, bars and intervals placed by the
core as fractions of the plot's width."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from typing import TYPE_CHECKING, Annotated, Literal, NamedTuple, get_args

from pydantic import BaseModel, Field

from ecosemantic.compute.boundary import comparable
from ecosemantic.compute.labels import row_key
from ecosemantic.compute.montecarlo import UNCHANGED, constant
from ecosemantic.compute.stage_layout import label_lines, text_width
from ecosemantic.compute.words import (
    printed_change,
    printed_distribution_share,
    printed_number,
    printed_share,
    printed_signed,
    printed_tick,
    said,
)
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import BandMark, ComparisonBlock, Language, SensitivityBlock

if TYPE_CHECKING:
    from ecosemantic.compute.reports import HydratedSource, HydratedTable, RunDraws


class Tick(BaseModel):
    """One tick of a scale: its place as a fraction of the plot's width and its printed figure."""

    at: float
    printed: str


class Scale(BaseModel):
    """A chart's domain, the place zero stands at where it lies inside the domain, and its
    ticks."""

    low: float
    high: float
    zero: float | None
    ticks: list[Tick]


class Bins(BaseModel):
    """Draws counted in bins of one round width from a multiple of it."""

    width: float
    start: float
    counts: list[int]


class Bar(BaseModel):
    """One row's bar from its start place to its end place, its printed figure and share."""

    key: str
    label: str
    start: float
    end: float
    credit: bool
    printed: str
    share: str


class BarRow(NamedTuple):
    """One row a bar is drawn of, its value and what is printed of it."""

    key: str
    label: str
    value: float
    printed: str
    share: str


class BarPanel(BaseModel):
    """One value column's bars on its own scale, headed by the column's short label."""

    heading: str
    scale: Scale
    bars: list[Bar]
    separate: list[Bar] = Field(default_factory=list)


class RingSlice(BaseModel):
    """One counted stage's slice: its row's key and place in the chart, its turns from the top
    clockwise and whether it is one of the largest stages."""

    key: str
    number: int
    start: float
    end: float
    strong: bool


class Ring(BaseModel):
    """A contribution by stage as a ring: its slices from the largest score down, the share of
    the strong stages together, and the note naming the total."""

    slices: list[RingSlice]
    printed: str
    note: str


class BarsChart(BaseModel):
    """A table's bars, one panel per value column, its printed total, and a contribution by
    stage's ring where it draws one."""

    form: Literal["bars"] = "bars"
    panels: list[BarPanel]
    total: str
    ring: Ring | None = None


class IntervalRow(BaseModel):
    """One interval's low, median and high places, and its four printed figures."""

    key: str
    label: str
    low: float
    mid: float
    high: float
    printed: list[str]


class IntervalChart(BaseModel):
    """A study's intervals on one scale, their heads and the median's unit."""

    form: Literal["interval"] = "interval"
    scale: Scale
    rows: list[IntervalRow]
    heads: list[str]
    unit: str | None


class DistributionPanel(BaseModel):
    """One category's draws in bins on one scale, with its printed figures and note."""

    heading: str
    scale: Scale
    bins: list[tuple[float, float, float]]
    counts: list[Tick]
    median: Tick
    low: Tick
    high: Tick
    reported: Tick | None
    note: str


class DrawnFigures(NamedTuple):
    """The figures a distribution names: its central interval, its median, the reported value
    and the share of the draws under it, each `None` where nobody states it."""

    low: float
    median: float
    high: float
    reported: float | None
    below: float | None


class DistributionChart(BaseModel):
    """A Monte Carlo run's draws in bins of one round width, one panel per category."""

    form: Literal["distribution"] = "distribution"
    panels: list[DistributionPanel]


class Step(BaseModel):
    """One stage's step from the total before it to the total after it, with its printed change
    and running total."""

    key: str
    label: str
    start: float
    end: float
    rises: bool
    printed: str
    running: str


class WaterfallChart(BaseModel):
    """The changing stages between the base total and the other total, largest rise to largest
    fall, each step's printed figure and the lines each label wraps to."""

    form: Literal["waterfall"] = "waterfall"
    scale: Scale
    base: Tick
    other: Tick
    base_label: str
    other_label: str
    steps: list[Step]
    lines: dict[str, list[str]]


class StepsChart(BaseModel):
    """Every stage of a table in its order as a step between the base total and the other total."""

    form: Literal["steps"] = "steps"
    scale: Scale
    base: Tick
    other: Tick
    base_label: str
    other_label: str
    steps: list[Step]


class Point(BaseModel):
    """One source's place on a panel's scale, whether it is the base, its printed figure and its
    change against the base."""

    key: str
    label: str
    at: float | None
    base: bool
    printed: str
    change: str


class PointBand(BaseModel):
    """One part of a panel's points: its title, note, mark and points."""

    title: str
    note: str
    mark: BandMark
    points: list[Point]


class PointPanel(BaseModel):
    """One method's points on one scale, headed by its short label, its unit and the base's
    place."""

    heading: str
    unit: str
    scale: Scale
    base_at: float
    bands: list[PointBand]


class PointsChart(BaseModel):
    """A comparison's cases on one scale against its base, one panel per method."""

    form: Literal["points"] = "points"
    panels: list[PointPanel]


Chart = Annotated[
    BarsChart | IntervalChart | DistributionChart | WaterfallChart | StepsChart | PointsChart,
    Field(discriminator="form"),
]

BAND_MARKS: tuple[BandMark, ...] = get_args(BandMark)


def _step_bounds(low: float, high: float) -> tuple[int, int]:
    """The exponent and base of the smallest step of 1, 2 or 5 times a power of ten that gives at
    most six multiples inside the domain."""
    span = high - low
    if span <= 0:
        raise Invalid(f"the domain {low} to {high} holds no span")
    exponent = math.floor(math.log10(span)) - 1
    low_decimal = Decimal(str(low))
    high_decimal = Decimal(str(high))
    while True:
        for base in (1, 2, 5):
            step = Decimal(base).scaleb(exponent)
            with localcontext() as context:
                context.prec = 60
                first = (low_decimal / step).to_integral_value(rounding=ROUND_CEILING)
                last = (high_decimal / step).to_integral_value(rounding=ROUND_FLOOR)
            if int(last - first + 1) <= 6:
                return exponent, base
        exponent += 1


def _ticks(low: float, high: float, exponent: int, base: int, language: Language) -> list[Tick]:
    """Every whole multiple of the step inside the domain, its place and printed figure."""
    step_decimal = Decimal(base).scaleb(exponent)
    step = float(step_decimal)
    low_decimal = Decimal(str(low))
    high_decimal = Decimal(str(high))
    with localcontext() as context:
        context.prec = 60
        first = int((low_decimal / step_decimal).to_integral_value(rounding=ROUND_CEILING))
        last = int((high_decimal / step_decimal).to_integral_value(rounding=ROUND_FLOOR))
    ticks: list[Tick] = []
    values = [float(step_decimal * index) for index in range(first, last + 1)]
    largest = max(abs(value) for value in values)
    for value in values:
        ticks.append(
            Tick(
                at=(value - low) / (high - low),
                printed=printed_tick(value, step, largest, language),
            )
        )
    return ticks


def scale_of(values: Sequence[float], from_zero: bool, language: Language) -> Scale:
    """The domain and ticks of these values: holding zero where `from_zero`, and otherwise padded
    by five percent of its span; equal values make a domain about them."""
    if not values:
        raise Invalid("a scale holds no value")
    smallest = min(float(value) for value in values)
    largest = max(float(value) for value in values)
    if from_zero:
        low = min(0.0, smallest)
        high = max(0.0, largest)
        if low == high:
            high = 1.0
    elif constant(values):
        if smallest == 0:
            low, high = -1.0, 1.0
        else:
            pad = 0.05 * abs(smallest)
            low, high = smallest - pad, smallest + pad
    else:
        pad = 0.05 * (largest - smallest)
        low, high = smallest - pad, largest + pad
    exponent, base = _step_bounds(low, high)
    zero = (0.0 - low) / (high - low) if low <= 0 <= high else None
    return Scale(
        low=low,
        high=high,
        zero=zero,
        ticks=_ticks(low, high, exponent, base, language),
    )


def bins_of(samples: Sequence[float]) -> Bins:
    """Draws counted in bins of the smallest width of 1, 2 or 5 times a power of ten that needs
    at most thirty bins; equal draws make one bin whose width tells the value's third figure."""
    if not samples:
        raise Invalid("bins count draws; this run has none to count")
    draws = [Decimal(repr(sample)) for sample in samples]
    low = min(draws)
    high = max(draws)
    if constant(samples):
        width = Decimal(1) if low == 0 else Decimal(1).scaleb(low.adjusted() - 2)
        with localcontext() as context:
            context.prec = 60
            start = (low / width).to_integral_value(rounding=ROUND_FLOOR) * width
        return Bins(width=float(width), start=float(start), counts=[len(draws)])
    exponent = (high - low).adjusted() - 3
    while True:
        for base in (1, 2, 5):
            width = Decimal(base).scaleb(exponent)
            with localcontext() as context:
                context.prec = 60
                start = (low / width).to_integral_value(rounding=ROUND_FLOOR) * width
                total = ((high - start) / width).to_integral_value(rounding=ROUND_CEILING)
            count = int(total)
            if count > 30:
                continue
            counts = [0] * count
            with localcontext() as context:
                context.prec = 60
                for draw in draws:
                    index = int(((draw - start) / width).to_integral_value(rounding=ROUND_FLOOR))
                    counts[min(max(index, 0), count - 1)] += 1
            return Bins(width=float(width), start=float(start), counts=counts)
        exponent += 1


def _place(value: float, scale: Scale) -> float:
    """The place of a value as a fraction of the plot's width."""
    return (value - scale.low) / (scale.high - scale.low)


def _number(cell: float | str | None, table_id: str, key: str) -> float:
    """A cell as a number, refused where it holds none."""
    if cell is None or isinstance(cell, str):
        raise Invalid(f"table {table_id} holds no number in column {key}")
    return float(cell)


def _index_of(table: HydratedTable, key: str) -> int:
    """The index of the column with this key, refused where the table holds none."""
    for index, column in enumerate(table.columns):
        if column.key == key:
            return index
    raise Invalid(f"table {table.id} holds no {key} column")


def ring_of(table: HydratedTable, language: Language) -> Ring | None:
    """A table's ring, and none with no total, with its shares withheld or with fewer than two
    counted rows: slices from the largest score down with a zero row left out, the largest
    stages strong until they reach half the total and three at most. The strong stages' share
    prints through printed_share, two decimals of the total, while each bar of bars_chart
    carries the row's own share from printed_cell, at the table's digits."""
    if table.total is None or "share" in table.unprinted:
        return None
    counted = [
        (number, row)
        for number, row in enumerate((row for row in table.rows if not row.separate), start=1)
    ]
    if len(counted) < 2:
        return None
    score_index = _index_of(table, "score")
    total = table.total
    scored = [
        (number, row, value)
        for number, row in counted
        if (value := _number(row.cells[score_index], table.id, "score")) > 0
    ]
    scored.sort(key=lambda piece: piece[2], reverse=True)
    slices: list[RingSlice] = []
    start = 0.0
    strong_share = 0.0
    strong_count = 0
    for number, row, value in scored:
        share = value / total
        end = start + share
        strong = strong_count < 3 and strong_share < 0.5
        if strong:
            strong_count += 1
            strong_share += share
        slices.append(RingSlice(key=row.key, number=number, start=start, end=end, strong=strong))
        start = end
    return Ring(
        slices=slices,
        printed=printed_share(strong_share, language),
        note=said("ring_note", language),
    )


def bar_panel(
    heading: str,
    rows: Sequence[BarRow],
    separate: Sequence[BarRow],
    language: Language,
) -> BarPanel:
    """One value column's rows and separate rows as bars on one scale from zero."""
    if not rows and not separate:
        raise Invalid("a bar panel holds no row to draw a bar from")
    scale = scale_of(
        [*(row.value for row in rows), *(row.value for row in separate)],
        from_zero=True,
        language=language,
    )
    if scale.zero is None:
        raise Invalid("a bar panel sets no zero in its domain")
    zero = scale.zero
    bars = [
        Bar(
            key=row.key,
            label=row.label,
            start=zero,
            end=_place(row.value, scale),
            credit=row.value < 0,
            printed=row.printed,
            share=row.share,
        )
        for row in rows
    ]
    apart = [
        Bar(
            key=row.key,
            label=row.label,
            start=zero,
            end=_place(row.value, scale),
            credit=row.value < 0,
            printed=row.printed,
            share="",
        )
        for row in separate
    ]
    return BarPanel(heading=heading, scale=scale, bars=bars, separate=apart)


def bars_chart(
    table: HydratedTable, digits: int, language: Language, ring: Ring | None
) -> BarsChart:
    """A table's bars, one panel per printed value column, each scaled from zero, and its
    share where the table prints one."""
    indices = [
        index
        for index, column in enumerate(table.columns)
        if column.unit != "%" and column.key not in table.unprinted
    ]
    if not indices:
        raise Invalid(f"table {table.id} holds no value column to draw a bar from")
    share_index: int | None = None
    if "share" not in table.unprinted:
        for index, column in enumerate(table.columns):
            if column.key == "share":
                share_index = index
                break
    drawn = [row for row in table.rows if not row.separate]
    separate_rows = [row for row in table.rows if row.separate]
    if not drawn:
        raise Invalid(f"table {table.id} holds no counted row to draw a bar from")
    panels: list[BarPanel] = []
    for index in indices:
        column = table.columns[index]
        values = [_number(row.cells[index], table.id, column.key) for row in drawn]
        separate_values = [_number(row.cells[index], table.id, column.key) for row in separate_rows]
        rows = [
            BarRow(
                key=row.key,
                label=row.label,
                value=value,
                printed=row.printed[index],
                share="" if share_index is None else row.printed[share_index],
            )
            for row, value in zip(drawn, values, strict=True)
        ]
        apart = [
            BarRow(
                key=row.key,
                label=row.label,
                value=value,
                printed=row.printed[index],
                share="",
            )
            for row, value in zip(separate_rows, separate_values, strict=True)
        ]
        panels.append(
            bar_panel(
                heading="" if len(indices) == 1 else column.short_label,
                rows=rows,
                separate=apart,
                language=language,
            )
        )
    total = "" if table.total is None else printed_number(table.total, digits, language)
    return BarsChart(panels=panels, total=total, ring=ring)


def interval_chart(table: HydratedTable, language: Language) -> IntervalChart:
    """A study's intervals as low, median and high places on one scale, with their printed
    figures, heads and the median's unit."""
    median = _index_of(table, "median")
    low = _index_of(table, "p2_5")
    high = _index_of(table, "p97_5")
    draws = _index_of(table, "n")
    order = (median, low, high, draws)
    values: list[float] = []
    numbers: list[tuple[float, float, float]] = []
    for row in table.rows:
        median_value = _number(row.cells[median], table.id, "median")
        low_value = _number(row.cells[low], table.id, "p2_5")
        high_value = _number(row.cells[high], table.id, "p97_5")
        numbers.append((low_value, median_value, high_value))
        values.extend((low_value, median_value, high_value))
    scale = scale_of(values, False, language)
    rows = [
        IntervalRow(
            key=row.key,
            label=row.label,
            low=_place(low_value, scale),
            mid=_place(median_value, scale),
            high=_place(high_value, scale),
            printed=[row.printed[index] for index in order],
        )
        for row, (low_value, median_value, high_value) in zip(table.rows, numbers, strict=True)
    ]
    return IntervalChart(
        scale=scale,
        rows=rows,
        heads=[table.columns[index].short_label for index in order],
        unit=table.columns[median].unit,
    )


def _count_ticks(largest: int, language: Language) -> list[Tick]:
    """Vertical ticks at whole multiples of a step of one or more, at most six of them."""
    exponent = 0
    while True:
        for base in (1, 2, 5):
            step = int(Decimal(base).scaleb(exponent))
            values = list(range(0, largest + 1, step))
            if len(values) <= 6:
                last = values[-1]
                return [
                    Tick(
                        at=value / largest,
                        printed=printed_tick(float(value), float(step), float(last), language),
                    )
                    for value in values
                ]
        exponent += 1


def _distribution_note(width: str, unit: str, share: str | None, language: Language) -> str:
    """The note of one distribution panel, its share sentence left out where none is given."""
    key = "distribution_note" if share is not None else "distribution_frequency"
    if share is None:
        return said(key, language, width=width, unit=unit)
    return said(key, language, width=width, unit=unit, share=share)


def distribution_panel(
    heading: str,
    unit: str,
    bins: Bins,
    width: str,
    figures: DrawnFigures,
    digits: int,
    language: Language,
) -> DistributionPanel:
    """One category's draws in bins on one scale, with its printed figures and note."""
    start = Decimal(repr(bins.start))
    step = Decimal(repr(bins.width))
    end = start + step * len(bins.counts)
    values = [float(start), float(end), figures.low, figures.median, figures.high]
    if figures.reported is not None:
        values.append(figures.reported)
    scale = scale_of(values, from_zero=False, language=language)
    tallest = max(bins.counts)
    geometry = [
        (
            _place(float(start + step * index), scale),
            _place(float(start + step * (index + 1)), scale),
            count / tallest,
        )
        for index, count in enumerate(bins.counts)
    ]
    share = None if figures.below is None else printed_distribution_share(figures.below, language)
    note = _distribution_note(width=width, unit=unit, share=share, language=language)
    return DistributionPanel(
        heading=heading,
        scale=scale,
        bins=geometry,
        counts=_count_ticks(tallest, language),
        median=Tick(
            at=_place(figures.median, scale),
            printed=printed_number(figures.median, digits=digits, language=language),
        ),
        low=Tick(
            at=_place(figures.low, scale),
            printed=printed_number(figures.low, digits=digits, language=language),
        ),
        high=Tick(
            at=_place(figures.high, scale),
            printed=printed_number(figures.high, digits=digits, language=language),
        ),
        reported=None
        if figures.reported is None
        else Tick(
            at=_place(figures.reported, scale),
            printed=printed_number(figures.reported, digits=digits, language=language),
        ),
        note=note,
    )


def distribution_chart(
    block: SensitivityBlock,
    table: HydratedTable,
    draws: RunDraws,
    scale: float,
    language: Language,
) -> DistributionChart:
    """A run's draws times the scale, counted in bins of one round width, one panel per category,
    holding the percentiles, the median and the reported score."""
    labels = {row.key: row.label for row in table.rows}
    categories = list(draws.categories)
    panels: list[DistributionPanel] = []
    for category in categories:
        unit = draws.units[category.method_id]
        samples = [float(sample) * scale for sample in category.samples or []]
        bins = bins_of(samples)
        summary = category.summary
        median_value = summary.median * scale
        low_value = summary.percentiles[0] * scale
        high_value = summary.percentiles[1] * scale
        raw_reported = draws.reported.get(category.method_id)
        reported_value = None if raw_reported is None else raw_reported * scale
        below: float | None = None
        if reported_value is not None:
            under = sum(
                1
                for sample in samples
                if sample < reported_value and not constant((sample, reported_value))
            )
            below = under / len(samples)
        label = labels[row_key(category.method_id)]
        panels.append(
            distribution_panel(
                heading="" if len(categories) == 1 else label,
                unit=unit,
                bins=bins,
                width=printed_tick(bins.width, bins.width, bins.width, language),
                figures=DrawnFigures(
                    low=low_value,
                    median=median_value,
                    high=high_value,
                    reported=reported_value,
                    below=below,
                ),
                digits=block.digits,
                language=language,
            )
        )
    return DistributionChart(panels=panels)


WATERFALL_STAGES = 8


def _changing(table: HydratedTable) -> list[tuple[str, str, float]]:
    """Each changing stage's key, label and change in the table's order."""
    change_index = _index_of(table, "change")
    found: list[tuple[str, str, float]] = []
    for row in table.rows:
        if row.separate:
            continue
        change = _number(row.cells[change_index], table.id, "change")
        if change != 0:
            found.append((row.key, row.label, change))
    return found


def _waterfall_lines(
    labels: Sequence[str], width: float, size: float
) -> dict[str, list[str]] | None:
    """Each label's lines in a column of this width, and none where one does not fit."""
    wrapped: dict[str, list[str]] = {}
    for label in labels:
        lines = label_lines(label, width, size)
        if lines is None:
            return None
        wrapped[label] = lines
    return wrapped


def _figures_fit(printed: Sequence[str], column: float, size: float) -> bool:
    """Whether a waterfall's printed figures fit their columns: each end within its column and
    each pair of neighbours leaving each other room."""
    widths = [1.1 * text_width(figure, size) for figure in printed]
    if widths[0] > column or widths[-1] > column:
        return False
    return all(
        (first + second) / 2 + 4 <= column
        for first, second in zip(widths, widths[1:], strict=False)
    )


def _chart_totals(table: HydratedTable) -> tuple[float, float]:
    """The base total and the other total a waterfall or steps table starts and ends at."""
    change_index = _index_of(table, "change")
    running_index = _index_of(table, "running")
    rows = [row for row in table.rows if not row.separate]
    if not rows:
        raise Invalid(f"table {table.id} holds no step")
    first = rows[0]
    base = _number(first.cells[running_index], table.id, "running") - _number(
        first.cells[change_index], table.id, "change"
    )
    other = _number(rows[-1].cells[running_index], table.id, "running")
    return base, other


def _stepped(
    table: HydratedTable,
    entries: Sequence[tuple[str, str, float]],
    base_total: float,
    other_total: float,
    digits: int,
    language: Language,
) -> tuple[Scale, Tick, Tick, list[Step]]:
    """The scale, the two ends and the placed steps for these entries in their order."""
    raw: list[float] = []
    running = base_total
    for index, (_key, _label, change) in enumerate(entries):
        running += change
        if index == len(entries) - 1:
            running = other_total
        raw.append(running)
    margin = UNCHANGED * max(abs(base_total), abs(other_total), *(abs(total) for total in raw))

    def snapped(value: float) -> float:
        return 0.0 if abs(value) <= margin else value

    base_value = snapped(base_total)
    other_value = snapped(other_total)
    totals = [snapped(total) for total in raw]
    values = [base_value, other_value, *totals]
    scale = scale_of(values, False, language)
    base = Tick(at=_place(base_value, scale), printed=printed_number(base_value, digits, language))
    other = Tick(
        at=_place(other_value, scale), printed=printed_number(other_value, digits, language)
    )
    positions: list[tuple[str, str, float, float, float]] = []
    running = base_value
    for (key, label, change), after in zip(entries, totals, strict=True):
        before = running
        running = after
        positions.append((key, label, before, after, change))
    steps = [
        Step(
            key=key,
            label=label,
            start=_place(before, scale),
            end=_place(after, scale),
            rises=change > 0,
            printed=printed_signed(change, digits, language),
            running=printed_number(after, digits, language),
        )
        for key, label, before, after, change in positions
    ]
    return scale, base, other, steps


def steps_chart(
    table: HydratedTable,
    base_label: str,
    other_label: str,
    digits: int,
    language: Language,
) -> StepsChart:
    """Every stage of a table in its order as a step, on one scale fitted to the running totals
    and both ends."""
    change_index = _index_of(table, "change")
    entries = [
        (
            row.key,
            row.label,
            _number(row.cells[change_index], table.id, "change"),
        )
        for row in table.rows
        if not row.separate
    ]
    base_total, other_total = _chart_totals(table)
    scale, base, other, steps = _stepped(table, entries, base_total, other_total, digits, language)
    return StepsChart(
        scale=scale,
        base=base,
        other=other,
        base_label=base_label,
        other_label=other_label,
        steps=steps,
    )


def waterfall_chart(
    table: HydratedTable,
    base_label: str,
    other_label: str,
    width: float,
    size: float,
    digits: int,
    language: Language,
) -> WaterfallChart | StepsChart:
    """A table as a waterfall of its changing stages, largest rise to largest fall, or as its
    steps form past eight changing stages or where a label does not fit its column or the
    figures do not fit theirs and leave each other room."""
    changing = _changing(table)
    entries = sorted(changing, key=lambda entry: entry[2], reverse=True)
    lines: dict[str, list[str]] | None = None
    if len(changing) <= WATERFALL_STAGES:
        column = width / (len(changing) + 2)
        labels = [base_label, other_label, *(label for _key, label, _change in changing)]
        lines = _waterfall_lines(labels, column, size)
        if lines is not None:
            base_total, other_total = _chart_totals(table)
            printed = [
                printed_number(base_total, digits, language),
                *(printed_signed(change, digits, language) for _key, _label, change in entries),
                printed_number(other_total, digits, language),
            ]
            if not _figures_fit(printed, column, size):
                lines = None
    if lines is None:
        return steps_chart(table, base_label, other_label, digits, language)
    base_total, other_total = _chart_totals(table)
    scale, base, other, steps = _stepped(table, entries, base_total, other_total, digits, language)
    return WaterfallChart(
        scale=scale,
        base=base,
        other=other,
        base_label=base_label,
        other_label=other_label,
        steps=steps,
        lines=lines,
    )


def _point_value(source: HydratedSource, cell: float | str | None) -> float | None:
    """The value a source shows under a method, and none where it was not read or holds no
    score."""
    if source.state != "ok" or cell is None or isinstance(cell, str):
        return None
    return float(cell)


def points_chart(
    block: ComparisonBlock,
    table: HydratedTable,
    sources: Mapping[str, HydratedSource],
    language: Language,
) -> PointsChart:
    """The cases of a comparison on one scale against its base, one panel per method, the sources
    no band holds first and untitled, ranked largest first where the block asks."""
    base_alias = block.base
    if base_alias is None:
        raise Invalid(f"comparison {block.id} names no base to draw points against")
    rows = {row.key: row for row in table.rows}
    columns = list(table.columns)
    parts = block.parts()
    base_row = rows[base_alias]
    base_source = sources[base_alias]
    digits = block.digits
    panels: list[PointPanel] = []
    for index, column in enumerate(columns):
        unit = column.unit
        if unit is None:
            raise Invalid(f"comparison {block.id} states no unit for method {column.key}")
        base_value = _point_value(sources[base_alias], base_row.cells[index])
        if base_value is None:
            raise Invalid(
                f"comparison {block.id} holds no value for its base {base_alias} under {column.key}"
            )
        entries: list[list[tuple[str, float | None]]] = []
        values: list[float] = []
        for _title, _note, aliases in parts:
            part_entries: list[tuple[str, float | None]] = []
            for alias in aliases:
                row = rows[alias]
                value = _point_value(sources[alias], row.cells[index])
                if value is not None:
                    values.append(value)
                part_entries.append((alias, value))
            if block.order == "ranked":
                part_entries.sort(
                    key=lambda entry: (
                        entry[1] is None,
                        -(entry[1] if entry[1] is not None else 0.0),
                    )
                )
            entries.append(part_entries)
        scale = scale_of(values, False, language)
        bands: list[PointBand] = []
        for place, ((title, note, _aliases), part_entries) in enumerate(
            zip(parts, entries, strict=True)
        ):
            points: list[Point] = []
            for alias, value in part_entries:
                source = sources[alias]
                is_base = alias == base_alias
                if value is None:
                    points.append(
                        Point(
                            key=alias,
                            label=source.label,
                            at=None,
                            base=is_base,
                            printed=said("case_unread", language),
                            change="",
                        )
                    )
                else:
                    points.append(
                        Point(
                            key=alias,
                            label=source.label,
                            at=_place(value, scale),
                            base=is_base,
                            printed=printed_number(value, digits, language),
                            change=(
                                ""
                                if is_base or not comparable(source, base_source)
                                else printed_change(value, base_value, unit, digits, language)
                            ),
                        )
                    )
            bands.append(
                PointBand(
                    title=title,
                    note=note,
                    mark=BAND_MARKS[place % len(BAND_MARKS)],
                    points=points,
                )
            )
        panels.append(
            PointPanel(
                heading="" if len(columns) == 1 else column.short_label,
                unit=unit,
                scale=scale,
                base_at=_place(base_value, scale),
                bands=bands,
            )
        )
    return PointsChart(panels=panels)
