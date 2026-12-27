"""Where a graph's stages stand: one grid, drawn roomy and closed up.

The drawing is a grid of equal columns across the width and a row of stages for each link of a
chain, counted up from the bottom. A shared input stands as a band across the top; the main chain
stands on the bottom row with the product at its right; each chain left stands in the row above,
ending in the column before the stage it feeds. An arrow runs straight across between two stages
of one row, straight down, up, or with two right-angle bends, its horizontal run at the provider's
own height or in a track of its own inside the gap beside the row it leaves, so no two arrows share
a segment and none meets a box other than the two it joins. A graph the grid cannot hold answers
the list and the reason.

The columns share the drawing's width, so a box's width follows from their count. x and width are
fractions of the drawing's width; y and height are points, measured at a drawing 511 points wide
with labels at 8.5 points bold. The two drawings hold the same places, the rows apart in roomy and
closed up in close.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal, NamedTuple

from pydantic import BaseModel

from ecosemantic.compute.label_widths import advance
from ecosemantic.compute.stage_graph import StageGraph

ListedWhy = Literal[
    "loop",
    "stages",
    "arrows",
    "rows",
    "columns",
    "shared_inputs",
    "label",
    "no_way",
    "loose_stage",
]

DRAWING_WIDTH = 511.0
COLUMN_GAP = 14.0
LABEL_SIZE = 8.5
FIGURE_SIZE = 10.5
MAX_LINES = 3
BOX_PADDING = 8.0
TRACK_PITCH = 8.0
MAX_STAGES = 20
MAX_ARROWS = 32
MAX_COLUMNS = 6
MAX_ROWS = 6
MAX_POINTS = 6
POINT_GAP = 8.0
EPSILON = 1e-9
BAND_HEIGHT = {"roomy": 41.0, "close": 34.0}
BOX_HEIGHT = {"roomy": 54.0, "close": 48.0}
ROW_GAP = {"roomy": 26.0, "close": 16.0}


class PlacedStage(BaseModel):
    """One stage's box: the key its arrows join it by, its left edge and width as fractions of the
    drawing's width, its top edge and height in points, whether it is the band, and the label's
    lines."""

    key: str
    x: float
    y: float
    width: float
    height: float
    band: bool
    lines: list[str]


class PlacedArrow(BaseModel):
    """One arrow: the stages it joins, and the points it runs through, each of the x a fraction of
    the drawing's width and the y in points, the last point its head."""

    provider: str
    consumer: str
    points: list[tuple[float, float]]


class StageDrawing(BaseModel):
    """A drawing of a graph: its height in points, its boxes and its arrows."""

    height: float
    stages: list[PlacedStage]
    arrows: list[PlacedArrow]


class StageLayout(BaseModel):
    """How a graph is answered: drawn, with the same places roomy and closed up, or listed for the
    reason it gives."""

    form: Literal["drawn", "listed"]
    why: ListedWhy | None
    roomy: StageDrawing | None
    close: StageDrawing | None


class _Placement(NamedTuple):
    """Where the grid puts the stages: the rows of keys from the bottom up, each stage's column, the
    shared input's key or none, and each stage's left edge and the box width, in fractions of the
    drawing's width."""

    rows: list[list[str]]
    columns: dict[str, int]
    band: str | None
    x: dict[str, float]
    width: float


def text_width(text: str, size: float) -> float:
    """How wide a text is in points at this size, by the character table."""
    return sum(advance(character) for character in text) * size


def label_lines(text: str, width: float, size: float) -> list[str] | None:
    """The words of a label in the lines they wrap to inside a box this wide, and none past three
    lines or where one word is wider than the box."""
    words = text.split()
    if not words:
        return []
    if any(text_width(word, size) > width for word in words):
        return None
    lines = [words[0]]
    for word in words[1:]:
        joined = f"{lines[-1]} {word}"
        if text_width(joined, size) <= width:
            lines[-1] = joined
        else:
            lines.append(word)
    return lines if len(lines) <= MAX_LINES else None


def _looped(keys: Sequence[str], consumers: Mapping[str, Sequence[str]]) -> bool:
    """Whether the arrows close a loop over these stages."""
    left = set(keys)
    while left:
        ends = {key for key in left if all(one not in left for one in consumers[key])}
        if not ends:
            return True
        left -= ends
    return False


def _rank(
    chain: Sequence[str],
    providers: Mapping[str, Sequence[str]],
    order: Mapping[str, int],
) -> tuple[int, int]:
    """How one chain rates against another of the stages still to place: the longer first, and of
    one length the chain whose first stage comes later in the graph's node order."""
    return (len(chain), order[chain[0]])


def _chains(
    order: Mapping[str, int],
    providers: Mapping[str, Sequence[str]],
    remaining: Sequence[str],
) -> dict[str, list[str]]:
    """Each stage's longest chain of the stages still to place, ending at it, the chains of one
    length ranked by _rank, for a set of stages the caller has found no loop in."""
    held = set(remaining)
    chains: dict[str, list[str]] = {}
    left = set(remaining)
    while left:
        grown = False
        for key in remaining:
            if key not in left:
                continue
            parents = sorted((one for one in providers[key] if one in held), key=order.__getitem__)
            if any(one not in chains for one in parents):
                continue
            best = max(
                (chains[one] for one in parents),
                key=lambda one: _rank(one, providers, order),
                default=[],
            )
            chains[key] = [*best, key]
            left.discard(key)
            grown = True
        if not grown:
            return chains
    return chains


def _placed(
    graph: StageGraph,
    order: Mapping[str, int],
    providers: Mapping[str, Sequence[str]],
    consumers: Mapping[str, Sequence[str]],
    band: str | None,
    terminal: str | None,
) -> _Placement | None:
    """The grid of a graph: the main chain on the bottom row ending at the product, each chain left
    in the row above ending in the column before the stage it feeds, and the columns all of them
    take."""
    rest = [key for key in order if key != band and key != terminal]
    chains = _chains(order, providers, rest)
    main = list(chains[graph.product])
    columns = {key: column for column, key in enumerate(main)}
    if terminal is not None:
        columns[terminal] = len(main)
        main.append(terminal)
    rows = [main]
    left = [key for key in rest if key not in columns]
    while left:
        chains = _chains(order, providers, left)
        run = max((chains[key] for key in left), key=lambda one: _rank(one, providers, order))
        sinks = sorted((one for one in consumers[run[-1]] if one in columns), key=order.__getitem__)
        dest = columns[sinks[0]]
        shift = max(0, len(run) - dest)
        columns = {key: column + shift for key, column in columns.items()}
        for position, key in enumerate(run):
            columns[key] = dest + shift - len(run) + position
        rows.append(list(run))
        left = [key for key in left if key not in columns]
    above = _stacked(rows[0], rows[1:], columns, providers, consumers, order, band)
    if above is None:
        return None
    rows = [rows[0], *above]
    count = max(columns.values()) + 1
    width = (DRAWING_WIDTH - (count - 1) * COLUMN_GAP) / count / DRAWING_WIDTH
    pitch = width + COLUMN_GAP / DRAWING_WIDTH
    x: dict[str, float] = {}
    for index, row in enumerate(rows):
        for key in row:
            aside = (
                pitch / 2
                if len(row) == 1 and index > 0 and columns[key] + 1 < count
                else -pitch / 2
                if len(row) == 1 and index > 0
                else 0.0
            )
            x[key] = columns[key] * pitch + aside
    return _Placement(rows=rows, columns=columns, band=band, x=x, width=width)


class _Run(NamedTuple):
    """One horizontal stretch of an arrow: a track of a gap, or one height across a row."""

    kind: Literal["track", "row"]
    index: int
    track: int
    fraction: float
    x_from: float
    x_to: float


class _Route(NamedTuple):
    """An arrow as placed, before its points are read: the stages it joins, the point of the edge it
    leaves its provider by, the point of the edge it enters its consumer by, and the stretches it
    runs along between them."""

    provider: str
    consumer: str
    leave: tuple[str, float]
    enter: tuple[str, float]
    runs: tuple[_Run, ...]


def _run_level(run: _Run) -> float:
    """The height a stretch stands at, in levels: a row spans 2r to 2r+1 and the gap between two
    rows spans 2g+1 to 2g+2."""
    if run.kind == "track":
        return 2 * run.index + 1.5
    return 2 * run.index + run.fraction


def _broad(level: float) -> tuple[float, float]:
    """A level as the stretch of the drawing it may stand anywhere in: a track anywhere across its
    gap's height, anything else where it is."""
    index = int(level // 2)
    if level - 2 * index > 1:
        return (2 * index + 1, 2 * index + 2)
    return (level, level)


def _span(la: float, lb: float) -> tuple[float, float]:
    """The stretch two levels are spanned between, each taken where it may stand anywhere in."""
    first, second = _broad(la), _broad(lb)
    return (min(first[0], second[0]), max(first[1], second[1]))


def _run_key(run: _Run) -> tuple[str, int, int]:
    """What a stretch is told apart by: the track it holds, or the thousandth of a box height it
    runs at."""
    held = run.track if run.kind == "track" else round(run.fraction * 1000)
    return (run.kind, run.index, held)


def _routes(
    graph: StageGraph,
    order: Mapping[str, int],
    consumers: Mapping[str, Sequence[str]],
    placement: _Placement,
) -> tuple[list[_Route], dict[int, int]] | None:
    """Each arrow's way across the drawing: straight across, then straight down, then across its
    provider's own height or a track of a gap, then over or under a row between two stages of one
    row, the first way free of every box but its own two and of every run another arrow has taken;
    none when no way is free."""
    rows = placement.rows
    row_of = {key: index for index, row in enumerate(rows) for key in row}
    band = placement.band
    band_row = len(rows)
    width = placement.width
    x_of = placement.x
    taken: list[tuple[float, float, float]] = []
    runs: dict[tuple[str, int, int], list[tuple[float, float]]] = {}
    tracks: dict[int, int] = {}
    used: dict[tuple[str, str], list[float]] = {}
    routes: list[_Route] = []

    def row(key: str) -> int:
        return band_row if key == band else row_of[key]

    def left_of(key: str) -> float:
        return 0.0 if key == band else x_of[key]

    def span_of(key: str) -> float:
        return 1.0 if key == band else width

    def centre_of(key: str) -> float:
        return left_of(key) + span_of(key) / 2

    def point(key: str, edge: tuple[str, float]) -> tuple[float, float]:
        """The x and level of a point on one of a box's edges."""
        side, at = edge
        held = row(key)
        left, span = left_of(key), span_of(key)
        if side == "top":
            return left + span * at, 2 * held + 1
        if side == "bottom":
            return left + span * at, 2 * held
        if side == "left":
            return left, 2 * held + at
        return left + span, 2 * held + at

    def beside(provider: str, consumer: str) -> str:
        """Which side of its provider an arrow runs out of: the right unless the consumer stands to
        the left of the provider."""
        return "right" if centre_of(consumer) > centre_of(provider) else "left"

    def offered(key: str) -> int:
        """How many points one edge of a box offers, each at least the head's run apart."""
        return min(MAX_POINTS, max(1, int(span_of(key) * DRAWING_WIDTH // POINT_GAP)))

    def points_of(key: str) -> list[float]:
        """The points one edge of a box offers."""
        return [(index + 1) / (offered(key) + 1) for index in range(offered(key))]

    def free_points(key: str, side: str) -> list[float]:
        """The points one edge offers that no other arrow has entered or left by."""
        held = used.setdefault((key, side), [])
        return [at for at in points_of(key) if all(abs(at - one) > 1e-6 for one in held)]

    def entries(key: str, side: str, provider: str) -> list[float]:
        """The points of a consumer's edge an arrow may enter by: the one it shares with the arrows
        arriving at that edge, then the others no arrow has taken."""
        free = free_points(key, side)
        first = enter_share.get((provider, key, side))
        if first is None:
            return free
        return [first, *(at for at in free if abs(at - first) > 1e-6)]

    incoming: dict[str, list[str]] = {key: [] for key in row_of}
    for arrow in graph.arrows:
        incoming[arrow.consumer].append(arrow.provider)
    leave_share: dict[tuple[str, str, str], float] = {}
    enter_share: dict[tuple[str, str, str], float] = {}
    for key, held in consumers.items():
        for side in ("top", "bottom"):
            group = sorted(
                (one for one in held if (row(one) > row(key)) == (side == "top")),
                key=order.__getitem__,
            )
            for index, one in enumerate(group):
                leave_share[key, one, side] = (index + 1) / (len(group) + 1)
        for side in ("right", "left"):
            group = [one for one in sorted(held, key=order.__getitem__) if beside(key, one) == side]
            for index, one in enumerate(group):
                leave_share[key, one, side] = (index + 1) / (len(group) + 1)
    for key, held in incoming.items():
        for side in ("top", "bottom"):
            group = sorted(
                (one for one in held if (row(one) > row_of[key]) == (side == "top")),
                key=lambda one: (row(one), order[one]),
            )
            for index, one in enumerate(group):
                enter_share[one, key, side] = (index + 1) / (len(group) + 1)
        for side in ("right", "left"):
            group = [one for one in sorted(held, key=order.__getitem__) if beside(one, key) == side]
            for index, one in enumerate(group):
                enter_share[one, key, side] = (index + 1) / (len(group) + 1)

    def exits(provider: str, consumer: str, side: str) -> list[float]:
        """The points of one edge an arrow may leave by, the one it shares first."""
        first = leave_share[provider, consumer, side]
        return [first, *(at for at in points_of(provider) if abs(at - first) > 1e-6)]

    def crossed(x: float, low: float, high: float, skip: Sequence[str]) -> bool:
        """Whether a vertical run at this x meets a box of a row its span reaches into."""
        for index, held in enumerate(rows):
            if min(high, 2 * index + 1) - max(low, 2 * index) <= EPSILON:
                continue
            for key in held:
                if key in skip:
                    continue
                if x_of[key] - EPSILON <= x <= x_of[key] + width + EPSILON:
                    return True
        return False

    def shared(x: float, low: float, high: float) -> bool:
        """Whether another arrow already holds part of this vertical run."""
        return any(
            abs(x - other) < EPSILON and low < other_high - EPSILON and other_low < high - EPSILON
            for other, other_low, other_high in taken
        )

    def run_taken(run: _Run) -> bool:
        """Whether another arrow already runs along this stretch, whose ends may stand in either
        order."""
        low, high = sorted((run.x_from, run.x_to))
        return any(
            low < other_high - EPSILON and other_low < high - EPSILON
            for other_low, other_high in runs.get(_run_key(run), ())
        )

    def meets_boxes(level: float, x_from: float, x_to: float) -> bool:
        """Whether a horizontal run at this level passes through a box of the row it lies in, the
        ends taken in either order."""
        index = int(level // 2)
        if level - 2 * index >= 1:
            return False
        if index >= len(rows):
            return True
        low, high = sorted((x_from, x_to))
        return any(
            x_of[key] < high - EPSILON and low < x_of[key] + width - EPSILON for key in rows[index]
        )

    def stops_of(
        provider: str,
        consumer: str,
        leave: tuple[str, float],
        enter: tuple[str, float],
        proposed: Sequence[_Run],
    ) -> list[tuple[float, float]]:
        """The corners this route turns at, from the edge it leaves by to the edge it enters by."""
        stops = [point(provider, leave)]
        for run in proposed:
            level = _run_level(run)
            stops.append((run.x_from, level))
            stops.append((run.x_to, level))
        stops.append(point(consumer, enter))
        return stops

    def attempt(
        provider: str,
        consumer: str,
        leave: tuple[str, float],
        enter: tuple[str, float],
        proposed: Sequence[_Run],
    ) -> _Route | None:
        """This route where it meets no box but its own two and no run another arrow holds."""
        stops = stops_of(provider, consumer, leave, enter, proposed)
        for (xa, la), (xb, lb) in zip(stops, stops[1:], strict=False):
            if abs(xa - xb) < EPSILON:
                if la == lb:
                    continue
                low, high = _span(la, lb)
                if crossed(xa, low, high, (provider, consumer)):
                    return None
                if shared(xa, low, high):
                    return None
                continue
            if abs(la - lb) > EPSILON:
                return None
            if meets_boxes(la, xa, xb):
                return None
        if any(run_taken(run) for run in proposed):
            return None
        return _Route(provider, consumer, leave, enter, tuple(proposed))

    def commit(route: _Route) -> None:
        """Keep this arrow's runs, so the next one meets neither."""
        stops = stops_of(route.provider, route.consumer, route.leave, route.enter, route.runs)
        for (xa, la), (xb, lb) in zip(stops, stops[1:], strict=False):
            if abs(xa - xb) < EPSILON and la != lb:
                low, high = _span(la, lb)
                taken.append((xa, low, high))
        for run in route.runs:
            runs.setdefault(_run_key(run), []).append(
                (min(run.x_from, run.x_to), max(run.x_from, run.x_to))
            )
            if run.kind == "track":
                tracks[run.index] = max(tracks.get(run.index, 0), run.track + 1)
        used.setdefault((route.consumer, route.enter[0]), []).append(route.enter[1])
        routes.append(route)

    def track_run(gap: int, x_from: float, x_to: float) -> _Run:
        return _Run("track", gap, tracks.get(gap, 0), 0.0, x_from, x_to)

    def row_run(index: int, fraction: float, x_from: float, x_to: float) -> _Run:
        return _Run("row", index, 0, fraction, x_from, x_to)

    def to_entry(
        provider: str, consumer: str, side_in: str, at_in: float
    ) -> list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]]:
        """Every way this arrow may reach one point of its consumer's edge, the first the one to try
        first."""
        held, target = row(provider), row_of[consumer]
        left, span = left_of(provider), span_of(provider)
        side_out = "bottom" if target < held else "top"
        out_side = beside(provider, consumer)
        enter = (side_in, at_in)
        to_x = point(consumer, enter)[0]
        found: list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]] = []
        if left + EPSILON <= to_x <= left + span - EPSILON:
            found.append(((side_out, (to_x - left) / span), enter, ()))
        if provider != band:
            for share in exits(provider, consumer, out_side):
                found.append(
                    (
                        (out_side, share),
                        enter,
                        (row_run(held, share, point(provider, (out_side, share))[0], to_x),),
                    )
                )
        gaps = range(held - 1, target - 1, -1) if target < held else range(held, target)
        for gap in gaps:
            for share in exits(provider, consumer, side_out):
                from_x = left + span * share
                if abs(from_x - to_x) < EPSILON:
                    continue
                found.append(((side_out, share), enter, (track_run(gap, from_x, to_x),)))
        return found

    def under_row(
        provider: str, consumer: str, edge: str, at_in: float
    ) -> list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]]:
        """Every way this arrow may leave one row, run in the gap beside it, and come back into the
        same row: the gap above the row where it leaves by the top, the gap below it where it
        leaves by the bottom."""
        held = row(provider)
        left, span = left_of(provider), span_of(provider)
        gap = held if edge == "top" else held - 1
        enter = (edge, at_in)
        to_x = point(consumer, enter)[0]
        found: list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]] = []
        for share in points_of(provider):
            from_x = left + span * share
            if abs(from_x - to_x) < EPSILON:
                continue
            found.append(((edge, share), enter, (track_run(gap, from_x, to_x),)))
        return found

    def lanes(consumer: str) -> list[float]:
        """The x of each free lane between two columns of the drawing, the lane nearest the
        consumer's column first."""
        count = max(placement.columns.values()) + 1
        pitch = width + COLUMN_GAP / DRAWING_WIDTH
        found = [boundary * pitch - COLUMN_GAP / DRAWING_WIDTH / 2 for boundary in range(1, count)]
        return sorted(found, key=lambda one: abs(one - centre_of(consumer)))

    def along_side(
        provider: str, consumer: str, side_in: str, at_in: float
    ) -> list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]]:
        """Every way this arrow may leave the provider's edge at its own height, run down a lane
        between two columns, and come into the consumer's side."""
        held, target = row(provider), row_of[consumer]
        out_side = beside(provider, consumer)
        enter = (side_in, at_in)
        edge_x = point(consumer, enter)[0]
        found: list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]] = []
        for share in exits(provider, consumer, out_side):
            from_x = point(provider, (out_side, share))[0]
            for lane in lanes(consumer):
                if (side_in == "left") != (lane < edge_x):
                    continue
                found.append(
                    (
                        (out_side, share),
                        enter,
                        (row_run(held, share, from_x, lane), row_run(target, at_in, lane, edge_x)),
                    )
                )
        return found

    def ways(
        provider: str, consumer: str
    ) -> list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]]:
        """Every way this arrow may take, the first the one to try first."""
        held, target = row(provider), row_of[consumer]
        found: list[tuple[tuple[str, float], tuple[str, float], tuple[_Run, ...]]] = []
        if held == target:
            share = leave_share[provider, consumer, beside(provider, consumer)]
            across = "left" if beside(provider, consumer) == "right" else "right"
            found.append(
                (
                    (beside(provider, consumer), share),
                    (across, share),
                    (
                        row_run(
                            held,
                            share,
                            point(provider, (beside(provider, consumer), share))[0],
                            point(consumer, (across, share))[0],
                        ),
                    ),
                )
            )
            for edge in ("top", "bottom"):
                for at in entries(consumer, edge, provider):
                    found.extend(under_row(provider, consumer, edge, at))
            return found
        side_in = "top" if target < held else "bottom"
        for at in entries(consumer, side_in, provider):
            found.extend(to_entry(provider, consumer, side_in, at))
        for side in ("left", "right"):
            for at in entries(consumer, side, provider):
                found.extend(along_side(provider, consumer, side, at))
        return found

    for arrow in sorted(
        graph.arrows,
        key=lambda one: (one.provider == band, order[one.provider], order[one.consumer]),
    ):
        way = None
        for leave, enter, proposed in ways(arrow.provider, arrow.consumer):
            way = attempt(arrow.provider, arrow.consumer, leave, enter, proposed)
            if way is not None:
                break
        if way is None:
            return None
        commit(way)
    return routes, tracks


def _joined(points: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """The polyline of an arrow, a point falling on the one before it left out."""
    merged: list[tuple[float, float]] = []
    for x, y in points:
        if merged and abs(merged[-1][0] - x) < EPSILON and abs(merged[-1][1] - y) < EPSILON:
            continue
        merged.append((x, y))
    return merged


def _drawing(
    graph: StageGraph,
    placement: _Placement,
    routes: Sequence[_Route],
    tracks: Mapping[int, int],
    labels: Mapping[str, list[str]],
    room: str,
) -> StageDrawing:
    """One drawing of the graph at these sizes: each stage's box, the band across the top, and the
    points each arrow runs through, the last its head."""
    box = BOX_HEIGHT[room]
    band = BAND_HEIGHT[room]
    base = ROW_GAP[room]
    rows = placement.rows
    band_row = len(rows)
    row_of = {key: index for index, row in enumerate(rows) for key in row}

    def gap_height(gap: int) -> float:
        """The space a gap takes: the one between two rows whatever runs there, and the one below
        the bottom row or above the top row only where an arrow runs there."""
        held = tracks.get(gap, 0)
        held_by_rows = 0 <= gap < band_row - 1 or (
            gap == band_row - 1 and placement.band is not None
        )
        if held_by_rows or held:
            return base + TRACK_PITCH * held
        return 0.0

    tops: dict[int, float] = {}
    top = band_row - 1
    tops[top] = gap_height(band_row - 1) + (band if placement.band is not None else 0.0)
    for index in range(top, 0, -1):
        tops[index - 1] = tops[index] + box + gap_height(index - 1)

    def gap_top(gap: int) -> float:
        """The height the top edge of a gap stands at."""
        if gap == -1:
            return tops[0] + box
        if gap == band_row - 1:
            return band if placement.band is not None else 0.0
        return tops[gap + 1] + box

    def run_y(run: _Run) -> float:
        """The height a stretch is drawn at."""
        if run.kind == "track":
            return gap_top(run.index) + TRACK_PITCH * (run.track + 1)
        return tops[run.index] + box * run.fraction

    def edge_point(key: str, edge: tuple[str, float]) -> tuple[float, float]:
        """Where a point of one of a box's edges is drawn."""
        side, at = edge
        if key == placement.band:
            return at, 0.0 if side == "top" else band
        index = row_of[key]
        left = placement.x[key]
        right = left + placement.width
        if side == "top":
            return left + placement.width * at, tops[index]
        if side == "bottom":
            return left + placement.width * at, tops[index] + box
        if side == "left":
            return left, tops[index] + box * at
        return right, tops[index] + box * at

    stages = {
        key: PlacedStage(
            key=key,
            x=placement.x[key],
            y=tops[index],
            width=placement.width,
            height=box,
            band=False,
            lines=labels[key],
        )
        for index, row in enumerate(rows)
        for key in row
    }
    if placement.band is not None:
        stages[placement.band] = PlacedStage(
            key=placement.band,
            x=0.0,
            y=0.0,
            width=1.0,
            height=band,
            band=True,
            lines=labels[placement.band],
        )
    by_pair = {(route.provider, route.consumer): route for route in routes}
    arrows = []
    for joined in graph.arrows:
        route = by_pair[joined.provider, joined.consumer]
        points = [edge_point(route.provider, route.leave)]
        for run in route.runs:
            level = run_y(run)
            points.append((run.x_from, level))
            points.append((run.x_to, level))
        points.append(edge_point(route.consumer, route.enter))
        arrows.append(
            PlacedArrow(
                provider=route.provider,
                consumer=route.consumer,
                points=_joined(points),
            )
        )
    return StageDrawing(
        height=tops[0] + box + gap_height(-1),
        stages=[stages[node.key] for node in graph.nodes],
        arrows=arrows,
    )


def _listed(why: ListedWhy) -> StageLayout:
    """The list, answered for the reason the graph gives way to it."""
    return StageLayout(form="listed", why=why, roomy=None, close=None)


def _overlaid(drawing: StageDrawing) -> bool:
    """Whether two arrows of a finished drawing lie on one stretch, read from its points, where
    tracks and rows already stand at their heights."""
    held: dict[tuple[str, float], list[tuple[float, float]]] = {}
    for arrow in drawing.arrows:
        for (x_from, y_from), (x_to, y_to) in zip(arrow.points, arrow.points[1:], strict=False):
            if abs(x_from - x_to) < EPSILON:
                line, low, high = ("x", round(x_from, 6)), min(y_from, y_to), max(y_from, y_to)
            else:
                line, low, high = ("y", round(y_from, 6)), min(x_from, x_to), max(x_from, x_to)
            taken = held.setdefault(line, [])
            if any(low < end - EPSILON and start < high - EPSILON for start, end in taken):
                return True
            taken.append((low, high))
    return False


def stage_layout(graph: StageGraph) -> StageLayout:
    """Where this graph's stages stand, drawn in the two heights or listed with the reason that
    gives way to the list."""
    keys = [node.key for node in graph.nodes]
    order = {key: index for index, key in enumerate(keys)}
    consumers: dict[str, list[str]] = {key: [] for key in keys}
    providers: dict[str, list[str]] = {key: [] for key in keys}
    for arrow in graph.arrows:
        consumers[arrow.provider].append(arrow.consumer)
        providers[arrow.consumer].append(arrow.provider)
    if _looped(keys, consumers):
        return _listed("loop")
    if len(keys) > MAX_STAGES:
        return _listed("stages")
    if len(graph.arrows) > MAX_ARROWS:
        return _listed("arrows")
    shared = [key for key in keys if not providers[key] and len(consumers[key]) >= 3]
    if len(shared) > 1:
        return _listed("shared_inputs")
    terminal = graph.avoided if graph.avoided != graph.product else None
    if any(not consumers[key] for key in keys if key not in (graph.product, terminal)):
        return _listed("loose_stage")
    band = shared[0] if shared else None
    placement = _placed(graph, order, providers, consumers, band, terminal)
    if placement is None:
        return _listed("no_way")
    if max(placement.columns.values()) + 1 > MAX_COLUMNS:
        return _listed("columns")
    if len(placement.rows) + (1 if band is not None else 0) > MAX_ROWS:
        return _listed("rows")
    room = placement.width * DRAWING_WIDTH - BOX_PADDING
    labels: dict[str, list[str]] = {}
    for node in graph.nodes:
        lines = label_lines(node.label, room, LABEL_SIZE)
        if lines is None or text_width(node.printed, FIGURE_SIZE) > room:
            return _listed("label")
        labels[node.key] = lines
    routed = _routes(graph, order, consumers, placement)
    if routed is None:
        return _listed("no_way")
    routes, tracks = routed
    roomy = _drawing(graph, placement, routes, tracks, labels, "roomy")
    close = _drawing(graph, placement, routes, tracks, labels, "close")
    if _overlaid(roomy) or _overlaid(close):
        return _listed("no_way")
    return StageLayout(form="drawn", why=None, roomy=roomy, close=close)


def _stacked(
    below: Sequence[str],
    above: Sequence[list[str]],
    columns: Mapping[str, int],
    providers: Mapping[str, Sequence[str]],
    consumers: Mapping[str, Sequence[str]],
    order: Mapping[str, int],
    band: str | None,
) -> list[list[str]] | None:
    """The rows above the bottom, bottom to top: each row above the rows it feeds, the rows the
    shared input does not feed before those it does, and of those the row feeding the smaller
    column first."""
    taken = set(below)
    held = list(range(len(above)))
    stacked: list[list[str]] = []
    while held:
        ready = [
            index
            for index in held
            if all(
                one in taken
                for key in above[index]
                for one in consumers[key]
                if one not in above[index]
            )
        ]
        if not ready:
            return None
        chosen = min(
            ready,
            key=lambda index: (
                any(one == band for one in providers[above[index][0]]),
                columns[above[index][-1]],
                order[above[index][0]],
            ),
        )
        stacked.append(above[chosen])
        taken.update(above[chosen])
        held.remove(chosen)
    return stacked
