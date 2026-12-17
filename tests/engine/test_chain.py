"""A supply is zero outside the demand's supply chain, whatever residue a solve leaves there."""

from __future__ import annotations

import uuid

import numpy as np
import pytest
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from ecosemantic.conformance.systems import fixture_system
from ecosemantic.engine import foreground as foreground_module
from ecosemantic.engine.background import Background
from ecosemantic.engine.calculation import Calculation
from ecosemantic.engine.chain import supply_chain
from ecosemantic.engine.montecarlo import MonteCarlo, Refactorised
from ecosemantic.engine.refine import refined
from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.refs import DemandItem, ForegroundRef
from tests.engine.conftest import GWP_METHOD, WIDGET

RESIDUE = 1e-30


class Residual:
    """A solver that leaves residue wherever the supply it answers is zero, as a multithreaded
    factorisation does."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.name = inner.name
        self.left = 0

    def forward(self, b: np.ndarray) -> np.ndarray:
        x = self.inner.forward(b)
        self.left += int((x == 0).sum())
        return np.where(x == 0, RESIDUE, x)


def host() -> ProductSystem:
    system = fixture_system().product_system
    assert system is not None
    return system


def test_the_chain_holds_what_the_demand_uses_at_any_depth_and_nothing_else() -> None:
    # 0 uses 1, 1 uses 2, 2 uses 1 back; 3 uses 0 and 4, and no demand asks for either
    technosphere = sp.csc_matrix(
        np.array(
            [
                [1.0, 0.0, 0.0, -2.0, 0.0],
                [-0.5, 1.0, -0.1, 0.0, 0.0],
                [0.0, -0.3, 1.0, 0.0, 0.0],
                [0.0, 0.0, 0.0, 1.0, 0.0],
                [0.0, 0.0, 0.0, -1.0, 1.0],
            ]
        )
    )
    demand = np.array([1.0, 0.0, 0.0, 0.0, 0.0])
    assert supply_chain(technosphere, demand).tolist() == [True, True, True, False, False]
    assert demand.tolist() == [1.0, 0.0, 0.0, 0.0, 0.0]
    assert not supply_chain(technosphere, np.zeros(5)).any()


def test_an_activity_whose_uses_cancel_stays_on_the_chain() -> None:
    # 0 uses 1 and 2, and 2 gives back as much of 1's product as 0 takes
    technosphere = sp.csc_matrix(np.array([[1.0, 0.0, 0.0], [-0.5, 1.0, 0.5], [-1.0, 0.0, 1.0]]))
    demand = np.array([1.0, 0.0, 0.0])
    assert np.linalg.solve(technosphere.toarray(), demand)[1] == 0.0
    assert supply_chain(technosphere, demand).tolist() == [True, True, True]


def test_a_stated_zero_is_no_use() -> None:
    technosphere = sp.csc_matrix(
        (np.array([1.0, 0.0, 1.0]), np.array([0, 1, 1]), np.array([0, 2, 3])), shape=(2, 2)
    )
    assert technosphere.nnz == 3
    assert supply_chain(technosphere, np.array([1.0, 0.0])).tolist() == [True, False]


def test_a_solve_s_supply_outside_the_chain_is_residue() -> None:
    # Off-diagonal pivots leave residue outside the chain of about a quarter of these.
    rng = np.random.default_rng(1)
    residual = 0
    for _ in range(200):
        k = int(rng.integers(4, 12))
        lower = np.tril(rng.uniform(0.01, 20, (k, k)) * (rng.random((k, k)) < 0.25), -1)
        upper = np.triu(rng.uniform(0.001, 0.01, (k, k)) * (rng.random((k, k)) < 0.02), 1)
        dense = np.diag(rng.uniform(0.5, 2, k)) - lower - upper
        demand = np.zeros(k)
        demand[int(rng.integers(0, k))] = 1.0
        powers = np.linalg.matrix_power((dense != 0).astype(float) + np.eye(k), k)
        technosphere = sp.csc_matrix(dense)
        reached = supply_chain(technosphere, demand)
        assert reached.tolist() == ((powers @ demand) != 0).tolist()
        solved = refined(spla.splu(technosphere).solve, technosphere, demand)
        residual += int((solved[~reached] != 0).any())
        assert np.abs(solved[~reached]).max(initial=0.0) <= 1e-12 * np.abs(solved).max()
    assert residual > 0


def test_a_background_the_demand_does_not_reach_is_supplied_nothing(background: Background) -> None:
    exact, residual = Calculation(background), Calculation(background)
    left = Residual(residual.solver)
    residual.solver = left
    foreground = exact.foreground(host(), {})
    expected = exact.solve(foreground, WIDGET)
    found = residual.solve(foreground, WIDGET)
    assert left.left > 0
    assert found.activity_supply.data.tolist() == expected.activity_supply.data.tolist()
    assert found.inventory.data.tolist() == expected.inventory.data.tolist()
    assert (
        residual.by_process(found, GWP_METHOD).background.data.tolist()
        == exact.by_process(expected, GWP_METHOD).background.data.tolist()
    )


@pytest.mark.parametrize("scope", ["full", "biosphere_only"])
def test_the_background_rows_counted_do_not_move_with_a_solve_s_residue(
    background: Background, scope
) -> None:
    counts = []
    for wrapped in (False, True):
        calculation = Calculation(background)
        if wrapped:
            calculation.solver = Residual(calculation.solver)
        sampler = MonteCarlo(
            calculation,
            calculation.foreground(host(), {}),
            WIDGET,
            [GWP_METHOD],
            scope=scope,
            seed=1,
            solve=Refactorised("superlu"),
        )
        counts.append(sampler.background_counted)
    assert counts[0] == counts[1]


def test_a_foreground_process_the_demand_does_not_reach_is_at_level_zero(
    background: Background, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = host()
    idle = system.process("widget").model_copy(deep=True, update={"code": "idle", "name": "idle"})
    for exchange in idle.exchanges:
        exchange.id = uuid.uuid5(exchange.id, "idle")
    system.processes.append(idle)

    def residual(solve, technosphere, demand: np.ndarray) -> np.ndarray:
        levels = refined(solve, technosphere, demand)
        return np.where(levels == 0, RESIDUE, levels)

    monkeypatch.setattr(foreground_module, "refined", residual)
    calculation = Calculation(background)
    foreground = calculation.foreground(system, {})
    demand = [DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)]
    levels = dict(
        zip(foreground.labels.tolist(), calculation.supply(foreground, demand).data, strict=True)
    )
    assert levels["idle"] == 0.0 and levels["widget"] != 0.0
