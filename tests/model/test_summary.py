from __future__ import annotations

from ecosemantic.compute.results import ContributionResult, ImpactResult
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, DemandItem, ElementaryFlowRef, ForegroundRef
from ecosemantic.model.summary import SUMMARY_ITEMS, Summary, SummaryItem, SummaryScore, listed
from ecosemantic.ports.types import BackgroundProcess, ElementaryFlowHit, ProcessHit, Score

GWP = Method.of(
    ("fixture", "IPCC", "climate change", "GWP100"),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)
GWP_SPEC = "fixture > IPCC > climate change > GWP100"


def hit(number: int) -> ProcessHit:
    return ProcessHit(
        ref=BackgroundRef(database="fixture", id=f"p{number}"),
        name=f"process {number}",
        reference_product="product",
        treats_waste=False,
        location="CL",
        unit="kg",
        category=None,
        relevance=1.0,
    )


def test_a_process_hit_is_an_item_that_opens_it() -> None:
    assert hit(1).summary_item() == SummaryItem(
        label="process 1", detail="CL", kind="background", database="fixture", ref="p1"
    )


def test_a_process_hit_and_a_background_process_that_treat_waste_say_so() -> None:
    treating = ProcessHit(
        ref=BackgroundRef(database="fixture", id="p1"),
        name="incineration",
        reference_product="waste",
        treats_waste=True,
        location="CL",
        unit="kg",
        category=None,
        relevance=1.0,
    )
    assert treating.summary_item().detail == "CL · treats waste"
    process = BackgroundProcess(
        ref=BackgroundRef(database="fixture", id="p1"),
        name="incineration",
        reference_product="waste",
        treats_waste=True,
        location=None,
        unit="kg",
    )
    assert process.summarise().items[0].detail == "treats waste"


def test_a_flow_hit_and_a_method_are_items() -> None:
    flow = ElementaryFlowHit(
        ref=ElementaryFlowRef(database="bio", id="f1"),
        name="Carbon dioxide",
        compartment="air",
        sub_compartment=None,
        unit="kg",
        flow_type="emission",
        cas_number=None,
    )
    assert flow.summary_item() == SummaryItem(
        label="Carbon dioxide", detail="air", kind="elementary_flow", database="bio", ref="f1"
    )
    assert GWP.summary_item() == SummaryItem(label=GWP_SPEC, detail="kg CO2-Eq", ref=GWP.id)


def test_a_listing_counts_all_and_keeps_the_first_items() -> None:
    summary = listed([hit(n) for n in range(7)], more=True)
    assert summary.count == 7 and summary.more
    assert [item.ref for item in summary.items] == [f"p{n}" for n in range(SUMMARY_ITEMS)]


def test_a_listing_of_things_that_are_not_items_is_a_count() -> None:
    assert listed(["a", "b"], more=False) == Summary(count=2)


def test_a_background_process_is_one_item() -> None:
    process = BackgroundProcess(
        ref=BackgroundRef(database="fixture", id="p1"),
        name="market for electricity",
        reference_product="electricity",
        treats_waste=False,
        location="CL",
        unit="kWh",
    )
    assert process.summarise() == Summary(
        count=1,
        items=[
            SummaryItem(
                label="market for electricity",
                detail="CL",
                kind="background",
                database="fixture",
                ref="p1",
            )
        ],
    )


def test_a_result_is_its_scores() -> None:
    score = Score(value=2.5, unit="kg CO2-Eq", method_id=GWP.id)
    scored = SummaryScore(method=GWP_SPEC, value=2.5, unit="kg CO2-Eq")
    demand = [DemandItem(ref=ForegroundRef(code="bottle"), amount=2.0)]
    assert ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="bottle",
        methods=[GWP],
        scores=[score],
        demand=demand,
        credit_loops=[],
    ).summarise() == Summary(scores=[scored], demand=demand)
    assert ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=score,
        processes=[],
        credit_loops=[],
    ).summarise() == Summary(scores=[scored])
