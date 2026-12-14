"""A typed error crossing a process boundary whole: the class it is and the arguments it was
built with, each as its own type, so a store in another process raises what the core raised."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, ConfigDict, Field, JsonValue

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
)
from ecosemantic.model.entities import Method


def _text(value: JsonValue) -> str:
    """Text the record carries, and nothing else."""
    if not isinstance(value, str):
        raise TypeError(f"{value!r} is not the text a typed error carries")
    return value


def _optional_text(value: JsonValue) -> str | None:
    """Text the record carries, or none."""
    return None if value is None else _text(value)


def _said(error: EcoSemanticError) -> list[JsonValue]:
    """The message an error was built with, as the record keeps it."""
    return [str(error)]


def _hinted(error: EcoSemanticError) -> list[JsonValue]:
    """The message and the hint an error was built with, as the record keeps them."""
    held = cast(Unavailable | Unauthorised, error)
    return [str(held), held.hint]


def _built(cls: type[EcoSemanticError]) -> Callable[[list[JsonValue]], EcoSemanticError]:
    """The error of this class, built again from the message it was built with."""

    def build(arguments: list[JsonValue]) -> EcoSemanticError:
        return cls(_text(arguments[0]))

    return build


def _built_hinted(
    cls: type[Unavailable] | type[Unauthorised],
) -> Callable[[list[JsonValue]], EcoSemanticError]:
    """The error of this class, built again from its message and its hint."""

    def build(arguments: list[JsonValue]) -> EcoSemanticError:
        return cls(_text(arguments[0]), _optional_text(arguments[1]))

    return build


def _refusals(error: EcoSemanticError) -> list[JsonValue]:
    refused = cast(Refused, error)
    return [[refusal.model_dump(mode="json") for refusal in refused.refusals]]


def _refused(arguments: list[JsonValue]) -> EcoSemanticError:
    refusals = cast(list[JsonValue], arguments[0])
    return Refused([Refusal.model_validate(refusal) for refusal in refusals])


def _stale(error: EcoSemanticError) -> list[JsonValue]:
    stale = cast(StaleScenario, error)
    return [stale.name, stale.pinned, stale.at, stale.moved_by]


def _stale_scenario(arguments: list[JsonValue]) -> EcoSemanticError:
    return StaleScenario(
        _text(arguments[0]),
        _optional_text(arguments[1]),
        _optional_text(arguments[2]),
        _optional_text(arguments[3]),
    )


def _open_run(error: EcoSemanticError) -> list[JsonValue]:
    held = cast(RunOpen, error)
    return [str(held.run_id), str(held.product_system_id), held.status]


def _run_open(arguments: list[JsonValue]) -> EcoSemanticError:
    return RunOpen(
        uuid.UUID(_text(arguments[0])),
        uuid.UUID(_text(arguments[1])),
        _text(arguments[2]),
    )


def _other_build(error: EcoSemanticError) -> list[JsonValue]:
    held = cast(OtherBuild, error)
    return [held.product_system, held.database, held.named, held.installed]


def _other_build_of(arguments: list[JsonValue]) -> EcoSemanticError:
    return OtherBuild(
        _text(arguments[0]),
        _text(arguments[1]),
        _optional_text(arguments[2]),
        _optional_text(arguments[3]),
    )


def _suggestions(error: EcoSemanticError) -> list[JsonValue]:
    held = cast(MethodNotFound, error)
    return [
        held.database,
        held.reference,
        [method.model_dump(mode="json") for method in held.suggestions],
    ]


def _method_not_found(arguments: list[JsonValue]) -> EcoSemanticError:
    suggestions = cast(list[JsonValue], arguments[2])
    return MethodNotFound(
        _text(arguments[0]),
        _text(arguments[1]),
        [Method.model_validate(method) for method in suggestions],
    )


@dataclass(frozen=True)
class _Form:
    """One typed error's place in a record: how its arguments are read off it and how it is built
    from them again."""

    arguments: Callable[[EcoSemanticError], list[JsonValue]]
    build: Callable[[list[JsonValue]], EcoSemanticError]


_FORMS: dict[type[EcoSemanticError], _Form] = {
    NotFound: _Form(_said, _built(NotFound)),
    Invalid: _Form(_said, _built(Invalid)),
    MapTooLarge: _Form(_said, _built(MapTooLarge)),
    Refused: _Form(_refusals, _refused),
    StaleScenario: _Form(_stale, _stale_scenario),
    Conflict: _Form(_said, _built(Conflict)),
    Cancelled: _Form(_said, _built(Cancelled)),
    RunOpen: _Form(_open_run, _run_open),
    OtherBuild: _Form(_other_build, _other_build_of),
    Unavailable: _Form(_hinted, _built_hinted(Unavailable)),
    UnreadableLayout: _Form(_hinted, _built_hinted(UnreadableLayout)),
    NotSupported: _Form(_said, _built(NotSupported)),
    Unauthorised: _Form(_hinted, _built_hinted(Unauthorised)),
    MethodNotFound: _Form(_suggestions, _method_not_found),
}
_BY_NAME: dict[str, _Form] = {cls.__name__: form for cls, form in _FORMS.items()}


class _Record(BaseModel):
    """What a typed error crosses a process boundary as: the class it is and the arguments it was
    built with."""

    model_config = ConfigDict(populate_by_name=True)

    class_name: str = Field(alias="class")
    arguments: list[JsonValue]


def encode(error: EcoSemanticError) -> JsonValue:
    """A typed error as the class it is and the arguments it was built with, each as its own
    type; TypeError for a class a record does not carry."""
    form = _FORMS.get(type(error))
    if form is None:
        raise TypeError(f"{type(error).__name__} is not a typed error a record carries")
    return {"class": type(error).__name__, "arguments": form.arguments(error)}


def decode(record: JsonValue) -> EcoSemanticError:
    """The typed error a record carries, built from the class it names and its arguments."""
    held = _Record.model_validate(record)
    form = _BY_NAME.get(held.class_name)
    if form is None:
        raise TypeError(f"{held.class_name!r} is not a typed error a record carries")
    return form.build(held.arguments)
