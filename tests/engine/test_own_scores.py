from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import TypeVar

import numpy as np
import pytest

from ecosemantic.conformance.data import CODES, FIXTURE_DB
from ecosemantic.conformance.systems import fixture_system, split_system
from ecosemantic.engine.calculation import Calculation
from ecosemantic.engine.foreground import Foreground
from ecosemantic.engine.split import (
    ActivityScore,
    LinkedScore,
    OwnScore,
    OwnScores,
    _by_taking,
    split,
)
from ecosemantic.errors import Invalid
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Process, ProductSystem
from ecosemantic.model.refs import (
    BackgroundRef,
    DemandItem,
    ElementaryFlowRef,
    ForegroundRef,
    LinkedProcessRef,
    SystemRef,
)
from ecosemantic.model.separate import Separate, counted_model
from ecosemantic.model.stages import passing, stage_of
from ecosemantic.ports.types import System
from tests.engine.conftest import GWP_METHOD, SMALL, SMALL_GWP, WIDGET, exchange, holder, small


def foreground_of(calculation: Calculation, system: System) -> Foreground:
    assert system.product_system is not None
    return calculation.foreground(system.product_system, system.linked)


def by_ref(scores: OwnScores) -> dict[str, OwnScore]:
    return {part.ref.code: part for part in scores.parts}


def split_of(
    calculation: Calculation, system: System, separate: Separate | None = None
) -> OwnScores:
    assert system.product_system is not None
    return split(
        calculation,
        system.product_system,
        system.linked,
        WIDGET,
        GWP_METHOD,
        Separate() if separate is None else separate,
    )


def inputs_of(part: OwnScore) -> dict[str, float]:
    return {entry.label: entry.score for entry in part.inputs if isinstance(entry, ActivityScore)}


def widget_with_plastic(amount: float) -> System:
    """The fixture's widget taking `amount` kilograms of plastic from the background."""
    system = fixture_system()
    assert system.product_system is not None
    product_system = system.product_system.model_copy(deep=True)
    product_system.process("widget").exchanges.append(
        Exchange(
            id=uuid.uuid4(),
            type="product",
            name="polyethylene",
            amount=amount,
            unit="kilogram",
            input=BackgroundRef(database=FIXTURE_DB, id=CODES["plastic"]),
        )
    )
    return system.model_copy(update={"product_system": product_system})


def test_own_scores_partition_the_widget(calculation: Calculation) -> None:
    scores = split_of(calculation, fixture_system())
    assert scores.total == pytest.approx(4.158)
    assert scores.counted == pytest.approx(4.158)
    parts = by_ref(scores)
    assert list(parts) == ["widget", "frame"]
    widget, frame = parts["widget"], parts["frame"]
    assert widget.direct == pytest.approx(0.1)
    assert inputs_of(widget) == {
        CODES["steel"]: pytest.approx(1.39),
        CODES["elec"]: pytest.approx(1.0),
    }
    assert widget.score == pytest.approx(2.49)
    assert frame.direct == pytest.approx(0.0)
    assert inputs_of(frame) == {CODES["steel"]: pytest.approx(1.668)}
    assert frame.score == pytest.approx(1.668)
    assert abs(sum(part.score for part in scores.parts) - scores.total) <= 1e-12


def test_a_linked_system_is_an_input_of_the_process_taking_it(calculation: Calculation) -> None:
    system = split_system()
    scores = split_of(calculation, system)
    assert scores.total == pytest.approx(4.158)
    widget, frame = scores.parts
    assert widget.ref.code == "widget" and widget.stage is None
    assert widget.score == pytest.approx(2.49)
    assert inputs_of(widget) == {
        CODES["steel"]: pytest.approx(1.39),
        CODES["elec"]: pytest.approx(1.0),
    }
    assert isinstance(frame.ref, LinkedProcessRef) and frame.ref.code == "frame"
    assert frame.stage is None and frame.score == pytest.approx(1.668)
    assert inputs_of(frame) == {CODES["steel"]: pytest.approx(1.668)}
    assert abs(sum(part.score for part in scores.parts) - scores.total) <= 1e-12


def test_own_scores_scale_with_the_demand(calculation: Calculation) -> None:
    system = fixture_system()
    assert system.product_system is not None
    base = split_of(calculation, system)
    doubled = split(
        calculation,
        system.product_system,
        system.linked,
        [DemandItem(ref=ForegroundRef(code="widget"), amount=2.0)],
        GWP_METHOD,
        Separate(),
    )
    assert doubled.total == pytest.approx(2 * base.total)
    assert [part.position for part in doubled.parts] == [part.position for part in base.parts]
    for part, was in zip(doubled.parts, base.parts, strict=True):
        assert part.score == pytest.approx(2 * was.score)
        assert part.direct == pytest.approx(2 * was.direct)
        for value, before in zip(part.inputs, was.inputs, strict=True):
            assert value.score == pytest.approx(2 * before.score)


def test_a_negative_input_is_a_negative_part(calculation: Calculation) -> None:
    # polyethylene scores 5.0 a kilogram: 3 kWh of electricity at 1.0 and 2 kg of CO2
    scores = split_of(calculation, widget_with_plastic(-0.5))
    parts = by_ref(scores)
    widget = parts["widget"]
    assert inputs_of(widget)[CODES["plastic"]] == pytest.approx(-2.5)
    assert widget.score == pytest.approx(-0.01)
    assert parts["frame"].score == pytest.approx(1.668)
    assert scores.total == pytest.approx(1.658)
    assert abs(sum(part.score for part in scores.parts) - scores.total) <= 1e-12


def test_own_scores_take_only_the_systems_own_demand(calculation: Calculation) -> None:
    system = fixture_system()
    assert system.product_system is not None
    steel = DemandItem(ref=BackgroundRef(database=FIXTURE_DB, id=CODES["steel"]), amount=1.0)
    with pytest.raises(Invalid, match="own processes"):
        split(calculation, system.product_system, system.linked, [steel], GWP_METHOD, Separate())


def small_calculation() -> Calculation:
    background = small(["mill", "energy"], ["mill", "energy"], [1.0, 1.0], [False, False])
    return Calculation(background)


_T = TypeVar("_T")


class _Rng:
    """A seeded generator of the choices the random systems are drawn by."""

    def __init__(self, seed: int) -> None:
        self._gen = np.random.default_rng(seed)

    def random(self) -> float:
        return float(self._gen.random())

    def randint(self, low: int, high: int) -> int:
        return int(self._gen.integers(low, high + 1))

    def randrange(self, high: int) -> int:
        return int(self._gen.integers(0, high))

    def uniform(self, low: float, high: float) -> float:
        return float(self._gen.uniform(low, high))

    def choice(self, seq: Sequence[_T]) -> _T:
        return seq[int(self._gen.integers(0, len(seq)))]

    def sample(self, seq: Sequence[_T], k: int) -> list[_T]:
        indices = self._gen.choice(len(seq), size=k, replace=False)
        return [seq[int(i)] for i in indices]


def test_an_avoided_product_inside_a_loop_uses_the_counted_without_it_supply() -> None:
    calculation = small_calculation()
    co2 = ElementaryFlowRef(database=SMALL.elementary_flows, id="co2")
    p = holder(
        "p",
        exchange("production", "p", 1.0),
        exchange("product", "q", 0.5, ForegroundRef(code="q")),
        exchange("product", "q avoided", 0.2, ForegroundRef(code="q"), avoided=True),
        exchange("elementary", "co2", 1.0, co2),
    )
    q = holder(
        "q",
        exchange("production", "q", 1.0),
        exchange("product", "p", 0.4, ForegroundRef(code="p")),
        exchange("elementary", "co2", 3.0, co2),
    )
    system = ProductSystem(
        id=uuid.uuid4(),
        name="loop",
        database=SMALL,
        processes=[p, q],
        reference_process="p",
    )
    [demand] = [DemandItem(ref=ForegroundRef(code="p"), amount=1.0)]
    scores = split(calculation, system, {}, [demand], SMALL_GWP, Separate())
    [avoided] = scores.avoided
    assert avoided.counted
    assert avoided.score == pytest.approx(-0.965909090909091)
    assert avoided.score != pytest.approx(-0.878099173553719)
    assert avoided.score != pytest.approx(-1.0625)
    assert scores.parts[0].score == pytest.approx(1.25)
    assert scores.parts[1].score == pytest.approx(1.875)
    assert scores.counted == pytest.approx(2.159090909090909)


def test_a_loop_delivering_only_through_its_credit_says_its_parts_cannot_be_told() -> None:
    calculation = small_calculation()
    co2 = ElementaryFlowRef(database=SMALL.elementary_flows, id="co2")

    def loop(credit: float) -> ProductSystem:
        a = holder(
            "a",
            exchange("production", "a", 1.0),
            exchange("product", "b", 1.2, ForegroundRef(code="b")),
            exchange("elementary", "co2", 1.0, co2),
        )
        b = holder(
            "b",
            exchange("production", "b", 1.0),
            exchange("product", "a", 1.0, ForegroundRef(code="a")),
            exchange("product", "a avoided", credit, ForegroundRef(code="a"), avoided=True),
            exchange("elementary", "co2", 1.0, co2),
        )
        return ProductSystem(
            id=uuid.uuid4(),
            name="loop-credit",
            database=SMALL,
            processes=[a, b],
            reference_process="a",
        )

    demand = [DemandItem(ref=ForegroundRef(code="a"), amount=1.0)]
    system = loop(0.5)
    foreground = calculation.foreground(system, {})
    score = calculation.scores(calculation.solve(foreground, demand), [SMALL_GWP]).values()[0]
    assert score == pytest.approx(5.5)
    with pytest.raises(Invalid) as caught:
        split(calculation, system, {}, demand, SMALL_GWP, Separate())
    assert str(caught.value) == (
        "without its avoided products, the loop through a and b uses more of its products than "
        "it makes, so what each part adds cannot be told: contribution_analysis by process "
        "answers this model"
    )
    with pytest.raises(Invalid) as caught:
        split(
            calculation,
            system,
            {},
            demand,
            SMALL_GWP,
            Separate(avoided_products=True),
        )
    assert str(caught.value) == (
        "without its avoided products, the loop through a and b uses more of its products than "
        "it makes, so what each part adds cannot be told: contribution_analysis by process "
        "answers this model"
    )
    with pytest.raises(Invalid) as caught:
        split(calculation, loop(0.0), {}, demand, SMALL_GWP, Separate())
    assert "feed each other" in str(caught.value)
    assert "without its avoided products" not in str(caught.value)


def test_two_exchanges_of_one_supplier_one_avoided_hold_two_parts() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    process = holder(
        "p",
        exchange("production", "p", 1.0),
        exchange("product", "mill", 0.5, mill),
        exchange("product", "mill avoided", 0.1, mill, avoided=True),
    )
    system = ProductSystem(
        id=uuid.uuid4(),
        name="two",
        database=SMALL,
        processes=[process],
        reference_process="p",
    )
    scores = split(
        calculation,
        system,
        {},
        [DemandItem(ref=ForegroundRef(code="p"), amount=1.0)],
        SMALL_GWP,
        Separate(),
    )
    [part] = scores.parts
    [normal] = part.inputs
    assert isinstance(normal, ActivityScore) and normal.score == pytest.approx(0.5)
    [avoided] = scores.avoided
    assert avoided.counted and avoided.score == pytest.approx(-0.1)
    assert avoided.exchange.id != normal.label
    assert scores.total == pytest.approx(0.4)
    assert scores.counted == pytest.approx(0.4)


def test_an_avoided_linked_system_is_counted_once_whole_under_its_exchange() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    co2 = ElementaryFlowRef(database=SMALL.elementary_flows, id="co2")
    inner = holder(
        "l",
        exchange("production", "l", 1.0),
        exchange("product", "mill avoided", 0.2, mill, avoided=True),
        exchange("elementary", "co2", 1.0, co2),
    )
    linked = ProductSystem(
        id=uuid.uuid4(),
        name="linked",
        database=SMALL,
        processes=[inner],
        reference_process="l",
    )
    linked = linked.model_copy(update={"hash": content_hash(linked)})
    host = holder(
        "h",
        exchange("production", "h", 1.0),
        exchange(
            "product",
            "linked avoided",
            0.5,
            SystemRef(product_system_id=linked.id, at_hash=linked.hash),
            avoided=True,
        ),
    )
    system = ProductSystem(
        id=uuid.uuid4(),
        name="host",
        database=SMALL,
        processes=[host],
        reference_process="h",
    )
    scores = split(
        calculation,
        system,
        {linked.id: linked},
        [DemandItem(ref=ForegroundRef(code="h"), amount=1.0)],
        SMALL_GWP,
        Separate(),
    )
    taken = [a for a in scores.avoided if a.exchange.name == "linked avoided"]
    assert len(taken) == 1
    assert taken[0].supplier == LinkedProcessRef(
        product_system_id=linked.id, at_hash=linked.hash, code="l"
    )
    assert taken[0].score == pytest.approx(-0.4)
    inner_scores = [a.score for a in scores.avoided if a.exchange.id == inner.exchanges[1].id]
    assert sum(inner_scores) == pytest.approx(0.0)
    assert scores.counted == pytest.approx(-0.4)
    assert scores.total == pytest.approx(-0.4)


def test_a_linked_system_taken_by_stages_a_and_b_lists_its_avoided_under_both() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    inner = holder(
        "l",
        exchange("production", "l", 1.0),
        exchange("product", "mill avoided", 0.2, mill, avoided=True),
    )
    linked = ProductSystem(
        id=uuid.uuid4(),
        name="linked",
        database=SMALL,
        processes=[inner],
        reference_process="l",
    )
    linked = linked.model_copy(update={"hash": content_hash(linked)})
    a = holder(
        "a",
        exchange("production", "a", 1.0),
        exchange(
            "product",
            "l",
            0.5,
            SystemRef(product_system_id=linked.id, at_hash=linked.hash),
        ),
    )
    b = holder(
        "b",
        exchange("production", "b", 1.0),
        exchange(
            "product",
            "l",
            0.5,
            SystemRef(product_system_id=linked.id, at_hash=linked.hash),
        ),
    )
    a.metadata["life_cycle_stage"] = "A"
    b.metadata["life_cycle_stage"] = "B"
    system = ProductSystem(
        id=uuid.uuid4(),
        name="ab",
        database=SMALL,
        processes=[a, b],
        reference_process="a",
    )
    scores = split(
        calculation,
        system,
        {linked.id: linked},
        [
            DemandItem(ref=ForegroundRef(code="a"), amount=1.0),
            DemandItem(ref=ForegroundRef(code="b"), amount=1.0),
        ],
        SMALL_GWP,
        Separate(),
    )
    entries = {
        entry.stage: entry
        for entry in scores.avoided
        if entry.exchange.id == inner.exchanges[1].id and entry.stage in {"A", "B"}
    }
    assert set(entries) == {"A", "B"}
    assert entries["A"].score == pytest.approx(-0.1)
    assert entries["B"].score == pytest.approx(-0.1)
    assert scores.counted == pytest.approx(entries["A"].score + entries["B"].score)
    assert scores.total == pytest.approx(entries["A"].score + entries["B"].score)


def test_a_shared_taking_is_refused_with_its_stage_and_divided_without_it() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    inner = holder(
        "l",
        exchange("production", "l", 1.0),
        exchange("product", "mill avoided", 0.2, mill, avoided=True),
    )
    inner.metadata["life_cycle_stage"] = "own"
    linked = ProductSystem(
        id=uuid.uuid4(),
        name="linked",
        database=SMALL,
        processes=[inner],
        reference_process="l",
    )
    linked = linked.model_copy(update={"hash": content_hash(linked)})
    a = holder(
        "a",
        exchange("production", "a", 1.0),
        exchange(
            "product",
            "l",
            0.5,
            SystemRef(product_system_id=linked.id, at_hash=linked.hash),
        ),
    )
    a.metadata["life_cycle_stage"] = "A"
    b = holder(
        "b",
        exchange("production", "b", 1.0),
        exchange(
            "product",
            "l",
            0.5,
            SystemRef(product_system_id=linked.id, at_hash=linked.hash),
        ),
    )
    system = ProductSystem(
        id=uuid.uuid4(),
        name="shared",
        database=SMALL,
        processes=[a, b],
        reference_process="a",
    )
    demand = [
        DemandItem(ref=ForegroundRef(code="a"), amount=1.0),
        DemandItem(ref=ForegroundRef(code="b"), amount=1.0),
    ]
    with pytest.raises(Invalid, match="is taken by a too") as caught:
        split(
            calculation,
            system,
            {linked.id: linked},
            demand,
            SMALL_GWP,
            Separate(stages=("own",)),
        )
    assert str(caught.value) == (
        "linked is taken by a too, so what it holds of the stage 'own' "
        "cannot be reported separately"
    )
    scores = split(
        calculation,
        system,
        {linked.id: linked},
        demand,
        SMALL_GWP,
        Separate(),
    )
    stages = {entry.stage for entry in scores.avoided if entry.exchange.id == inner.exchanges[1].id}
    assert {"own", "A"} <= stages
    counted = sum(part.score for part in scores.parts) + sum(
        entry.score for entry in scores.avoided if entry.counted
    )
    assert abs(counted - scores.counted) <= 1e-12 * (1 + abs(scores.counted))


def test_a_linked_process_under_a_staged_taker_lists_its_avoided_product_once() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    inner = holder(
        "l",
        exchange("production", "l", 1.0),
        exchange("product", "mill avoided", 0.2, mill, avoided=True),
    )
    inner.metadata["life_cycle_stage"] = "linked_stage"
    linked = ProductSystem(
        id=uuid.uuid4(),
        name="linked",
        database=SMALL,
        processes=[inner],
        reference_process="l",
    )
    linked = linked.model_copy(update={"hash": content_hash(linked)})
    host = holder(
        "h",
        exchange("production", "h", 1.0),
        exchange(
            "product",
            "l",
            0.5,
            SystemRef(product_system_id=linked.id, at_hash=linked.hash),
        ),
    )
    host.metadata["life_cycle_stage"] = "A"
    system = ProductSystem(
        id=uuid.uuid4(),
        name="host",
        database=SMALL,
        processes=[host],
        reference_process="h",
    )
    scores = split(
        calculation,
        system,
        {linked.id: linked},
        [DemandItem(ref=ForegroundRef(code="h"), amount=1.0)],
        SMALL_GWP,
        Separate(),
    )
    entries = [entry for entry in scores.avoided if entry.exchange.name == "mill avoided"]
    assert [entry.stage for entry in entries] == ["A"]
    assert entries[0].score == pytest.approx(-0.1)


def test_a_staged_taker_over_a_linked_system_keeps_both_linked_processes_out_of_parts() -> None:
    calculation = small_calculation()
    first = holder("first", exchange("production", "first", 1.0))
    second = holder("second", exchange("production", "second", 1.0))
    linked = ProductSystem(
        id=uuid.uuid4(),
        name="linked",
        database=SMALL,
        processes=[first, second],
        reference_process="first",
    )
    linked = linked.model_copy(update={"hash": content_hash(linked)})
    taker = holder(
        "taker",
        exchange("production", "taker", 1.0),
        exchange(
            "product",
            "linked",
            0.5,
            SystemRef(product_system_id=linked.id, at_hash=linked.hash),
        ),
    )
    taker.metadata["life_cycle_stage"] = "A"
    system = ProductSystem(
        id=uuid.uuid4(),
        name="host",
        database=SMALL,
        processes=[taker],
        reference_process="taker",
    )
    scores = split(
        calculation,
        system,
        {linked.id: linked},
        [DemandItem(ref=ForegroundRef(code="taker"), amount=1.0)],
        SMALL_GWP,
        Separate(),
    )
    assert [part.ref for part in scores.parts] == [ForegroundRef(code="taker")]
    [part] = scores.parts
    assert all(not isinstance(entry.ref, LinkedProcessRef) for entry in scores.parts)
    [linked_input] = [entry for entry in part.inputs if isinstance(entry, LinkedScore)]
    assert linked_input.ref == LinkedProcessRef(
        product_system_id=linked.id, at_hash=linked.hash, code="first"
    )


def test_by_taking_refuses_a_cycle_of_links_naming_the_systems() -> None:
    calculation = small_calculation()
    alpha_id = uuid.uuid4()
    beta_id = uuid.uuid4()
    alpha = ProductSystem(
        id=alpha_id,
        name="alpha",
        database=SMALL,
        processes=[
            holder(
                "a",
                exchange("production", "a", 1.0),
                exchange(
                    "product",
                    "beta",
                    0.1,
                    SystemRef(product_system_id=beta_id, at_hash="b" * 64),
                ),
            )
        ],
        reference_process="a",
    )
    alpha = alpha.model_copy(update={"hash": "a" * 64})
    beta = ProductSystem(
        id=beta_id,
        name="beta",
        database=SMALL,
        processes=[
            holder(
                "b",
                exchange("production", "b", 1.0),
                exchange(
                    "product",
                    "alpha",
                    0.1,
                    SystemRef(product_system_id=alpha_id, at_hash="a" * 64),
                ),
            )
        ],
        reference_process="b",
    )
    beta = beta.model_copy(update={"hash": "b" * 64})
    host = ProductSystem(
        id=uuid.uuid4(),
        name="host",
        database=SMALL,
        processes=[
            holder(
                "h",
                exchange("production", "h", 1.0),
                exchange(
                    "product",
                    "alpha",
                    1.0,
                    SystemRef(product_system_id=alpha_id, at_hash="a" * 64),
                ),
            )
        ],
        reference_process="h",
    )
    foreground = calculation.foreground(host, {alpha.id: alpha, beta.id: beta})
    d_fg, _ = calculation.placed(foreground, [DemandItem(ref=ForegroundRef(code="h"), amount=1.0)])
    with pytest.raises(Invalid) as caught:
        _by_taking(foreground, d_fg)
    message = str(caught.value)
    assert "alpha" in message and "beta" in message


MILL = BackgroundRef(database=SMALL.name, id="mill")
ENERGY = BackgroundRef(database=SMALL.name, id="energy")
CO2 = ElementaryFlowRef(database=SMALL.elementary_flows, id="co2")


def _made(counter: list[int], tag: str) -> uuid.UUID:
    counter[0] += 1
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"split-random-{tag}-{counter[0]}")


def _rx(
    counter: list[int],
    type_: str,
    name: str,
    amount: float,
    input_: object | None = None,
    avoided: bool = False,
) -> Exchange:
    return Exchange(
        id=_made(counter, "ex"),
        type=type_,
        name=name,
        amount=amount,
        unit="kilogram",
        input=input_,
        avoided=avoided,
    )


def _random_doc(
    rng: _Rng,
    counter: list[int],
    kind: str,
    count: int,
    target: ProductSystem | None,
    bad: bool,
) -> tuple[ProductSystem, dict[str, bool]]:
    if bad and count >= 2:
        a = Process(
            id=_made(counter, "act"),
            code="a",
            name="a",
            unit="kilogram",
            location="GLO",
            reference_product="a",
            exchanges=[
                _rx(counter, "production", "a", 1.0),
                _rx(counter, "product", "b", 1.0, ForegroundRef(code="b")),
            ],
        )
        b = Process(
            id=_made(counter, "act"),
            code="b",
            name="b",
            unit="kilogram",
            location="GLO",
            reference_product="b",
            exchanges=[
                _rx(counter, "production", "b", 1.0),
                _rx(counter, "product", "a", 1.0, ForegroundRef(code="a")),
            ],
        )
        doc = ProductSystem(
            id=_made(counter, "system"),
            name=kind,
            database=SMALL,
            processes=[a, b],
            reference_process="a",
        )
        return doc.model_copy(update={"hash": content_hash(doc)}), {
            "loop": True,
            "credit_loop": False,
            "treatment": False,
            "two_deep": False,
        }
    codes = [f"{kind}{i}" for i in range(count)]
    stages = [rng.choice([None, None, "A", "B", "C"]) for _ in range(count)]
    if count >= 2 and rng.random() < 0.6:
        stages[0] = None
        stages[1] = rng.choice(["A", "B", "C"])
    treat = [False] * count
    if count >= 2 and rng.random() < 0.35:
        treat[rng.randrange(count)] = True
    link_indices: list[int] = []
    if target is not None:
        link_indices = [rng.randrange(count)]
        if kind == "host" and count >= 2 and rng.random() < 0.5:
            second = (link_indices[0] + 1) % count
            link_indices.append(second)
            stages[link_indices[0]] = "A"
            stages[second] = None
    exchanges: list[list[Exchange]] = []
    for i, code in enumerate(codes):
        items = [_rx(counter, "production", code, 1.0)]
        if rng.random() < 0.7:
            ref = rng.choice([MILL, ENERGY])
            items.append(_rx(counter, "product", ref.id, rng.uniform(0.05, 0.8), ref))
        if rng.random() < 0.3:
            ref = rng.choice([MILL, ENERGY])
            items.append(
                _rx(counter, "product", f"{ref.id} avoided", rng.uniform(0.05, 0.25), ref, True)
            )
        if rng.random() < 0.8:
            items.append(_rx(counter, "elementary", "co2", rng.uniform(0.0, 1.5), CO2))
        if target is not None and i in link_indices:
            ref = SystemRef(product_system_id=target.id, at_hash=content_hash(target))
            items.append(
                _rx(
                    counter,
                    "product",
                    target.name,
                    rng.uniform(0.2, 0.6),
                    ref,
                    rng.random() < 0.15,
                )
            )
        exchanges.append(items)
    normal = [i for i in range(count) if not treat[i]]
    looped = len(normal) >= 2
    credited = False
    if looped:
        for k, consumer in enumerate(normal):
            provider = normal[(k + 1) % len(normal)]
            avoided = k == 0 or rng.random() < 0.25
            credited = credited or avoided
            exchanges[consumer].append(
                _rx(
                    counter,
                    "product",
                    codes[provider],
                    rng.uniform(0.05, 0.2),
                    ForegroundRef(code=codes[provider]),
                    avoided,
                )
            )
    if any(treat) and count >= 2:
        t = treat.index(True)
        sender = normal[0] if normal else (t + 1) % count
        exchanges[sender].append(
            _rx(
                counter,
                "waste",
                codes[t],
                rng.uniform(0.1, 0.3),
                ForegroundRef(code=codes[t]),
            )
        )
    for _ in range(rng.randint(0, 2) if count >= 2 else 0):
        consumer, provider = rng.sample(range(count), 2)
        exchanges[consumer].append(
            _rx(
                counter,
                "product",
                codes[provider],
                rng.uniform(0.05, 0.2),
                ForegroundRef(code=codes[provider]),
                rng.random() < 0.3,
            )
        )
    processes = [
        Process(
            id=_made(counter, "act"),
            code=codes[i],
            name=codes[i],
            unit="kilogram",
            location="GLO",
            reference_product=codes[i],
            treats_waste=treat[i],
            metadata={"life_cycle_stage": stages[i]},
            exchanges=exchanges[i],
        )
        for i in range(count)
    ]
    reference = codes[normal[0]] if normal else codes[0]
    doc = ProductSystem(
        id=_made(counter, "system"),
        name=kind,
        database=SMALL,
        processes=processes,
        reference_process=reference,
    )
    return doc.model_copy(update={"hash": content_hash(doc)}), {
        "loop": looped,
        "credit_loop": credited,
        "treatment": any(treat),
        "two_deep": False,
    }


def _random_system(
    rng: _Rng, counter: list[int], bad: bool
) -> tuple[ProductSystem, dict[uuid.UUID, ProductSystem], dict[str, bool]]:
    while True:
        n_host = rng.randint(1, 3)
        n_first = rng.randint(1, 3)
        two = rng.random() < 0.5
        n_second = rng.randint(1, 2) if two else 0
        if 2 <= n_host + n_first + n_second <= 8:
            break
    second: ProductSystem | None = None
    linked: dict[uuid.UUID, ProductSystem] = {}
    if n_second:
        second, _ = _random_doc(rng, counter, "second", n_second, None, False)
        linked[second.id] = second
    first, flags = _random_doc(rng, counter, "first", n_first, second, False)
    linked[first.id] = first
    host, host_flags = _random_doc(rng, counter, "host", n_host, first, bad)
    flags["loop"] = flags["loop"] or host_flags["loop"]
    flags["credit_loop"] = flags["credit_loop"] or host_flags["credit_loop"]
    flags["treatment"] = flags["treatment"] or host_flags["treatment"]
    flags["two_deep"] = second is not None
    return host, linked, flags


def _assert_level_split(
    calculation: Calculation,
    foreground: Foreground,
    demand: list[DemandItem],
) -> None:
    d_fg, _ = calculation.placed(foreground, demand)
    plain, under = _by_taking(foreground, d_fg)
    solved = foreground.solve(d_fg)
    total = plain.copy()
    for levels in under.values():
        total = total + levels
    scale = float(np.abs(solved).sum()) or 1.0
    assert float(np.abs(total - solved).sum()) <= 1e-12 * scale


def test_the_parts_add_to_both_scores() -> None:
    calculation = small_calculation()
    rng = _Rng(20261208)
    counter = [0]
    accepted = 0
    attempts = 0
    counts = {
        "loop": 0,
        "credit_loop": 0,
        "treatment": 0,
        "two_deep": 0,
        "stages_mix": 0,
        "separate_avoided": 0,
        "separate_stages": 0,
        "refused_singular": 0,
        "refused_shared": 0,
    }
    while accepted < 300 and attempts < 4000:
        attempts += 1
        bad = attempts % 17 == 0
        host, linked, flags = _random_system(rng, counter, bad)
        passed = passing(host, linked)
        allowed = sorted(
            {
                stage
                for doc in [host, *linked.values()]
                if doc.id in passed
                for process in doc.processes
                for stage in [stage_of(process)]
                if stage is not None
            }
        )
        if allowed and rng.random() < 0.7:
            stages = tuple(rng.sample(allowed, rng.randint(1, len(allowed))))
        else:
            stages = ()
        separate = Separate(
            avoided_products=rng.random() < 0.5,
            stages=stages,
        )
        demand = [DemandItem(ref=ForegroundRef(code=host.reference_process or ""), amount=1.0)]
        try:
            scores = split(calculation, host, linked, demand, SMALL_GWP, separate)
        except Invalid as error:
            message = str(error)
            if "cannot be reported separately" in message:
                counts["refused_shared"] += 1
                continue
            if any(word in message for word in ("singular", "deliver", "feed each other", "uses")):
                counts["refused_singular"] += 1
                continue
            raise
        accepted += 1
        all_parts = [*scores.parts, *scores.separate]
        gross = sum(abs(part.score) for part in all_parts) + sum(
            abs(entry.score) for entry in scores.avoided
        )
        counted = sum(part.score for part in scores.parts) + sum(
            entry.score for entry in scores.avoided if entry.counted
        )
        apart = sum(part.score for part in scores.separate) + sum(
            entry.score for entry in scores.avoided if not entry.counted
        )
        assert abs(counted - scores.counted) <= 1e-12 * gross
        assert abs(apart - (scores.total - scores.counted)) <= 1e-12 * gross
        c_root, c_linked = counted_model(host, linked, separate)
        counted_fg = calculation.foreground(c_root, c_linked)
        counted_score = float(
            calculation.scores(calculation.solve(counted_fg, demand), [SMALL_GWP]).values()[0]
        )
        assert abs(scores.counted - counted_score) <= 1e-12 * gross
        w_fg = calculation.foreground(host, linked)
        _assert_level_split(calculation, w_fg, demand)
        _assert_level_split(calculation, counted_fg, demand)
        if flags["loop"]:
            counts["loop"] += 1
        if flags["credit_loop"]:
            counts["credit_loop"] += 1
        if flags["treatment"]:
            counts["treatment"] += 1
        if flags["two_deep"]:
            counts["two_deep"] += 1
        all_stages = [
            stage_of(process) for doc in [host, *linked.values()] for process in doc.processes
        ]
        if any(stage is not None for stage in all_stages) and any(
            stage is None for stage in all_stages
        ):
            counts["stages_mix"] += 1
        if separate.avoided_products:
            counts["separate_avoided"] += 1
        if separate.stages:
            counts["separate_stages"] += 1
    assert accepted == 300
    for name, count in counts.items():
        assert count > 0, name
