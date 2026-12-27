from __future__ import annotations

import uuid

import pytest

from ecosemantic.errors import Invalid
from ecosemantic.model.direction import leaves, outgoing, signed
from ecosemantic.model.entities import Exchange, ExchangeType, Process
from ecosemantic.model.refs import BackgroundRef, ElementaryFlowRef

AMOUNT = 8.0


def a_process(treats_waste: bool) -> Process:
    return Process(
        id=uuid.uuid4(),
        code="plant",
        name="plant",
        unit="kilogram",
        location="GLO",
        reference_product="plant",
        treats_waste=treats_waste,
    )


def an_exchange(type_: ExchangeType, avoided: bool, amount: float = AMOUNT) -> Exchange:
    ref = (
        ElementaryFlowRef(database="b", id="f")
        if type_ == "elementary"
        else BackgroundRef(database="d", id="x")
    )
    return Exchange(
        id=uuid.uuid4(),
        type=type_,
        name="heat",
        amount=amount,
        unit="kilogram",
        input=None if type_ == "production" else ref,
        avoided=avoided,
    )


@pytest.mark.parametrize(
    ("treats", "type_", "avoided", "out"),
    [
        (False, "production", False, True),
        (True, "production", False, False),
        (False, "product", False, False),
        (False, "product", True, True),
        (False, "waste", False, True),
        (False, "waste", True, False),
    ],
)
def test_each_word_says_whether_an_amount_leaves(
    treats: bool, type_: ExchangeType, avoided: bool, out: bool
) -> None:
    process = a_process(treats)
    assert leaves(process, an_exchange(type_, avoided)) is out


@pytest.mark.parametrize(
    ("treats", "type_", "avoided", "out"),
    [
        (False, "production", False, True),
        (True, "production", False, False),
        (False, "product", False, False),
        (False, "product", True, True),
        (False, "waste", False, True),
        (False, "waste", True, False),
    ],
)
def test_the_words_alone_say_whether_an_amount_leaves(
    treats: bool, type_: ExchangeType, avoided: bool, out: bool
) -> None:
    assert outgoing(type_, avoided=avoided, treats_waste=treats) is out


@pytest.mark.parametrize(
    ("treats", "type_", "avoided", "out"),
    [
        (False, "production", False, AMOUNT),
        (True, "production", False, -AMOUNT),
        (False, "product", False, -AMOUNT),
        (False, "product", True, AMOUNT),
        (False, "waste", False, AMOUNT),
        (False, "waste", True, -AMOUNT),
    ],
)
def test_the_signed_amount_is_negated_where_it_enters(
    treats: bool, type_: ExchangeType, avoided: bool, out: float
) -> None:
    process = a_process(treats)
    assert signed(process, an_exchange(type_, avoided)) == pytest.approx(out)


def test_an_elementary_exchange_has_no_direction_of_its_own() -> None:
    process = a_process(treats_waste=False)
    elementary = an_exchange("elementary", avoided=False)
    with pytest.raises(Invalid, match="elementary"):
        leaves(process, elementary)
    with pytest.raises(Invalid, match="elementary"):
        signed(process, elementary)
