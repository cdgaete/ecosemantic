from __future__ import annotations

import uuid

import numpy as np
import pytest

from ecosemantic.conformance.data import CODES, FIXTURE_DB
from ecosemantic.conformance.systems import fixture_system, split_system
from ecosemantic.engine.calculation import Calculation
from ecosemantic.errors import Invalid, NotFound
from ecosemantic.model.entities import Exchange, Process, ProductSystem
from ecosemantic.model.refs import BackgroundRef, DemandItem, ElementaryFlowRef, ForegroundRef
from tests.engine.conftest import SMALL, exchange, holder, small


def host() -> ProductSystem:
    system = fixture_system().product_system
    assert system is not None
    return system


def with_input(ref: BackgroundRef | ElementaryFlowRef) -> ProductSystem:
    """The fixture with the widget taking one more input."""
    system = host().model_copy(deep=True)
    kind = "elementary" if isinstance(ref, ElementaryFlowRef) else "product"
    system.process("widget").exchanges.append(
        Exchange(id=uuid.uuid4(), type=kind, name="more", amount=1.0, unit="kilogram", input=ref)
    )
    return system


def test_a_system_on_another_database_is_invalid(calculation: Calculation) -> None:
    other = host().model_copy(update={"database": SMALL})
    with pytest.raises(Invalid, match="is on 'small'"):
        calculation.foreground(other, {})


def test_an_input_from_another_database_is_invalid(calculation: Calculation) -> None:
    with pytest.raises(Invalid, match="widget references database 'small'"):
        calculation.foreground(with_input(BackgroundRef(database="small", id=CODES["steel"])), {})
    with pytest.raises(Invalid, match="widget references elementary flows 'small-biosphere'"):
        calculation.foreground(
            with_input(ElementaryFlowRef(database="small-biosphere", id="co2")), {}
        )


def test_an_input_the_background_does_not_hold_is_not_found(calculation: Calculation) -> None:
    missing = f"{uuid.uuid4()}_{uuid.uuid4()}"
    with pytest.raises(NotFound, match="names background dataset"):
        calculation.foreground(with_input(BackgroundRef(database=FIXTURE_DB, id=missing)), {})
    flows = calculation.background.database.elementary_flows
    with pytest.raises(NotFound, match="names elementary flow"):
        calculation.foreground(
            with_input(ElementaryFlowRef(database=flows, id=str(uuid.uuid4()))), {}
        )


def test_a_link_to_a_system_the_calculation_was_not_given_is_not_found(
    calculation: Calculation,
) -> None:
    system = split_system()
    assert system.product_system is not None
    with pytest.raises(NotFound, match="which the calculation was not given"):
        calculation.foreground(system.product_system, {})


def test_a_link_to_a_system_at_another_hash_is_invalid(calculation: Calculation) -> None:
    system = split_system()
    assert system.product_system is not None
    [(frame_id, frame)] = system.linked.items()
    moved = frame.model_copy(update={"hash": "0" * 64})
    with pytest.raises(Invalid, match="the calculation was given"):
        calculation.foreground(system.product_system, {frame_id: moved})


def test_a_flow_no_background_activity_emits_is_computed() -> None:
    background = small(["mill", "energy"], ["mill", "energy"], [1.0, 1.0], [False, False])
    calculation = Calculation(background)
    product_system = ProductSystem(
        id=uuid.uuid4(),
        name="noisy",
        database=SMALL,
        processes=[
            Process(
                id=uuid.uuid4(),
                code="noisy",
                name="noisy",
                unit="unit",
                location="GLO",
                reference_product="noisy",
                exchanges=[
                    Exchange(
                        id=uuid.uuid4(), type="production", name="noisy", amount=1.0, unit="unit"
                    ),
                    Exchange(
                        id=uuid.uuid4(),
                        type="elementary",
                        name="noise",
                        amount=3.0,
                        unit="kilogram",
                        input=ElementaryFlowRef(database=SMALL.elementary_flows, id="noise"),
                    ),
                ],
            )
        ],
        reference_process="noisy",
    )
    foreground = calculation.foreground(product_system, {})
    solution = calculation.solve(
        foreground, [DemandItem(ref=ForegroundRef(code="noisy"), amount=2.0)]
    )
    inventory = calculation.inventory(solution)
    amounts = dict(
        zip(
            inventory.amounts.coords["flow"].labels.tolist(),
            inventory.amounts.values().tolist(),
            strict=True,
        )
    )
    assert amounts == {"co2": 0.0, "noise": 6.0}
    assert inventory.sources == {"noise": "noisy"}


def test_a_foreground_keeps_each_exchange_as_an_entry_that_rebuilds_its_blocks(
    calculation: Calculation,
) -> None:
    system = host()
    fg = calculation.foreground(system, {})
    own = fg.entries["own"]
    assert fg.entries["own"].matrix(np.asarray(own.amounts), fg.technosphere.shape).toarray() == (
        pytest.approx(fg.technosphere.toarray())
    )
    for block, matrix in (("uses", fg.uses), ("direct", fg.direct)):
        entries = fg.entries[block]
        rebuilt = entries.matrix(np.asarray(entries.amounts), matrix.shape)
        assert rebuilt.toarray() == pytest.approx(matrix.toarray())
    widget = system.process("widget")
    steel = widget.exchanges[1]
    at = fg.entries["uses"].keys.index((system.id.int, steel.id.int))
    assert fg.entries["uses"].uncertainties[at] == steel.uncertainty
    # production enters as stated, a use of a foreground product negated
    assert sorted(zip(own.amounts, own.flipped, strict=True)) == [
        (0.25, True),
        (1.0, False),
        (1.0, False),
    ]


def test_a_foreground_solves_over_a_technosphere_it_is_given(calculation: Calculation) -> None:
    fg = calculation.foreground(host(), {})
    demand = np.array([1.0, 0.0])
    # every amount doubled halves the supply that meets the demand
    assert fg.solve_over((2 * fg.technosphere).tocsc(), demand) == pytest.approx(
        fg.solve(demand) / 2
    )


def every_word() -> ProductSystem:
    """A system whose plant column holds every word of the table the spec states."""
    plant = holder(
        "plant",
        exchange("production", "plant", 1.0),
        exchange("product", "maker", 0.5, ForegroundRef(code="maker")),
        exchange("product", "maker, avoided", 0.25, ForegroundRef(code="maker"), avoided=True),
        exchange("waste", "scrap", 0.5, ForegroundRef(code="sink")),
        exchange("waste", "scrap, avoided", 0.25, ForegroundRef(code="sink"), avoided=True),
        exchange("product", "mill", 2.0, BackgroundRef(database=SMALL.name, id="mill")),
        exchange(
            "elementary",
            "co2",
            3.0,
            ElementaryFlowRef(database=SMALL.elementary_flows, id="co2"),
        ),
    )
    maker = holder("maker", exchange("production", "maker", 1.0))
    sink = holder("sink", exchange("production", "waste", 1.0), treats_waste=True)
    return ProductSystem(
        id=uuid.uuid4(),
        name="words",
        database=SMALL,
        processes=[plant, maker, sink],
        reference_process="plant",
    )


def test_one_process_holding_every_word_states_the_matrix_the_table_states() -> None:
    background = small(["mill", "energy"], ["mill", "energy"], [1.0, 1.0], [False, False])
    foreground = Calculation(background).foreground(every_word(), {})
    assert foreground.production.tolist() == [1.0, 1.0, -1.0]
    assert foreground.technosphere.toarray().tolist() == [
        [1.0, 0.0, 0.0],
        [-0.25, 1.0, 0.0],
        [0.25, 0.0, -1.0],
    ]
    assert foreground.uses.toarray().tolist() == [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0]]
    assert foreground.direct.toarray().tolist() == [[3.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    own = foreground.entries["own"]
    stated = zip(own.rows, own.columns, own.amounts, own.flipped, own.production, strict=True)
    assert list(stated) == [
        (0, 0, 1.0, False, True),
        (1, 0, 0.5, True, False),
        (1, 0, 0.25, False, False),
        (2, 0, 0.5, False, False),
        (2, 0, 0.25, True, False),
        (1, 1, 1.0, False, True),
        (2, 2, 1.0, True, True),
    ]


def test_two_exchanges_of_one_supplier_one_avoided_are_two_entries() -> None:
    background = small(["mill", "energy"], ["mill", "energy"], [1.0, 1.0], [False, False])
    taker = holder(
        "taker",
        exchange("production", "taker", 1.0),
        exchange("product", "maker", 0.5, ForegroundRef(code="maker")),
        exchange("product", "maker, avoided", 0.25, ForegroundRef(code="maker"), avoided=True),
    )
    maker = holder("maker", exchange("production", "maker", 1.0))
    system = ProductSystem(
        id=uuid.uuid4(),
        name="pair",
        database=SMALL,
        processes=[taker, maker],
        reference_process="taker",
    )
    foreground = Calculation(background).foreground(system, {})
    own = foreground.entries["own"]
    positions = zip(own.rows, own.columns, strict=True)
    at = [i for i, position in enumerate(positions) if position == (1, 0)]
    assert [(own.amounts[i], own.flipped[i]) for i in at] == [(0.5, True), (0.25, False)]
    assert foreground.technosphere.toarray()[1, 0] == pytest.approx(0.25 - 0.5)
