"""The comparison of two releases: an engine's own and the newer one its bridge names."""

from __future__ import annotations

import pytest

from ecosemantic.relay.errors import RelayError
from ecosemantic.relay.versions import newer


def test_a_later_patch_is_newer() -> None:
    assert newer("0.3.2", "0.3.1") is True


def test_the_release_that_runs_is_not_newer() -> None:
    assert newer("0.3.1", "0.3.1") is False


def test_an_earlier_release_is_not_newer_though_its_patch_runs_ahead() -> None:
    assert newer("0.2.9", "0.3.1") is False


def test_the_numbers_are_compared_as_integers_and_not_as_text() -> None:
    assert newer("0.10.0", "0.9.9") is True


@pytest.mark.parametrize("version", ["0.3", "0.3.x", "0.3.1.4", "0.3.-1", ""])
def test_a_release_of_another_shape_is_refused_naming_it(version: str) -> None:
    with pytest.raises(RelayError) as refused:
        newer(version, "0.3.1")
    assert repr(version) in str(refused.value)


def test_the_release_that_runs_is_refused_naming_it_when_it_is_of_another_shape() -> None:
    with pytest.raises(RelayError) as refused:
        newer("0.3.1", "0.3")
    assert repr("0.3") in str(refused.value)
