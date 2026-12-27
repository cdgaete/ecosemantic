"""The split of a score into what is counted, what is reported separately and what is avoided."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ecosemantic.engine.calculation import Calculation
from ecosemantic.engine.foreground import Block, Foreground
from ecosemantic.errors import Invalid
from ecosemantic.model.direction import signed
from ecosemantic.model.entities import Exchange, Method, ProductSystem
from ecosemantic.model.refs import DemandItem, ForegroundRef, LinkedProcessRef, SystemRef
from ecosemantic.model.separate import Separate, counted_model
from ecosemantic.model.stages import stage_of
from ecosemantic.model.validation import stuck_without_credit

Worth = Callable[[Block, int], float]


@dataclass(frozen=True)
class ActivityScore:
    """A background activity an own process takes, by its label, and that input's share of the
    score."""

    label: str
    score: float


@dataclass(frozen=True)
class LinkedScore:
    """A linked system's column an own process takes, and that input's share of the score."""

    ref: ForegroundRef | LinkedProcessRef
    position: int
    score: float


@dataclass(frozen=True)
class OwnScore:
    """One of the product system's own processes, by the ref a result names it: its foreground
    column, its direct emissions characterised, the inputs carrying the scores upstream of it,
    and the sum of both."""

    ref: ForegroundRef | LinkedProcessRef
    position: int
    stage: str | None
    direct: float
    inputs: tuple[ActivityScore | LinkedScore, ...]
    score: float


@dataclass(frozen=True)
class AvoidedScore:
    """One avoided exchange taken by a process at a level, with its supplier's label or ref."""

    position: int
    stage: str | None
    exchange: Exchange
    supplier: str | ForegroundRef | LinkedProcessRef
    score: float
    counted: bool


@dataclass(frozen=True)
class OwnScores:
    """The total and counted scores, and the parts, separate parts and avoided exchanges that
    add to them."""

    total: float
    counted: float
    parts: tuple[OwnScore, ...]
    separate: tuple[OwnScore, ...]
    avoided: tuple[AvoidedScore, ...]


def _same_documents(
    root: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    other_root: ProductSystem,
    other_linked: Mapping[uuid.UUID, ProductSystem],
) -> bool:
    """Whether two document sets hold the same documents."""
    if root is not other_root or linked.keys() != other_linked.keys():
        return False
    return all(linked[key] is other_linked[key] for key in linked)


def _models(
    calculation: Calculation,
    system: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    separate: Separate,
) -> tuple[Foreground, Foreground, Foreground]:
    """The whole, counted and avoided-free foregrounds, reusing one where the documents match."""
    c_root, c_linked = counted_model(system, linked, separate)
    n_root, n_linked = counted_model(c_root, c_linked, Separate(avoided_products=True))
    stuck = stuck_without_credit(system, linked)
    if stuck:
        named = stuck[0] if len(stuck) == 1 else f"{', '.join(stuck[:-1])} and {stuck[-1]}"
        raise Invalid(
            f"without its avoided products, the loop through {named} uses more of its products "
            "than it makes, so what each part adds cannot be told: contribution_analysis by "
            "process answers this model"
        )
    w = calculation.foreground(system, linked)
    c = (
        w
        if _same_documents(system, linked, c_root, c_linked)
        else calculation.foreground(c_root, c_linked)
    )
    if _same_documents(c_root, c_linked, n_root, n_linked):
        return w, c, c
    n = calculation.foreground(n_root, n_linked)
    return w, c, n


def _cumulative(
    foreground: Foreground, factors: np.ndarray, b: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Each column's direct cost and its cumulative score per unit."""
    own = np.asarray(factors @ foreground.direct).ravel()
    found = foreground.solve_transposed(own + np.asarray(foreground.uses.T @ b).ravel())
    return own, found


def _worth(b: np.ndarray, cumulative: np.ndarray) -> Worth:
    """The score per unit of a supplier in a block row."""

    def found(block: Block, row: int) -> float:
        return float(b[row] if block == "uses" else cumulative[row])

    return found


def _takers(
    foreground: Foreground, cols_of: Mapping[uuid.UUID, list[int]], host: uuid.UUID
) -> dict[uuid.UUID, set[uuid.UUID]]:
    """The systems each linked document's takers belong to."""
    takers: dict[uuid.UUID, set[uuid.UUID]] = {
        system: set() for system in cols_of if system != host
    }
    for column in foreground.columns:
        for exchange in column.process.exchanges:
            ref = exchange.input
            if isinstance(ref, SystemRef) and ref.product_system_id in cols_of:
                if ref.product_system_id != column.system:
                    takers.setdefault(ref.product_system_id, set()).add(column.system)
    return takers


def _document_order(
    foreground: Foreground,
    cols_of: Mapping[uuid.UUID, list[int]],
    takers: Mapping[uuid.UUID, set[uuid.UUID]],
    host: uuid.UUID,
) -> list[uuid.UUID]:
    """The linked documents after every document that takes them; Invalid on a link cycle."""
    placed = {host}
    remaining = set(cols_of) - {host}
    order: list[uuid.UUID] = []
    while remaining:
        ready = [system for system in remaining if takers.get(system, set()) <= placed]
        if not ready:
            names = sorted(foreground.linked_names.get(system, str(system)) for system in remaining)
            raise Invalid(f"the links cycle among {', '.join(names)}")
        chosen = sorted(ready, key=str)[0]
        order.append(chosen)
        placed.add(chosen)
        remaining.discard(chosen)
    return order


def _target_demands(
    foreground: Foreground,
    target: uuid.UUID,
    reference: int,
    plain: np.ndarray,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """The plain and staged demands on one linked system from its takers."""
    n = len(foreground.columns)
    q = np.zeros(n)
    by_stage: dict[str, np.ndarray] = {}
    for j, column in enumerate(foreground.columns):
        level = plain[j]
        if level == 0:
            continue
        process = column.process
        stage = stage_of(process)
        for exchange in process.exchanges:
            ref = exchange.input
            if not isinstance(ref, SystemRef) or ref.product_system_id != target:
                continue
            added = -signed(process, exchange) * level
            if stage is None:
                q[reference] += added
            else:
                if stage not in by_stage:
                    by_stage[stage] = np.zeros(n)
                by_stage[stage][reference] += added
    return q, by_stage


def _by_taking(foreground: Foreground, d: np.ndarray) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """The level each column shows as its own, plain, and the levels running under each staged
    taker, over the host and the linked documents from the host down."""
    columns = foreground.columns
    n = len(columns)
    host = foreground.product_system.id
    solved = foreground.solve(d)
    plain = np.array([solved[j] if columns[j].system == host else 0.0 for j in range(n)])
    cols_of: dict[uuid.UUID, list[int]] = {}
    for j, column in enumerate(columns):
        cols_of.setdefault(column.system, []).append(j)
    takers = _takers(foreground, cols_of, host)
    order = _document_order(foreground, cols_of, takers, host)
    under: dict[str, np.ndarray] = {}
    for target in order:
        reference = foreground.reference_columns.get(target)
        if reference is None:
            continue
        q, by_stage = _target_demands(foreground, target, reference, plain)
        plain[cols_of[target]] = foreground.solve(q)[cols_of[target]]
        for stage, demand in by_stage.items():
            solved_under = foreground.solve(demand)
            if stage not in under:
                under[stage] = np.zeros(n)
            under[stage] = under[stage] + solved_under
    return plain, under


def _own_part(
    foreground: Foreground,
    j: int,
    exchanges: Sequence[Exchange],
    level: float,
    worth: Worth,
    direct: float,
) -> OwnScore:
    """One process's own part from the exchanges listed at a level."""
    column = foreground.columns[j]
    process = column.process
    stage = stage_of(process)
    inputs: list[ActivityScore | LinkedScore] = []
    for exchange in exchanges:
        if not exchange.supplied():
            continue
        block, row = foreground.supplier_of(j, exchange)
        score = float(-signed(process, exchange) * level * worth(block, row))
        if block == "uses":
            label = str(foreground.background.coords["activity"].labels[row])
            inputs.append(ActivityScore(label=label, score=score))
        elif isinstance(exchange.input, SystemRef) and stage is not None:
            inputs.append(LinkedScore(ref=foreground.ref(row), position=row, score=score))
    return OwnScore(
        ref=foreground.ref(j),
        position=j,
        stage=stage,
        direct=direct,
        inputs=tuple(inputs),
        score=direct + sum(entry.score for entry in inputs),
    )


def _parts(
    foreground: Foreground,
    own: np.ndarray,
    plain: np.ndarray,
    worth: Worth,
) -> list[OwnScore]:
    """The counted own parts of the columns that stand."""
    found: list[OwnScore] = []
    for j, column in enumerate(foreground.columns):
        host = column.system == foreground.product_system.id
        if not host and plain[j] == 0:
            continue
        found.append(
            _own_part(
                foreground,
                j,
                column.process.exchanges,
                float(plain[j]),
                worth,
                float(own[j] * plain[j]),
            )
        )
    return found


def _ids(foreground: Foreground) -> set[uuid.UUID]:
    """Every exchange id the foreground holds."""
    return {exchange.id for column in foreground.columns for exchange in column.process.exchanges}


def _avoided_ids(foreground: Foreground) -> set[uuid.UUID]:
    """Every avoided exchange id the foreground holds."""
    return {
        exchange.id
        for column in foreground.columns
        for exchange in column.process.exchanges
        if exchange.avoided
    }


def _avoided_entry(
    j: int,
    stage: str | None,
    exchange: Exchange,
    supplier: str | ForegroundRef | LinkedProcessRef,
    score: float,
    counted: bool,
) -> AvoidedScore:
    """One avoided score at a taking column and stage."""
    return AvoidedScore(
        position=j,
        stage=stage,
        exchange=exchange,
        supplier=supplier,
        score=score,
        counted=counted,
    )


def _avoided_exchange(
    foreground: Foreground,
    j: int,
    exchange: Exchange,
    worth: Worth,
    plain: np.ndarray,
    under: Mapping[str, np.ndarray],
    counted: bool,
) -> list[AvoidedScore]:
    """The avoided scores of one exchange at its plain and staged levels."""
    process = foreground.columns[j].process
    host = foreground.columns[j].system == foreground.product_system.id
    block, row = foreground.supplier_of(j, exchange)
    if block == "uses":
        supplier: str | ForegroundRef | LinkedProcessRef = str(
            foreground.background.coords["activity"].labels[row]
        )
    else:
        supplier = foreground.ref(row)
    base = -signed(process, exchange) * worth(block, row)
    found: list[AvoidedScore] = []
    if plain[j] != 0 or host:
        found.append(
            _avoided_entry(
                j, stage_of(process), exchange, supplier, float(base * plain[j]), counted
            )
        )
    for stage, levels in under.items():
        if levels[j] != 0:
            found.append(
                _avoided_entry(j, stage, exchange, supplier, float(base * levels[j]), counted)
            )
    return found


def _avoided(
    foreground: Foreground,
    taken: set[uuid.UUID],
    worth: Worth,
    plain: np.ndarray,
    under: Mapping[str, np.ndarray],
    counted: bool,
) -> list[AvoidedScore]:
    """Avoided exchanges of the foreground in taken, at the plain and staged levels given."""
    found: list[AvoidedScore] = []
    for j, column in enumerate(foreground.columns):
        for exchange in column.process.exchanges:
            if not exchange.avoided or exchange.id not in taken:
                continue
            found.extend(_avoided_exchange(foreground, j, exchange, worth, plain, under, counted))
    return found


def _separate(
    foreground: Foreground,
    counted: Foreground,
    own: np.ndarray,
    level: np.ndarray,
    worth: Worth,
) -> list[OwnScore]:
    """The parts of the exchanges the whole model holds and the counted model does not."""
    found: list[OwnScore] = []
    counted_ids = _ids(counted)
    for j, column in enumerate(foreground.columns):
        process = column.process
        host = column.system == foreground.product_system.id
        if not host and level[j] == 0:
            continue
        lost = [
            exchange
            for exchange in process.exchanges
            if exchange.id not in counted_ids and not exchange.avoided
        ]
        w_elements = {e.id for e in process.exchanges if e.type == "elementary"}
        c_elements = {e.id for e in counted.columns[j].process.exchanges if e.type == "elementary"}
        emissions_apart = w_elements != c_elements
        if not lost and not emissions_apart:
            continue
        direct = float(own[j] * level[j]) if emissions_apart else 0.0
        found.append(_own_part(foreground, j, lost, float(level[j]), worth, direct))
    return found


def _base(
    calculation: Calculation,
    foreground: Foreground,
    demand: Sequence[DemandItem],
    method: Method,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The placed demand, the factor row and the background intensity."""
    d_fg, d_bg = calculation.placed(foreground, demand)
    if d_bg.any():
        raise Invalid("a split by stage takes demand items on the product system's own processes")
    [position] = calculation.background.positions([method])
    return d_fg, calculation.factors(position), calculation.intensity_rows([position])[0]


def _cumulatives(
    w: Foreground,
    c: Foreground,
    n: Foreground,
    factors: np.ndarray,
    b: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The direct costs and cumulative scores of the whole, counted and avoided-free models."""
    own_w, c_w = _cumulative(w, factors, b)
    if c is w:
        own_c, c_c = own_w, c_w
    else:
        own_c, c_c = _cumulative(c, factors, b)
    if n is c:
        own_n, c_n = own_c, c_c
    else:
        own_n, c_n = _cumulative(n, factors, b)
    return own_w, c_w, c_c, own_n, c_n


def _total(
    calculation: Calculation,
    foreground: Foreground,
    demand: Sequence[DemandItem],
    factors: np.ndarray,
) -> float:
    """The score of a model's solution over a demand."""
    return float(factors @ calculation.solve(foreground, demand).inventory.data)


def split(
    calculation: Calculation,
    system: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    demand: Sequence[DemandItem],
    method: Method,
    separate: Separate,
) -> OwnScores:
    """The total and counted scores of a demand, with the counted parts, the separate parts
    and the avoided exchanges that add to them."""
    w, c, n = _models(calculation, system, linked, separate)
    d_fg, factors, b = _base(calculation, w, demand, method)
    own_w, c_w, c_c, own_n, c_n = _cumulatives(w, c, n, factors, b)
    s_c = c.solve(d_fg)
    plain_c, under_c = _by_taking(c, d_fg)
    plain_n, under_n = _by_taking(n, d_fg)
    parts = _parts(n, own_n, plain_n, _worth(b, c_n))
    avoided = [
        *_avoided(c, _ids(c) - _ids(n), _worth(b, c_c), plain_n, under_n, True),
        *_avoided(
            w,
            _avoided_ids(w) - _ids(c),
            _worth(b, c_w),
            plain_c,
            under_c,
            False,
        ),
    ]
    separate_parts = _separate(w, c, own_w, s_c, _worth(b, c_w))
    return OwnScores(
        total=_total(calculation, w, demand, factors),
        counted=_total(calculation, c, demand, factors),
        parts=tuple(parts),
        separate=tuple(separate_parts),
        avoided=tuple(avoided),
    )
