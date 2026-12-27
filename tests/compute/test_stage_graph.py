"""A model read as its life-cycle stages and the arrows between them."""

from __future__ import annotations

import uuid

import pytest

from ecosemantic.compute.labels import stage_label
from ecosemantic.compute.reports import graph_of, rows_of
from ecosemantic.compute.results import ContributionResult
from ecosemantic.compute.stage_graph import StageGraph, stage_graph
from ecosemantic.compute.stages import StagePart, StageProcess, StageSplit
from ecosemantic.compute.words import printed_share, said
from ecosemantic.conformance.calculation import GWP_METHOD
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Exchange, Process, ProductSystem
from ecosemantic.model.refs import ForegroundRef, SystemRef
from ecosemantic.model.stages import stage_chain
from ecosemantic.ports.reports import Language, ModelGraphBlock
from ecosemantic.ports.types import AvoidedPart, Score, fraction_of

COPPER_STAGES = {
    "electricity": 1.5554,
    "water": 0.0065937,
    "mine": 1.5060,
    "concentration": 0.64706,
    "transport": 0.097630,
    "smelting": 0.45748,
    "refining": 0.19650,
}
COPPER_TOTAL = sum(COPPER_STAGES.values())
OTHER_SYSTEM = uuid.uuid5(uuid.NAMESPACE_DNS, "another system")
LINKED_AT = "ab" * 32
COPPER_INPUTS: dict[str, tuple[tuple[str, float], ...]] = {
    "grid": (),
    "supply": (("grid", 1.2),),
    "desal": (),
    "makeup": (("supply", 0.02), ("desal", 0.3)),
    "mine": (("supply", 0.9),),
    "concentration": (("supply", 0.4), ("supply", 0.1), ("mine", 2.0), ("makeup", 0.5)),
    "transport": (("concentration", 1.0),),
    "smelting": (("transport", 1.0), ("supply", 0.6)),
    "refining": (("smelting", 1.0), ("supply", 0.7), ("refining", 0.01)),
}


def process(code: str, stage: str | None, inputs: tuple[tuple[str, float], ...]) -> Process:
    """One foreground process of the copper model, stating a stage and drawing these inputs."""
    exchanges = [
        Exchange(
            id=uuid.uuid4(),
            type="production",
            name=f"{code} product",
            amount=1.0,
            unit="kg",
        )
    ]
    exchanges.extend(
        Exchange(
            id=uuid.uuid4(),
            type="product",
            name=f"{provider} product",
            amount=amount,
            unit="kg",
            input=ForegroundRef(code=provider),
        )
        for provider, amount in inputs
    )
    return Process(
        id=uuid.uuid4(),
        code=code,
        name=f"{code} process",
        unit="kg",
        location="GLO",
        reference_product=f"{code} product",
        metadata={"life_cycle_stage": stage},
        exchanges=exchanges,
    )


def copper() -> ProductSystem:
    """The copper cathode model: nine processes over seven stages and fourteen input links."""
    stages = {
        "grid": "electricity",
        "supply": "electricity",
        "desal": "water",
        "makeup": "water",
        "mine": "mine",
        "concentration": "concentration",
        "transport": "transport",
        "smelting": "smelting",
        "refining": "refining",
    }
    return ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "copper"),
        name="copper cathode",
        database=FIXTURE_DATABASE,
        reference_process="refining",
        processes=[process(code, stage, COPPER_INPUTS[code]) for code, stage in stages.items()],
    )


def with_stage(system: ProductSystem, code: str, stage: str | None) -> ProductSystem:
    """The system with one process stating this stage."""
    processes = [
        one.model_copy(update={"metadata": {**one.metadata, "life_cycle_stage": stage}})
        if one.code == code
        else one
        for one in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def with_amount(
    system: ProductSystem, consumer: str, provider: str, amount: float
) -> ProductSystem:
    """The system with the amount of one process's input from another changed."""
    processes = [
        one.model_copy(
            update={
                "exchanges": [
                    exchange.model_copy(update={"amount": amount})
                    if isinstance(exchange.input, ForegroundRef) and exchange.input.code == provider
                    else exchange
                    for exchange in one.exchanges
                ]
            }
        )
        if one.code == consumer
        else one
        for one in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def with_linked_system(system: ProductSystem, consumer: str) -> ProductSystem:
    """The system with one process drawing a unit of another product system."""
    linked = Exchange(
        id=uuid.uuid4(),
        type="product",
        name="another product",
        amount=3.0,
        unit="kg",
        input=SystemRef(product_system_id=OTHER_SYSTEM, at_hash=LINKED_AT),
    )
    processes = [
        one.model_copy(update={"exchanges": [*one.exchanges, linked]})
        if one.code == consumer
        else one
        for one in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def staged(scores: dict[str | None, float] | None = None) -> ContributionResult:
    """The copper's split by stage, each stage's score and its part of the total."""
    held = COPPER_STAGES if scores is None else scores
    whole = sum(held.values())
    return ContributionResult(
        database=FIXTURE_DATABASE,
        by="stage",
        method=GWP_METHOD,
        total=Score(value=whole, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        credit_loops=[],
        stages=[
            StagePart(
                stage=stage,
                score=score,
                fraction=fraction_of(score, whole),
                processes=[
                    StageProcess(
                        ref=ForegroundRef(code=f"{stage or 'base'}-process"),
                        name=f"{stage or 'base'} process",
                        location="GLO",
                        score=score,
                        fraction=fraction_of(score, whole),
                        direct=0.0,
                        inputs=[],
                    )
                ],
            )
            for stage, score in held.items()
        ],
    )


def graph_of_result(
    system: ProductSystem,
    result: ContributionResult,
    quantity: float,
    language: Language,
    apart: list[str] | None = None,
    linked: dict[uuid.UUID, ProductSystem] | None = None,
) -> StageGraph | None:
    """The graph of this staged result with these stages reported separately."""
    assert result.stages is not None
    names = set(apart or [])
    counted = [part for part in result.stages if part.stage not in names]
    separate = [part for part in result.stages if part.stage in names]
    split = StageSplit(
        counted=counted,
        separate=separate,
        total=sum(part.score for part in counted),
        avoided=[],
        counted_avoided=[],
    )
    return stage_graph(
        system,
        {} if linked is None else linked,
        split,
        result.total.unit,
        quantity,
        language,
    )


def chain(stages: list[str]) -> ProductSystem:
    """A chain of processes, each stage drawing one unit of the stage before it."""
    codes = [f"p{index}" for index in range(len(stages))]
    processes = [
        process(code, stage, () if index == 0 else ((codes[index - 1], 1.0),))
        for index, (code, stage) in enumerate(zip(codes, stages, strict=True))
    ]
    return ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"chain {' '.join(stages)}"),
        name="chain",
        database=FIXTURE_DATABASE,
        reference_process=codes[-1],
        processes=processes,
    )


def test_the_copper_model_is_seven_stages_and_ten_arrows() -> None:
    system = copper()
    assert stage_chain(system) == [
        "electricity",
        "water",
        "mine",
        "concentration",
        "transport",
        "smelting",
        "refining",
    ]
    graph = graph_of_result(system, staged(), 1.0, "es")
    assert graph is not None
    assert [(node.key, node.label, node.named) for node in graph.nodes] == [
        ("electricity", "electricity", True),
        ("water", "water", True),
        ("mine", "mine", True),
        ("concentration", "concentration", True),
        ("transport", "transport", True),
        ("smelting", "smelting", True),
        ("refining", "refining", True),
    ]
    assert [(arrow.provider, arrow.consumer) for arrow in graph.arrows] == [
        ("electricity", "water"),
        ("electricity", "mine"),
        ("electricity", "concentration"),
        ("electricity", "smelting"),
        ("electricity", "refining"),
        ("water", "concentration"),
        ("mine", "concentration"),
        ("concentration", "transport"),
        ("transport", "smelting"),
        ("smelting", "refining"),
    ]
    assert (graph.product, graph.processes, graph.linked) == ("refining", 9, 0)
    assert graph.total == pytest.approx(COPPER_TOTAL)
    assert graph.unit == "kg CO2-Eq"


def test_each_node_prints_its_share_of_a_positive_total() -> None:
    graph = graph_of_result(copper(), staged(), 1.0, "es")
    assert graph is not None
    assert graph.shares is True
    assert [node.printed for node in graph.nodes] == [
        "34,82 %",
        "0,15 %",
        "33,72 %",
        "14,49 %",
        "2,19 %",
        "10,24 %",
        "4,40 %",
    ]
    assert graph.nodes[0].share == pytest.approx(1.5554 / COPPER_TOTAL)
    assert [node.share for node in graph.nodes if node.share is None] == []


def test_a_quantity_scales_the_scores_and_the_total_and_leaves_the_shares() -> None:
    graph = graph_of_result(copper(), staged(), 2.0, "es")
    assert graph is not None
    assert graph.total == pytest.approx(2 * COPPER_TOTAL)
    assert graph.nodes[0].score == pytest.approx(2 * 1.5554)
    assert graph.nodes[0].printed == "34,82 %"


def test_a_stage_below_zero_turns_every_node_to_its_amount() -> None:
    scores = {**COPPER_STAGES, "refining": -0.1}
    graph = graph_of_result(copper(), staged(scores), 1.0, "es")
    assert graph is not None
    assert graph.shares is False
    assert [node.share for node in graph.nodes] == [None] * 7
    assert graph.nodes[0].printed == "1,555"
    assert graph.nodes[-1].printed == "\u22120,1000"


def test_a_stage_below_zero_by_a_rounding_prints_no_share() -> None:
    scores = {**COPPER_STAGES, "refining": -1e-12 * COPPER_TOTAL}
    graph = graph_of_result(copper(), staged(scores), 1.0, "es")
    assert graph is not None
    assert graph.shares is True
    assert graph.nodes[-1].score == 0.0
    assert graph.nodes[-1].printed == "0 %"


def test_a_stage_below_zero_by_a_millionth_of_the_total_turns_every_node_to_its_amount() -> None:
    scores = {**COPPER_STAGES, "refining": -1e-6 * COPPER_TOTAL}
    graph = graph_of_result(copper(), staged(scores), 1.0, "es")
    assert graph is not None
    assert graph.shares is False
    assert graph.nodes[-1].score == pytest.approx(-1e-6 * COPPER_TOTAL)


def test_a_total_of_zero_turns_every_node_to_its_amount() -> None:
    scores = {stage: 0.0 for stage in COPPER_STAGES}
    graph = graph_of_result(copper(), staged(scores), 1.0, "es")
    assert graph is not None
    assert graph.shares is False
    assert graph.nodes[0].printed == "0"


def test_a_link_of_amount_zero_draws_no_arrow() -> None:
    system = with_amount(copper(), "smelting", "transport", 0.0)
    graph = graph_of_result(system, staged(), 1.0, "es")
    assert graph is not None
    assert ("transport", "smelting") not in [
        (arrow.provider, arrow.consumer) for arrow in graph.arrows
    ]
    assert len(graph.arrows) == 9


def test_a_linked_system_is_counted_and_is_no_node() -> None:
    system = with_linked_system(copper(), "concentration")
    graph = graph_of_result(system, staged(), 1.0, "es")
    assert graph is not None
    assert graph.linked == 1
    assert graph.processes == 9
    assert len(graph.nodes) == 7
    assert len(graph.arrows) == 10


def test_a_process_stating_no_stage_makes_the_last_node_unnamed() -> None:
    system = with_stage(copper(), "mine", None)
    scores = {stage: score for stage, score in COPPER_STAGES.items() if stage != "mine"}
    scores[None] = COPPER_STAGES["mine"]
    graph = graph_of_result(system, staged(scores), 1.0, "es")
    assert graph is not None
    assert (graph.nodes[-1].key, graph.nodes[-1].label, graph.nodes[-1].named) == (
        "no_stage",
        said("no_stage", "es"),
        False,
    )
    assert graph.nodes[-1].score == pytest.approx(1.5060)
    assert graph.nodes[-1].share == pytest.approx(1.5060 / COPPER_TOTAL)


def test_two_stages_whose_labels_slug_alike_keep_distinct_keys() -> None:
    system = with_stage(with_stage(copper(), "mine", "Mine haul"), "transport", "Mine-haul")
    renamed = {"mine": "Mine haul", "transport": "Mine-haul"}
    scores = {renamed.get(stage, stage): score for stage, score in COPPER_STAGES.items()}
    graph = graph_of_result(system, staged(scores), 1.0, "es")
    assert graph is not None
    keys = {node.label: node.key for node in graph.nodes}
    assert (keys["Mine haul"], keys["Mine-haul"]) == ("mine_haul", "mine_haul_2")
    arrows = [(arrow.provider, arrow.consumer) for arrow in graph.arrows]
    assert ("mine_haul", "concentration") in arrows
    assert ("concentration", "mine_haul_2") in arrows
    assert ("mine_haul_2", "concentration") not in arrows


def test_no_process_stating_a_stage_answers_no_graph() -> None:
    system = copper()
    for code in COPPER_INPUTS:
        system = with_stage(system, code, None)
    assert graph_of_result(system, staged({None: 1.0}), 1.0, "es") is None


def test_a_split_holding_a_stage_the_system_does_not_state_draws_no_node_for_it() -> None:
    split = staged({**COPPER_STAGES, "assembly": 1.0})
    graph = graph_of_result(copper(), split, 1.0, "es")
    assert graph is not None
    assert "assembly" not in {node.key for node in graph.nodes}


def test_a_system_that_feeds_itself_names_no_product_node() -> None:
    looped = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop"),
        name="loop",
        database=FIXTURE_DATABASE,
        processes=[
            process("first", "assembly", (("second", 1.0),)),
            process("second", "assembly", (("first", 1.0),)),
        ],
    )
    with pytest.raises(Invalid, match="the system 'loop' anchors no process stating a stage"):
        graph_of_result(looped, staged({"assembly": 1.0}), 1.0, "es")


def test_a_split_by_something_else_than_stage_is_refused() -> None:
    by_process = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP_METHOD,
        total=Score(value=COPPER_TOTAL, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        credit_loops=[],
        processes=[],
    )
    with pytest.raises(Invalid, match="the decomposition by process carries none of its rows"):
        rows_of(by_process.stages, by_process.by)


def test_a_share_of_one_hundredth_of_a_percent_prints_as_nothing() -> None:
    assert printed_share(0.00001, "es") == "< 0,01 %"
    assert printed_share(0.00001, "en") == "< 0.01 %"
    assert printed_share(0.348225, "es") == "34,82 %"
    assert printed_share(0.0014760, "es") == "0,15 %"
    assert printed_share(0.0, "es") == "0 %"
    assert printed_share(-0.0, "es") == "0 %"


def test_a_stage_reported_separately_prints_its_amount_while_the_counted_print_shares() -> None:
    system = chain(["A", "B", "D"])
    graph = graph_of_result(system, staged({"A": 3.0, "B": 1.0, "D": -2.0}), 1.0, "en", apart=["D"])
    assert graph is not None
    assert graph.shares is True and graph.total == pytest.approx(4.0)
    nodes = {node.key: node for node in graph.nodes}
    assert (nodes["a"].share, nodes["a"].printed, nodes["a"].separate) == (
        pytest.approx(0.75),
        "75.00 %",
        False,
    )
    assert (nodes["b"].share, nodes["b"].printed) == (pytest.approx(0.25), "25.00 %")
    assert (nodes["d"].label, nodes["d"].separate, nodes["d"].share) == (
        "D (reported separately)",
        True,
        None,
    )
    assert nodes["d"].printed == "\u22122.000"
    assert any("d" in (arrow.provider, arrow.consumer) for arrow in graph.arrows)


def test_a_credit_separate_withholds_no_share_from_the_counted_stages() -> None:
    system = chain(["A", "B", "D"])
    graph = graph_of_result(
        system, staged({"A": 3.0, "B": 1.0, "D": -10.0}), 1.0, "en", apart=["D"]
    )
    assert graph is not None and graph.shares is True
    nodes = {node.key: node for node in graph.nodes}
    assert nodes["a"].share == pytest.approx(0.75)
    assert nodes["d"].share is None


def test_a_list_prints_a_stage_reported_separately_of_a_shares_graph_with_its_unit() -> None:
    system = chain(["A", "B", "D"])
    graph = graph_of_result(system, staged({"A": 3.0, "B": 1.0, "D": -2.0}), 1.0, "en", apart=["D"])
    assert graph is not None and graph.shares
    nodes = {node.key: node for node in graph.nodes}
    assert (nodes["a"].listed, nodes["b"].listed) == ("75.00 %", "25.00 %")
    assert nodes["d"].printed == "\u22122.000"
    assert nodes["d"].listed == f"\u22122.000 {graph.unit}"


def test_a_list_prints_a_stage_reported_separately_of_an_amounts_graph_as_its_figure() -> None:
    system = chain(["A", "B", "D"])
    graph = graph_of_result(
        system, staged({"A": -3.0, "B": -1.0, "D": -2.0}), 1.0, "en", apart=["D"]
    )
    assert graph is not None and not graph.shares
    node = next(one for one in graph.nodes if one.key == "d")
    assert node.listed == node.printed


def test_an_empty_separate_answers_what_it_did() -> None:
    result = staged()
    plain = graph_of_result(copper(), result, 1.0, "es")
    empty = graph_of_result(copper(), result, 1.0, "es", apart=[])
    assert empty == plain
    assert plain is not None and all(not node.separate for node in plain.nodes)


def test_graph_stage_keys_stay_with_the_whole_model() -> None:
    system = chain(["Use A", "Use-A", "C4"])
    result = staged({"Use A": 1.0, "Use-A": 2.0, "C4": 3.0})
    graph = graph_of_result(system, result, 1.0, "en", apart=["Use A"])
    assert graph is not None
    nodes = {node.key: node for node in graph.nodes}
    assert (nodes["use_a"].label, nodes["use_a_2"].label, nodes["c4"].label) == (
        "Use A (reported separately)",
        "Use-A",
        "C4",
    )


def avoided_system() -> ProductSystem:
    return ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "avoided system"),
        name="avoided",
        database=FIXTURE_DATABASE,
        reference_process="a",
        processes=[process("a", "A", ()), process("d", "D", ())],
    )


def avoided_entry(code: str, stage: str, score: float = -1.0) -> AvoidedPart:
    return AvoidedPart(
        taken_by=ForegroundRef(code=code),
        taken_by_name=f"{code} process",
        stage=stage,
        exchange_id=uuid.uuid4(),
        type="product",
        ref=ForegroundRef(code=code),
        name="heat from natural gas",
        location="GLO",
        score=score,
        counted=False,
    )


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_stage_graph_follows_the_four_rows_of_reported_separately(
    language: Language,
) -> None:
    system = avoided_system()
    entries = [avoided_entry("d", "D"), avoided_entry("a", "A")]
    counted = StageSplit(
        counted=[
            StagePart(stage="A", score=3.0, fraction=None, processes=[]),
            StagePart(stage="D", score=-2.0, fraction=None, processes=[]),
        ],
        separate=[],
        total=1.0,
        avoided=entries,
        counted_avoided=[],
    )
    graph = stage_graph(system, {}, counted, "kg CO2-Eq", 1.0, language)
    assert graph is not None
    assert [node.key for node in graph.nodes] == ["d", "a"]
    assert all(not node.separate for node in graph.nodes)
    for label in ("Avoided products", "D"):
        stage = said("avoided_products", language) if label == "Avoided products" else label
        split = StageSplit(
            counted=[StagePart(stage="A", score=3.0, fraction=None, processes=[])],
            separate=[StagePart(stage=stage, score=-2.0, fraction=None, processes=[])],
            total=3.0,
            avoided=entries,
            counted_avoided=[],
        )
        graph = stage_graph(system, {}, split, "kg CO2-Eq", 1.0, language)
        assert graph is not None
        assert [node.key for node in graph.nodes] == [
            "a",
            "avoided_products" if label == "Avoided products" else "d",
        ]
        last = graph.nodes[-1]
        assert (last.separate, last.share, last.score) == (True, None, pytest.approx(-2.0))
        assert last.label == said("separate_row", language, stage=stage_label(stage, language))
        assert graph.product == "a"
        assert [(arrow.provider, arrow.consumer) for arrow in graph.arrows] == [("a", last.key)]


def test_a_stage_of_avoided_products_named_beside_another_keeps_two_nodes() -> None:
    system = avoided_system()
    entries = [avoided_entry("d", "D", -1.0), avoided_entry("a", "A", -0.5)]
    split = StageSplit(
        counted=[StagePart(stage="A", score=3.0, fraction=None, processes=[])],
        separate=[
            StagePart(stage="D", score=-1.0, fraction=None, processes=[]),
            StagePart(stage="Avoided products", score=-0.5, fraction=None, processes=[]),
        ],
        total=3.0,
        avoided=entries,
        counted_avoided=[],
    )
    graph = stage_graph(system, {}, split, "kg CO2-Eq", 1.0, "en")
    assert graph is not None
    assert [node.key for node in graph.nodes] == ["d", "a", "avoided_products"]
    assert [node.score for node in graph.nodes] == [-1.0, 3.0, -0.5]
    assert [(arrow.provider, arrow.consumer) for arrow in graph.arrows] == [
        ("d", "avoided_products"),
        ("a", "avoided_products"),
    ]


def test_a_graph_counts_the_model_s_stages_and_links_without_the_avoided_products() -> None:
    system = chain(["A", "B", "C"])
    split = StageSplit(
        counted=[
            StagePart(stage="A", score=1.0, fraction=None, processes=[]),
            StagePart(stage="B", score=1.0, fraction=None, processes=[]),
            StagePart(stage="C", score=1.0, fraction=None, processes=[]),
        ],
        separate=[StagePart(stage="D", score=-2.0, fraction=None, processes=[])],
        total=3.0,
        avoided=[avoided_entry("p2", "C", -2.0)],
        counted_avoided=[],
    )
    graph = stage_graph(system, {}, split, "kg CO2-Eq", 1.0, "en")
    assert graph is not None
    block = ModelGraphBlock(id="model", title="Model", alias="base", method_id=GWP_METHOD.id)
    held = graph_of(block, graph, split, 1.0, "en")
    assert held.counts == "3 processes · 3 stages · 2 links"


def test_a_conversion_step_of_no_stage_shows_the_stages_of_its_linked_system() -> None:
    inner = chain(["A", "B"])
    outer = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "conversion"),
        name="conversion",
        database=FIXTURE_DATABASE,
        reference_process="step",
        processes=[
            Process(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "step"),
                code="step",
                name="step",
                unit="unit",
                location="GLO",
                reference_product="step",
                exchanges=[
                    Exchange(
                        id=uuid.uuid5(uuid.NAMESPACE_DNS, "step-production"),
                        type="production",
                        name="step",
                        amount=1.0,
                        unit="unit",
                    ),
                    Exchange(
                        id=uuid.uuid5(uuid.NAMESPACE_DNS, "step-link"),
                        type="product",
                        name="pack",
                        amount=1.0,
                        unit="unit",
                        input=SystemRef(
                            product_system_id=inner.id,
                            at_hash="ab" * 32,
                        ),
                    ),
                ],
            )
        ],
    )
    split = StageSplit(
        counted=[
            StagePart(stage="A", score=3.0, fraction=None, processes=[]),
            StagePart(stage="B", score=2.0, fraction=None, processes=[]),
        ],
        separate=[],
        total=5.0,
        avoided=[],
        counted_avoided=[],
    )
    graph = stage_graph(outer, {inner.id: inner}, split, "kg CO2-Eq", 1.0, "en")
    assert graph is not None
    assert [node.key for node in graph.nodes] == ["a", "b"]
    assert graph.product == "b"
    assert (graph.processes, graph.linked) == (1, 1)
    assert [(arrow.provider, arrow.consumer) for arrow in graph.arrows] == [("a", "b")]
    assert all(node.key != "no_stage" for node in graph.nodes)


def test_a_process_of_no_stage_that_takes_a_linked_system_gives_no_arrow() -> None:
    inner = chain(["A", "B"])
    outer = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "plain-link"),
        name="plain-link",
        database=FIXTURE_DATABASE,
        reference_process="step",
        processes=[
            Process(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "plain-step"),
                code="step",
                name="step",
                unit="unit",
                location="GLO",
                reference_product="step",
                exchanges=[
                    Exchange(
                        id=uuid.uuid5(uuid.NAMESPACE_DNS, "plain-production"),
                        type="production",
                        name="step",
                        amount=1.0,
                        unit="unit",
                    ),
                    Exchange(
                        id=uuid.uuid5(uuid.NAMESPACE_DNS, "plain-link"),
                        type="product",
                        name="pack",
                        amount=1.0,
                        unit="unit",
                        input=SystemRef(
                            product_system_id=inner.id,
                            at_hash="ab" * 32,
                        ),
                    ),
                ],
            )
        ],
    )
    split = StageSplit(
        counted=[
            StagePart(stage="A", score=3.0, fraction=None, processes=[]),
            StagePart(stage="B", score=2.0, fraction=None, processes=[]),
            StagePart(stage=None, score=1.0, fraction=None, processes=[]),
        ],
        separate=[],
        total=6.0,
        avoided=[],
        counted_avoided=[],
    )
    graph = stage_graph(outer, {inner.id: inner}, split, "kg CO2-Eq", 1.0, "en")
    assert graph is not None
    assert "no_stage" in [node.key for node in graph.nodes]
    assert all(arrow.provider != "no_stage" for arrow in graph.arrows)
