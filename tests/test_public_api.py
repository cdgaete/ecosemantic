from __future__ import annotations

import importlib

import pytest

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
    assert is_public("ecosemantic.mcp.context.ServerContext")
    assert not is_public("ecosemantic.backends.native.store.NativeStore")
    assert not is_public("ecosemantic.ports.posted._Cursor")
    # the stdlib module the errors package imports is no name it defines
    assert not is_public("ecosemantic.errors.uuid")
