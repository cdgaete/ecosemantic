from __future__ import annotations

import uuid

import numpy as np
import pytest

from ecosemantic.conformance.background import looped_background
from ecosemantic.conformance.data import LOOP_CODES
from ecosemantic.engine.background import Background, Factors, Rows
from ecosemantic.engine.calculation import Calculation
from ecosemantic.engine.loops import loops_of
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.refs import DemandItem, ElementaryFlowRef, ForegroundRef
from ecosemantic.model.validation import credit_loops
from tests.engine.conftest import SMALL, SMALL_GWP, exchange, holder, small


def test_the_loops_of_a_background_are_its_strongly_connected_groups(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    background = looped_background(tmp_path_factory.mktemp("loops"))
    found = Calculation(background).loops()
    labels = background.coords["activity"].labels
    assert [sorted(labels[m].tolist()) for m in found.members] == [
        sorted([LOOP_CODES["pellet"], LOOP_CODES["heat"]])
    ]
    assert found.signs.tolist() == [1.0, 1.0, 1.0]


def test_a_loop_holding_a_credit_is_left_out() -> None:
    # the energy's use of the mill's product is negative, a credit inside the loop
    background = Background.compile(
        SMALL,
        activities=["mill", "energy"],
        flows=["co2", "noise"],
        methods=[SMALL_GWP],
        technosphere=Rows(
            rows=["mill", "energy", "energy", "mill"],
            columns=["mill", "energy", "mill", "energy"],
            amounts=[1.0, 1.0, 0.5, -0.2],
            flipped=[False, False, True, True],
            uncertainties=[None] * 4,
        ),
        biosphere=Rows(
            rows=["co2"], columns=["mill"], amounts=[1.0], flipped=[False], uncertainties=[None]
        ),
        factors=Factors(categories=[SMALL_GWP.id], flows=["co2"], values=[1.0]),
    )
    found = loops_of(Calculation(background).technosphere)
    assert found.members == ()
    np.testing.assert_array_equal(found.signs, [1.0, 1.0])


def a_loop(words: bool) -> ProductSystem:
    """A plant that sends waste to a treatment that takes the plant's product in turn. With
    `words` the waste is a waste and the treatment treats one; without it the waste is a product
    of a negative amount and the treatment's production is negative."""
    sent = (
        exchange("waste", "scrap", 0.5, ForegroundRef(code="treatment"))
        if words
        else exchange("product", "scrap", -0.5, ForegroundRef(code="treatment"))
    )
    plant = holder("plant", exchange("production", "plant", 1.0), sent)
    treatment = holder(
        "treatment",
        exchange("production", "scrap", 1.0 if words else -1.0),
        exchange("product", "plant", 0.5, ForegroundRef(code="plant")),
        exchange(
            "elementary",
            "co2",
            3.0,
            ElementaryFlowRef(database=SMALL.elementary_flows, id="co2"),
        ),
        treats_waste=words,
    )
    return ProductSystem(
        id=uuid.uuid4(),
        name="loop",
        database=SMALL,
        processes=[plant, treatment],
        reference_process="plant",
    )


def scored(calculation: Calculation, system: ProductSystem) -> float:
    """The system's score under the small background's one method."""
    demand = [DemandItem(ref=ForegroundRef(code="plant"), amount=1.0)]
    solution = calculation.solve(calculation.foreground(system, {}), demand)
    return float(calculation.scores(solution, [SMALL_GWP]).values()[0])


def test_a_loop_through_a_waste_and_its_treatment_scores_as_the_signed_loop() -> None:
    background = small(["mill", "energy"], ["mill", "energy"], [1.0, 1.0], [False, False])
    calculation = Calculation(background)
    words, signs = a_loop(words=True), a_loop(words=False)
    assert credit_loops(words) == credit_loops(signs) == []
    assert scored(calculation, words) == pytest.approx(2.0)
    assert scored(calculation, signs) == pytest.approx(2.0)


def products() -> ProductSystem:
    """Two processes feeding each other, each making a product."""
    mill = holder(
        "mill",
        exchange("production", "flour", 1.0),
        exchange("product", "grain", 0.5, ForegroundRef(code="farm")),
    )
    farm = holder(
        "farm",
        exchange("production", "grain", 1.0),
        exchange("product", "flour", 0.4, ForegroundRef(code="mill")),
    )
    return ProductSystem(
        id=uuid.uuid4(),
        name="pair",
        database=SMALL,
        processes=[mill, farm],
        reference_process="mill",
    )


def test_an_avoided_product_inside_a_loop_is_a_credit() -> None:
    system = products()
    assert credit_loops(system) == []
    credited = system.model_copy(deep=True)
    credited.process("farm").exchanges[1].avoided = True
    assert credit_loops(credited) == [["farm", "mill"]]


def test_an_avoided_waste_inside_a_loop_is_a_credit() -> None:
    system = a_loop(words=True)
    assert credit_loops(system) == []
    credited = system.model_copy(deep=True)
    credited.process("plant").exchanges[1].avoided = True
    assert credit_loops(credited) == [["plant", "treatment"]]


def test_a_treatment_sending_itself_more_waste_than_it_treats_is_refused_positively() -> None:
    background = small(["mill", "energy"], ["mill", "energy"], [1.0, 1.0], [False, False])
    system = ProductSystem(
        id=uuid.uuid4(),
        name="its own",
        database=SMALL,
        processes=[
            holder(
                "treatment",
                exchange("production", "scrap", 1.0),
                exchange("waste", "scrap", 2.0, ForegroundRef(code="treatment")),
                treats_waste=True,
            )
        ],
        reference_process="treatment",
    )
    with pytest.raises(Invalid, match="uses 2 of its own product and makes 1"):
        Calculation(background).foreground(system, {})
