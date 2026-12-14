from __future__ import annotations

import uuid

import pytest

from ecosemantic.conformance.calculation import GWP_METHOD, WATER_METHOD
from ecosemantic.errors import (
    Cancelled,
    Conflict,
    EcoSemanticError,
    Invalid,
    MapTooLarge,
    MethodNotFound,
    NotFound,
    NotSupported,
    OtherBuild,
    Refusal,
    Refused,
    RunOpen,
    StaleScenario,
    Unauthorised,
    Unavailable,
    UnreadableLayout,
    error_payload,
)
from ecosemantic.ports.failures import decode, encode


def defined_errors() -> set[type[EcoSemanticError]]:
    """Every typed error class `ecosemantic.errors` defines, subclasses included, and no class
    another module defines below one."""
    found: set[type[EcoSemanticError]] = set()
    pending = [EcoSemanticError]
    while pending:
        for held in pending.pop().__subclasses__():
            pending.append(held)
            if held.__module__ == "ecosemantic.errors":
                found.add(held)
    return found


def instances() -> list[EcoSemanticError]:
    """One instance of every typed error class the core defines."""
    made: list[EcoSemanticError] = [
        NotFound("no database 'nowhere'"),
        Invalid("a parameter states one of value or formula"),
        MapTooLarge('the map holds 600000 cells; ask for detail="drawing"'),
        Refused(
            [
                Refusal(
                    file="inputs.csv",
                    row=2,
                    column="amount",
                    found="n/a",
                    reason="not a number",
                )
            ]
        ),
        StaleScenario("high use", "a" * 64, "b" * 64, "the coating moved"),
        Conflict("the write is based on a state the store does not hold"),
        Cancelled("the run stopped at the last point it checked the request"),
        RunOpen(uuid.UUID(int=1), uuid.UUID(int=2), "running"),
        OtherBuild("widget", "fixture", None, "ab" * 32),
        Unavailable("the store is away", hint="start it"),
        UnreadableLayout("the layout cannot be read by this version"),
        NotSupported("no side for an 'economic' flow in 'waste'"),
        Unauthorised("the token expired", hint="sign in again"),
        MethodNotFound("fixture", "fixture > gwp", [GWP_METHOD, WATER_METHOD]),
    ]
    assert {type(error) for error in made} == defined_errors()
    return made


@pytest.mark.parametrize("error", instances(), ids=lambda error: type(error).__name__)
def test_every_typed_error_crosses_whole(error: EcoSemanticError) -> None:
    record = encode(error)
    assert isinstance(record, dict) and record["class"] == type(error).__name__
    decoded = decode(record)
    assert type(decoded) is type(error)
    assert vars(decoded) == vars(error)
    assert str(decoded) == str(error)
    assert error_payload(decoded) == error_payload(error)
