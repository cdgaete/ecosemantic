from __future__ import annotations

import pytest
from pydantic import ValidationError

from ecosemantic.compute.results import ContributionResult, ImpactResult
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import DemandItem, ForegroundRef
from ecosemantic.ports.types import Cut, Score, TreeNode

GWP = Method.of(
    ("db", "IPCC", "climate change", "climate change"),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)
TOTAL = Score(value=1.0, unit="kg CO2-Eq", method_id=GWP.id)


def test_a_decomposition_carries_the_rows_its_axis_names_and_no_others() -> None:
    assert (
        ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=TOTAL,
            processes=[],
            credit_loops=[],
        ).processes
        == []
    )
    with pytest.raises(ValidationError, match="by='process' carries processes"):
        ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=TOTAL,
            credit_loops=[],
        )
    with pytest.raises(ValidationError, match="by='flow' carries flows"):
        ContributionResult(
            database=FIXTURE_DATABASE,
            by="flow",
            method=GWP,
            total=TOTAL,
            processes=[],
            credit_loops=[],
        )


def test_a_decomposition_dumps_the_rows_its_axis_names_and_no_others() -> None:
    cut = Cut(
        cutoff=0.01,
        below=0,
        below_burdens=0.0,
        below_credits=0.0,
        unlisted=0,
        unlisted_burdens=0.0,
        unlisted_credits=0.0,
    )
    by_process = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=TOTAL,
        processes=[],
        cut=cut,
        credit_loops=[],
    )
    dumped = by_process.model_dump(mode="json")
    assert {"root", "truncated", "flows", "stages"}.isdisjoint(dumped)
    assert dumped["cut"]["cutoff"] == 0.01
    assert ContributionResult.model_validate(dumped) == by_process

    root = TreeNode(name="the process", location=None, score=1.0, fraction=1.0, level=0)
    by_path = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=TOTAL,
        root=root,
        truncated=False,
        credit_loops=[],
    )
    dumped = by_path.model_dump(mode="json")
    assert {"processes", "flows", "stages", "cut"}.isdisjoint(dumped)
    assert dumped["truncated"] is False
    assert ContributionResult.model_validate(dumped) == by_path


def test_an_impact_s_summary_carries_the_demand_it_scored() -> None:
    demand = [DemandItem(ref=ForegroundRef(code="widget"), amount=10.0)]
    result = ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="widget",
        methods=[GWP],
        scores=[TOTAL],
        credit_loops=[],
        demand=demand,
    )
    assert result.demand == demand
    assert result.summarise().demand == demand


def test_a_summary_without_a_demand_carries_none() -> None:
    assert (
        ContributionResult(
            database=FIXTURE_DATABASE,
            by="process",
            method=GWP,
            total=TOTAL,
            processes=[],
            credit_loops=[],
        )
        .summarise()
        .demand
        is None
    )


@pytest.mark.parametrize(
    ("by", "rows"),
    [
        ("process", {"processes": []}),
        ("flow", {"flows": []}),
        (
            "path",
            {
                "root": TreeNode(
                    name="the process", location=None, score=1.0, fraction=1.0, level=0
                ),
                "truncated": False,
            },
        ),
    ],
)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("avoided_products", []),
        ("without_avoided", TOTAL),
        ("avoided_total", TOTAL),
    ],
)
def test_a_decomposition_other_than_a_stage_refuses_avoided_products(
    by: str, rows: dict[str, object], field: str, value: object
) -> None:
    with pytest.raises(ValidationError, match="not avoided_products"):
        ContributionResult(
            database=FIXTURE_DATABASE,
            by=by,
            method=GWP,
            total=TOTAL,
            credit_loops=[],
            **rows,
            **{field: value},
        )
