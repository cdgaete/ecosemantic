"""Which categories count against each other: an input category whose applied factors oppose a
peer of another direction on every shared flow."""

from __future__ import annotations

from ecosemantic.compute.directions import counted_against
from ecosemantic.model.entities import Method, Side


def method(
    category: str,
    direction: Side,
    *,
    database: str = "db",
    impact_method: str = "family",
    unit: str = "kg",
) -> Method:
    """One category of this direction."""
    return Method.of(
        (database, impact_method, category, "indicator"),
        unit,
        direction=direction,
        caveat=None,
    )


def test_a_category_is_counted_against_a_peer_of_the_other_direction_whose_factors_oppose_it() -> (
    None
):
    removals = method("removals", "input")
    emissions = method("emissions", "output")
    factors = {
        removals.id: {"co2": -1.0, "ch4": -28.0},
        emissions.id: {"co2": 1.0, "ch4": 28.0},
    }
    assert counted_against(removals, factors, [emissions]) == emissions


def test_a_peer_that_shares_flows_but_does_not_oppose_it_is_not_counted_against() -> None:
    removals = method("removals", "input")
    emissions = method("emissions", "output")
    factors = {
        removals.id: {"co2": -1.0, "ch4": -28.0},
        emissions.id: {"co2": 1.0, "ch4": -28.0},
    }
    assert counted_against(removals, factors, [emissions]) is None


def test_a_peer_that_shares_no_flow_is_not_counted_against() -> None:
    removals = method("removals", "input")
    emissions = method("emissions", "output")
    factors = {
        removals.id: {"co2": -1.0},
        emissions.id: {"pm": 2.0},
    }
    assert counted_against(removals, factors, [emissions]) is None


def test_a_peer_that_opposes_one_shared_flow_and_not_another_is_not_counted_against() -> None:
    removals = method("removals", "input")
    emissions = method("emissions", "output")
    factors = {
        removals.id: {"co2": -1.0, "ch4": -28.0},
        emissions.id: {"co2": 1.0, "ch4": -28.0, "pm": 1.0},
    }
    assert counted_against(removals, factors, [emissions]) is None


def test_the_first_peer_that_opposes_is_answered() -> None:
    removals = method("removals", "input")
    same = method("same", "output")
    opposed = method("opposed", "output")
    factors = {
        removals.id: {"co2": -1.0},
        same.id: {"co2": -1.0},
        opposed.id: {"co2": 1.0},
    }
    assert counted_against(removals, factors, [same, opposed]) == opposed


def test_a_peer_of_another_database_impact_method_or_unit_is_not_a_peer() -> None:
    removals = method("removals", "input")
    peers = [
        method("emissions", "output", database="other"),
        method("emissions", "output", impact_method="other"),
        method("emissions", "output", unit="m3"),
    ]
    factors = {removals.id: {"co2": -1.0}} | {peer.id: {"co2": 1.0} for peer in peers}
    assert counted_against(removals, factors, peers) is None
