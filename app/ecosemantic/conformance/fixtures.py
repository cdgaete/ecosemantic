"""The fixtures a conformance suite and a store under it take beyond the port they check."""

from __future__ import annotations

from pathlib import Path

import pytest

from ecosemantic.conformance.background import install_fixtures
from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.conformance.systems import (
    BACKGROUNDS,
    FLOWS,
    fixture_product_system,
    fixture_system,
)
from ecosemantic.model.entities import ProductSystem
from ecosemantic.ports.types import System


@pytest.fixture
def product_system() -> ProductSystem:
    return fixture_product_system()


@pytest.fixture(name="fixture_system")
def fixture_system_fixture() -> System:
    return fixture_system()


@pytest.fixture
def resolver() -> DictResolver:
    return DictResolver(BACKGROUNDS, FLOWS)


@pytest.fixture(scope="session")
def bundle_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("data")
    install_fixtures(directory, tmp_path_factory.mktemp("sources"))
    return directory
