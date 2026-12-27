from __future__ import annotations

import uuid

import pytest

from ecosemantic.conformance.background import fixture_background
from ecosemantic.conformance.data import GWP, WATER
from ecosemantic.engine.background import Background, Factors, Rows
from ecosemantic.engine.calculation import Calculation
from ecosemantic.model.entities import Exchange, ExchangeType, Method, Process
from ecosemantic.model.refs import Database, DemandItem, ExchangeInput, ForegroundRef

GWP_METHOD = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
WATER_METHOD = Method.of(WATER, "m3", direction=None, caveat=None)
WIDGET = [DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)]
SMALL = Database(
    name="small",
    elementary_flows="small-biosphere",
    scheme="olca",
    version="1",
    system_model="unit process",
)
SMALL_GWP = Method.of(
    ("small", "gwp", "climate change", "GWP100"),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)


def small(
    rows: list[str], columns: list[str], amounts: list[float], flipped: list[bool]
) -> Background:
    """Two activities, a mill and its energy, and two flows, one of them emitted by nothing."""
    return Background.compile(
        SMALL,
        activities=["mill", "energy"],
        flows=["co2", "noise"],
        methods=[SMALL_GWP],
        technosphere=Rows(
            rows=rows,
            columns=columns,
            amounts=amounts,
            flipped=flipped,
            uncertainties=[None] * len(rows),
        ),
        biosphere=Rows(
            rows=["co2"], columns=["mill"], amounts=[1.0], flipped=[False], uncertainties=[None]
        ),
        factors=Factors(categories=[SMALL_GWP.id], flows=["co2"], values=[1.0]),
    )


def exchange(
    type_: ExchangeType,
    name: str,
    amount: float,
    input_: ExchangeInput | None = None,
    avoided: bool = False,
) -> Exchange:
    """One exchange of a test process, on one kilogram."""
    return Exchange(
        id=uuid.uuid4(),
        type=type_,
        name=name,
        amount=amount,
        unit="kilogram",
        input=input_,
        avoided=avoided,
    )


def holder(code: str, *exchanges: Exchange, treats_waste: bool = False) -> Process:
    """A test process of its own code, in kilograms, at GLO."""
    return Process(
        id=uuid.uuid4(),
        code=code,
        name=code,
        unit="kilogram",
        location="GLO",
        reference_product=code,
        treats_waste=treats_waste,
        exchanges=list(exchanges),
    )


@pytest.fixture(scope="module")
def background(tmp_path_factory: pytest.TempPathFactory) -> Background:
    return fixture_background(tmp_path_factory.mktemp("engine"))


@pytest.fixture(scope="module")
def calculation(background: Background) -> Calculation:
    return Calculation(background)
