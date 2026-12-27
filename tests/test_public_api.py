from __future__ import annotations

import importlib
import inspect
import typing
from collections.abc import Iterator

import pytest
from pydantic import BaseModel

from ecosemantic.conformance.api import is_public, public_names


def holds(dotted: str) -> bool:
    """Whether the module a dotted name stands in imports and holds the name."""
    module, _, attribute = dotted.rpartition(".")
    return hasattr(importlib.import_module(module), attribute)


@pytest.mark.parametrize("name", sorted(public_names()))
def test_every_listed_name_imports(name: str) -> None:
    if name.endswith(".*"):
        assert importlib.import_module(name.removesuffix(".*")) is not None
        return
    assert holds(name), name


def test_is_public_admits_a_listed_name_a_listed_module_and_its_names_alone() -> None:
    assert is_public("ecosemantic.ports.posted")
    assert is_public("ecosemantic.ports.posted.now")
    assert is_public("ecosemantic.ports.templates.TemplatePort")
    assert is_public("ecosemantic.mcp.context.ServerContext")
    assert is_public("ecosemantic.conformance.templates.TemplatesConformance")
    assert not is_public("ecosemantic.backends.native.store.NativeStore")
    assert not is_public("ecosemantic.ports.posted._Cursor")
    # the stdlib module the errors package imports is no name it defines
    assert not is_public("ecosemantic.errors.uuid")


def _named(hint: object) -> Iterator[type]:
    """Every class of the core a type hint names, at any depth, a generic model by its origin and
    by what it is made of."""
    generic = getattr(hint, "__pydantic_generic_metadata__", None)
    if generic is not None and generic["origin"] is not None:
        yield from _named(generic["origin"])
        for inner in generic["args"]:
            yield from _named(inner)
        return
    for inner in typing.get_args(hint):
        yield from _named(inner)
    if inspect.isclass(hint) and hint.__module__.startswith("ecosemantic."):
        yield hint


def _hints(held: type) -> Iterator[object]:
    """The hints of a protocol's methods, or of a model's fields."""
    if issubclass(held, BaseModel):
        yield from (field.annotation for field in held.model_fields.values())
        return
    for name, method in vars(held).items():
        if inspect.isfunction(method) and not name.startswith("_"):
            yield from typing.get_type_hints(method).values()


def test_every_type_a_port_names_is_public_where_it_is_defined() -> None:
    ports = [
        held
        for name in public_names()
        if name.startswith("ecosemantic.ports.") and name.endswith(".*")
        for held in vars(importlib.import_module(name.removesuffix(".*"))).values()
        if inspect.isclass(held)
        and held.__module__ == name.removesuffix(".*")
        and not held.__name__.startswith("_")
        and (issubclass(held, BaseModel) or getattr(held, "_is_protocol", False))
    ]
    unlisted = {
        f"{named.__module__}.{named.__qualname__} in {held.__name__}"
        for held in ports
        for hint in _hints(held)
        for named in _named(hint)
        if not is_public(f"{named.__module__}.{named.__qualname__}")
    }
    assert ports
    assert unlisted == set()
