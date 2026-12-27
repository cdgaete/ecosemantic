from __future__ import annotations

import math
import uuid

import pytest

from ecosemantic.compute.charts import BarsChart, DistributionChart
from ecosemantic.compute.labels import row_key
from ecosemantic.compute.panels import (
    LARGEST,
    Body,
    DemandLine,
    Figure,
    Listed,
    PanelRow,
    case_loops,
    comparison_body,
    contribution_body,
    dropped_line,
    impact_body,
    inventory_body,
    per_line,
    warnings_of,
    with_places,
)
from ecosemantic.compute.reports import (
    Comparison,
    HydratedSource,
    HydratedTable,
    TableColumn,
    TableRow,
)
from ecosemantic.compute.results import ContributionResult, ImpactResult, PinBehind, VariantScores
from ecosemantic.compute.stages import StagePart
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import (
    BackgroundRef,
    Database,
    ElementaryFlowRef,
    ForegroundRef,
    LinkedProcessRef,
)
from ecosemantic.ports.types import (
    AvoidedPart,
    CompartmentName,
    Cut,
    Decomposition,
    Drawn,
    DrawnCount,
    FlowHotspot,
    FlowType,
    Histogram,
    Hotspot,
    InventoryRow,
    LinkedLoop,
    MonteCarloCategory,
    MonteCarloResult,
    MonteCarloSummary,
    Score,
    TreeNode,
)


def test_largest_is_five() -> None:
    assert LARGEST == 5


def test_per_line_names_one_item_in_each_language() -> None:
    line = DemandLine(amount=1.0, unit="kilogram", product="Copper cathode", treated=False)
    assert per_line([line], "en") == "per 1 kilogram Copper cathode"
    assert per_line([line], "es") == "por 1 kilogram Copper cathode"


def test_per_line_refuses_a_demand_of_no_item() -> None:
    with pytest.raises(Invalid, match="a demand names nothing to state a result per"):
        per_line([], "en")


def test_per_line_marks_a_treated_item() -> None:
    line = DemandLine(amount=1.0, unit="kilogram", product="Copper cathode", treated=True)
    assert per_line([line], "en") == "per 1 kilogram Copper cathode treated"
    assert per_line([line], "es") == "por 1 kilogram Copper cathode tratado"


def test_per_line_joins_two_items_with_and() -> None:
    lines = [
        DemandLine(amount=1.0, unit="kilogram", product="Copper cathode", treated=False),
        DemandLine(amount=2.0, unit="kilogram", product="Zinc", treated=False),
    ]
    assert per_line(lines, "en") == "per 1 kilogram Copper cathode and 2 kilogram Zinc"
    assert per_line(lines, "es") == "por 1 kilogram Copper cathode y 2 kilogram Zinc"


def test_per_line_names_the_first_two_of_four_and_counts_the_rest() -> None:
    lines = [
        DemandLine(amount=1.0, unit="kilogram", product="Copper cathode", treated=False),
        DemandLine(amount=2.0, unit="kilogram", product="Zinc", treated=False),
        DemandLine(amount=3.0, unit="kilogram", product="Steel", treated=False),
        DemandLine(amount=4.0, unit="kilogram", product="Glass", treated=False),
    ]
    assert per_line(lines, "en") == "per 1 kilogram Copper cathode, 2 kilogram Zinc and 2 more"
    assert per_line(lines, "es") == "por 1 kilogram Copper cathode, 2 kilogram Zinc y 2 más"


def test_per_line_prints_a_large_amount_at_three_figures() -> None:
    line = DemandLine(amount=1234.5, unit="kilogram", product="Copper cathode", treated=False)
    assert per_line([line], "en") == "per 1230 kilogram Copper cathode"
    assert per_line([line], "es") == "por 1230 kilogram Copper cathode"


def test_per_line_prints_a_tiny_amount_in_scientific_notation() -> None:
    line = DemandLine(amount=0.00012, unit="kilogram", product="Copper cathode", treated=False)
    assert per_line([line], "en") == "per 1.20\u202f×\u202f10⁻⁴ kilogram Copper cathode"
    assert per_line([line], "es") == "por 1,20\u202f×\u202f10⁻⁴ kilogram Copper cathode"


def test_warnings_of_states_each_warning_in_order_in_each_language() -> None:
    loops = [["A", "B"]]
    linked = [
        LinkedLoop(product_system_id=uuid.UUID(int=1), at_hash="linked-hash", codes=["C", "D"])
    ]
    inside = ["Steel"]
    behind = [PinBehind(product_system_id=uuid.UUID(int=2), name="Copper", at_hash="old")]
    assert warnings_of(loops, linked, inside, behind, "en") == [
        "The loop through A, B holds a credit; whether it delivers what it makes is not checked.",
        "In a linked product system, the loop through C, D holds a credit; whether it delivers "
        "what it makes is not checked.",
        "Steel already credits what it recovers: beside an avoided product of the same process "
        "the credit may be counted twice.",
        "Copper changed after this product system linked it: this result counts the state it "
        "was linked at.",
    ]
    assert warnings_of(loops, linked, inside, behind, "es") == [
        "El ciclo que pasa por A, B contiene un crédito; no se comprueba si entrega lo que "
        "produce.",
        "En un sistema de producto enlazado, el ciclo que pasa por C, D contiene un crédito; no "
        "se comprueba si entrega lo que produce.",
        "Steel ya acredita lo que recupera: junto a un producto evitado del mismo proceso, el "
        "crédito puede contarse dos veces.",
        "Copper cambió después de que este sistema de producto lo enlazara: este resultado cuenta "
        "el estado en que se enlazó.",
    ]


def test_warnings_of_says_an_equal_sentence_once() -> None:
    linked = [
        LinkedLoop(product_system_id=uuid.UUID(int=1), at_hash="a", codes=["A", "B"]),
        LinkedLoop(product_system_id=uuid.UUID(int=2), at_hash="b", codes=["A", "B"]),
    ]
    behind = [
        PinBehind(product_system_id=uuid.UUID(int=1), name="Copper", at_hash="a"),
        PinBehind(product_system_id=uuid.UUID(int=2), name="Copper", at_hash="b"),
    ]
    assert warnings_of([["A", "B"], ["A", "B"]], linked, ["Steel", "Steel"], behind, "en") == [
        "The loop through A, B holds a credit; whether it delivers what it makes is not checked.",
        "In a linked product system, the loop through A, B holds a credit; whether it delivers "
        "what it makes is not checked.",
        "Steel already credits what it recovers: beside an avoided product of the same process "
        "the credit may be counted twice.",
        "Copper changed after this product system linked it: this result counts the state it "
        "was linked at.",
    ]


def test_warnings_of_says_nothing_over_nothing() -> None:
    assert warnings_of([], [], [], [], "en") == []
    assert warnings_of([], [], [], [], "es") == []


def test_case_loops_words_a_loop_inside_a_case_in_each_language() -> None:
    assert case_loops("Caso A", [["A", "B"]], "en") == [
        "In Caso A, the loop through A, B holds a credit; whether it delivers what it makes is "
        "not checked."
    ]
    assert case_loops("Caso A", [["A", "B"]], "es") == [
        "En Caso A, el ciclo que pasa por A, B contiene un crédito; no se comprueba si entrega "
        "lo que produce."
    ]


def test_dropped_line_counts_the_dropped_and_the_taken_draws() -> None:
    result = MonteCarloResult.model_construct(n=98, dropped_draws=[1, 5])
    assert dropped_line(result, "en") == (
        "2 of 100 draws were dropped: in each, a process or a loop made no more than it used."
    )
    assert dropped_line(result, "es") == (
        "Se descartaron 2 de 100 sorteos: en cada uno, un proceso o un ciclo produjo no más de "
        "lo que usó."
    )


def test_dropped_line_says_nothing_where_no_draw_was_dropped() -> None:
    result = MonteCarloResult.model_construct(n=100, dropped_draws=[])
    assert dropped_line(result, "en") is None
    assert dropped_line(result, "es") is None


FAMILY = "EF v3.1"
GWP = Method.of(
    (FIXTURE_DATABASE.name, FAMILY, "climate change", "global warming potential (GWP100)"),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)
WATER = Method.of(
    (FIXTURE_DATABASE.name, FAMILY, "water use", "deprivation"),
    "m3",
    direction=None,
    caveat=None,
)
SCARCITY = Method.of(
    (FIXTURE_DATABASE.name, FAMILY, "water use", "scarcity"),
    "m3",
    direction=None,
    caveat=None,
)
IPCC_CLIMATE = Method.of(
    (FIXTURE_DATABASE.name, "IPCC 2021", "climate change", "global warming potential (GWP100)"),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)
GWP_LABEL = "Climate change, GWP100"
WATER_LABEL = "EF v3.1 > water use > deprivation"
SCARCITY_LABEL = "EF v3.1 > water use > scarcity"
CAVEAT = "uptake of CO2 scores as warming"
GWP_CAVEAT = Method.of(
    (FIXTURE_DATABASE.name, FAMILY, "climate change", "global warming potential (GWP100)"),
    "kg CO2-Eq",
    direction=None,
    caveat=CAVEAT,
)
WATER_CAVEAT = Method.of(
    (FIXTURE_DATABASE.name, FAMILY, "water use", "deprivation"),
    "m3",
    direction=None,
    caveat="water use depends on region",
)
REMOVALS = Method.of(
    (FIXTURE_DATABASE.name, FAMILY, "biogenic removals", "removal"),
    "kg CO2-Eq",
    direction="input",
    caveat=None,
)


def score(method: Method, value: float) -> Score:
    return Score(value=value, unit=method.unit, method_id=method.id)


def impact(
    methods: list[Method],
    scores: list[Score],
    *,
    variants: list[VariantScores] | None = None,
    uncertainty: MonteCarloResult | None = None,
    credit_loops: list[list[str]] | None = None,
    linked_credit_loops: list[LinkedLoop] | None = None,
    credit_inside: list[str] | None = None,
    links_behind: list[PinBehind] | None = None,
) -> ImpactResult:
    return ImpactResult(
        product_system="Copper",
        database=FIXTURE_DATABASE,
        methods=methods,
        scores=scores,
        demand=[],
        credit_loops=[] if credit_loops is None else credit_loops,
        linked_credit_loops=[] if linked_credit_loops is None else linked_credit_loops,
        credit_inside=[] if credit_inside is None else credit_inside,
        links_behind=[] if links_behind is None else links_behind,
        variants=[] if variants is None else variants,
        uncertainty=uncertainty,
    )


def run(
    categories: list[MonteCarloCategory],
    *,
    dropped_draws: list[int] | None = None,
    n: int = 100,
) -> MonteCarloResult:
    return MonteCarloResult(
        database=FIXTURE_DATABASE,
        n=n,
        stopped="fixed",
        gating_method=None,
        constant=[],
        indistinguishable_from_zero=[],
        scope="full",
        drawn=Drawn(
            parameters=DrawnCount(there=0, carried=0, drawn=0),
            foreground=DrawnCount(there=1, carried=1, drawn=1),
            background=DrawnCount(there=0, carried=0, drawn=0),
        ),
        credit_loops=[],
        dropped_draws=[] if dropped_draws is None else dropped_draws,
        dropped_loops=[],
        dropped_background=[],
        categories=categories,
    )


def category(
    method: Method,
    *,
    n: int = 100,
    median: float = 4.0,
    percentiles: tuple[float, float] = (2.0, 6.0),
    samples: list[float] | None = None,
    histogram: Histogram | None = None,
    median_ci95: tuple[float, float] | None = None,
) -> MonteCarloCategory:
    return MonteCarloCategory(
        method_id=method.id,
        summary=MonteCarloSummary(
            n=n,
            mean=median,
            median=median,
            median_ci95=median_ci95,
            percentiles=percentiles,
            rel_se=0.1,
        ),
        samples=samples,
        histogram=histogram,
    )


def variant(name: str, method: Method, value: float, base: float) -> VariantScores:
    return VariantScores(
        name=name,
        scores=[score(method, value)],
        deltas=[value - base],
        total_deltas=[],
        credit_loops=[],
    )


def finite(value: object) -> None:
    if isinstance(value, dict):
        for item in value.values():
            finite(item)
    elif isinstance(value, list | tuple):
        for item in value:
            finite(item)
    elif isinstance(value, float):
        assert math.isfinite(value)


def assert_charts_finite(body: Body) -> None:
    finite([chart.model_dump() for chart in body.charts])


ENGLISH_MARKERS = (
    "Base case",
    "against the base case",
    " draws lie between",
    " draws give the same result",
    "The loop through",
    "In a linked product system",
    "already credits what it recovers",
    "changed after this product system linked it",
    "were dropped",
    "Frequency per interval",
    "of the results lie below",
    "By process",
    "By life-cycle stage",
    "By elementary flow",
    "Along the supply chain",
    "Without avoided products",
    "The tree goes deeper than the levels shown.",
    "The rest is ",
    " of burdens and ",
    " of credits.",
    "taken by ",
    "Comparison of ",
    "against ",
    " is not calculated: ",
    " holds no figure for ",
    "Every elementary flow",
    "Inputs",
    "Outputs",
    "named ",
    "by compartment, then name",
    "largest amounts first",
    "more on the next page",
    "No flow matches.",
    "The inventory holds no flow.",
)


def strings(value: object) -> list[str]:
    if isinstance(value, dict):
        return [text for item in value.values() for text in strings(item)]
    if isinstance(value, list | tuple):
        return [text for item in value for text in strings(item)]
    if isinstance(value, str):
        return [value]
    return []


def assert_no_english(body: Body) -> None:
    for text in strings(body.model_dump()):
        for marker in ENGLISH_MARKERS:
            assert marker not in text, text


def test_impact_body_prints_the_headline_and_its_facts() -> None:
    per = "per 1 kilogram Copper cathode"
    body = impact_body(
        "Copper cathode",
        per,
        impact([GWP], [score(GWP, 4.4998)]),
        "en",
    )
    assert body.title == "Copper cathode"
    assert body.headline == Figure(printed="4.50", unit="kg CO2-Eq")
    assert body.rows_heading == ""
    assert body.facts == [
        per,
        "Base case",
        "Method: EF v3.1 Climate change, GWP100",
        f"Database: {FIXTURE_DATABASE.name}",
    ]
    assert body.warnings == []
    assert body.charts == []
    assert body.rows == []
    assert body.notes == []
    assert body.words.table == "Table"


@pytest.mark.parametrize(
    ("value", "printed"),
    [(-65.33, "\u221265.3"), (0.0, "0")],
)
def test_impact_headline_prints_a_negative_score_and_zero(value: float, printed: str) -> None:
    body = impact_body(
        "Copper",
        "per 1 kilogram Copper cathode",
        impact([GWP], [score(GWP, value)]),
        "en",
    )
    assert body.headline == Figure(printed=printed, unit="kg CO2-Eq")


def test_three_methods_make_rows_and_no_headline() -> None:
    body = impact_body(
        "Copper",
        "per 1 kilogram Copper cathode",
        impact(
            [GWP, WATER, SCARCITY],
            [score(GWP, 4.2), score(WATER, 1.0), score(SCARCITY, 2.0)],
        ),
        "en",
    )
    assert body.headline is None
    assert body.facts == [
        "per 1 kilogram Copper cathode",
        "Base case",
        f"Method: {FAMILY}",
        f"Database: {FIXTURE_DATABASE.name}",
    ]
    assert body.rows == [
        PanelRow(
            key=row_key(GWP.id),
            label=GWP_LABEL,
            under="",
            printed="4.20",
            unit="kg CO2-Eq",
            share="",
            level=0,
            separate=False,
        ),
        PanelRow(
            key=row_key(WATER.id),
            label=WATER_LABEL,
            under="",
            printed="1.00",
            unit="m3",
            share="",
            level=0,
            separate=False,
        ),
        PanelRow(
            key=row_key(SCARCITY.id),
            label=SCARCITY_LABEL,
            under="",
            printed="2.00",
            unit="m3",
            share="",
            level=0,
            separate=False,
        ),
    ]
    assert body.charts == []


def test_two_variants_and_the_base_share_one_scale() -> None:
    result = impact(
        [GWP],
        [score(GWP, 100.0)],
        variants=[
            variant("more", GWP, 127.4, 100.0),
            variant("same", GWP, 100.0, 100.0),
        ],
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.headline is None
    assert body.facts[1] == "2 cases against the base case"
    assert len(body.charts) == 1
    chart = body.charts[0]
    assert isinstance(chart, BarsChart)
    assert chart.total == ""
    assert chart.ring is None
    panel = chart.panels[0]
    assert panel.heading == "Climate change, GWP100 (kg CO2-Eq)"
    assert [bar.key for bar in panel.bars] == ["base", "more", "same"]
    assert [bar.label for bar in panel.bars] == ["Base case", "more", "same"]
    assert [bar.printed for bar in panel.bars] == ["100", "127", "100"]
    assert [bar.share for bar in panel.bars] == ["", "+27.4\u202f%", "0.0\u202f%"]
    assert_charts_finite(body)


def test_bar_keys_tell_apart_cases_whose_names_slug_alike() -> None:
    result = impact(
        [GWP],
        [score(GWP, 100.0)],
        variants=[
            variant("PPA 60%", GWP, 110.0, 100.0),
            variant("PPA 60", GWP, 120.0, 100.0),
        ],
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    panel = body.charts[0].panels[0]
    assert [bar.key for bar in panel.bars] == ["base", "ppa_60", "ppa_60_2"]
    assert [bar.label for bar in panel.bars] == ["Base case", "PPA 60%", "PPA 60"]


def test_row_keys_tell_apart_methods_whose_ids_slug_alike() -> None:
    first = Method.model_construct(
        id="m_a-b",
        tuple=("fixture", "gwp", "climate change", "GWP100"),
        spec="one",
        unit="kg CO2-Eq",
        impact_method="gwp",
        impact_category="climate change",
        indicator="GWP100",
        direction=None,
        caveat=None,
    )
    second = Method.model_construct(
        id="m_a_b",
        tuple=("fixture", "gwp", "water use", "m3"),
        spec="two",
        unit="m3",
        impact_method="gwp",
        impact_category="water use",
        indicator="m3",
        direction=None,
        caveat=None,
    )
    result = ImpactResult.model_construct(
        product_system="Copper",
        database=FIXTURE_DATABASE,
        methods=[first, second],
        scores=[
            Score(value=4.2, unit="kg CO2-Eq", method_id=first.id),
            Score(value=1.0, unit="m3", method_id=second.id),
        ],
        demand=[],
        credit_loops=[],
        linked_credit_loops=[],
        links_behind=[],
        credit_inside=[],
        variants=[],
        uncertainty=None,
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert [row.key for row in body.rows] == ["m_a_b", "m_a_b_2"]


def test_one_variant_below_a_base_below_zero_prints_its_change_in_the_unit() -> None:
    result = impact(
        [GWP],
        [score(GWP, -10.0)],
        variants=[variant("less", GWP, -5.0, -10.0)],
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.facts[1] == "1 case against the base case"
    chart = body.charts[0]
    assert isinstance(chart, BarsChart)
    panel = chart.panels[0]
    assert [bar.label for bar in panel.bars] == ["Base case", "less"]
    assert [bar.printed for bar in panel.bars] == ["\u221210.0", "\u22125.00"]
    assert [bar.share for bar in panel.bars] == ["", "+5.00 kg CO2-Eq"]
    assert [bar.credit for bar in panel.bars] == [True, True]
    assert panel.scale.zero is not None
    assert all(bar.start == panel.scale.zero and bar.end < bar.start for bar in panel.bars)
    assert_charts_finite(body)


def test_draws_by_histogram_draw_their_bins_and_note() -> None:
    histogram = Histogram(low=1.0, high=5.0, counts=[5] * 20)
    result = impact(
        [GWP],
        [score(GWP, 4.0)],
        uncertainty=run(
            [
                category(
                    GWP,
                    n=100,
                    median=4.0,
                    percentiles=(2.0, 6.0),
                    histogram=histogram,
                    median_ci95=(4.0, 4.0),
                )
            ],
            n=100,
        ),
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.headline == Figure(printed="4.00", unit="kg CO2-Eq")
    assert len(body.charts) == 1
    chart = body.charts[0]
    assert isinstance(chart, DistributionChart)
    panel = chart.panels[0]
    assert panel.heading == ""
    assert panel.note == "Frequency per interval of 0.200 kg CO2-Eq."
    assert len(panel.bins) == 20
    assert [panel.low.printed, panel.median.printed, panel.high.printed] == [
        "2.00",
        "4.00",
        "6.00",
    ]
    assert panel.reported is not None and panel.reported.printed == "4.00"
    assert body.notes == ["95\u202f% of 100 draws lie between 2.00 and 6.00 kg CO2-Eq"]
    assert_charts_finite(body)


def test_draws_by_samples_say_the_share_below_the_reported_score() -> None:
    result = impact(
        [GWP],
        [score(GWP, 3.0)],
        uncertainty=run(
            [
                category(
                    GWP,
                    n=5,
                    median=3.0,
                    percentiles=(1.0, 5.0),
                    samples=[1.0, 2.0, 3.0, 4.0, 5.0],
                )
            ],
            n=5,
        ),
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    chart = body.charts[0]
    assert isinstance(chart, DistributionChart)
    panel = chart.panels[0]
    assert panel.heading == ""
    assert panel.note == (
        "Frequency per interval of 0.2 kg CO2-Eq. 40.0\u202f% of the results lie below the "
        "reported value."
    )
    assert [panel.low.printed, panel.median.printed, panel.high.printed] == [
        "1.00",
        "3.00",
        "5.00",
    ]
    assert panel.reported is not None and panel.reported.printed == "3.00"
    assert body.notes == ["95\u202f% of 5 draws lie between 1.00 and 5.00 kg CO2-Eq"]
    assert_charts_finite(body)


def test_draws_all_equal_give_no_chart_and_the_note() -> None:
    result = impact(
        [GWP],
        [score(GWP, 2.0)],
        uncertainty=run(
            [
                category(
                    GWP,
                    n=6,
                    median=2.0,
                    percentiles=(2.0, 2.0),
                    samples=[2.0] * 6,
                    median_ci95=(2.0, 2.0),
                )
            ],
            n=6,
        ),
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.charts == []
    assert body.notes == ["All 6 draws give the same result"]
    assert body.headline == Figure(printed="2.00", unit="kg CO2-Eq")


def test_a_constant_histogram_gives_no_chart_and_the_note() -> None:
    histogram = Histogram(low=2.0, high=2.0, counts=[100] + [0] * 19)
    result = impact(
        [GWP],
        [score(GWP, 2.0)],
        uncertainty=run(
            [
                category(
                    GWP,
                    n=100,
                    median=2.0,
                    percentiles=(2.0, 2.0),
                    histogram=histogram,
                    median_ci95=(2.0, 2.0),
                )
            ]
        ),
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.charts == []
    assert body.notes == ["All 100 draws give the same result"]


def test_several_methods_with_draws_head_and_name_each_note() -> None:
    result = impact(
        [GWP, WATER],
        [score(GWP, 4.0), score(WATER, 2.0)],
        uncertainty=run(
            [
                category(
                    GWP,
                    n=100,
                    median=4.0,
                    percentiles=(2.0, 6.0),
                    histogram=Histogram(low=1.0, high=5.0, counts=[5] * 20),
                ),
                category(
                    WATER,
                    n=3,
                    median=2.0,
                    percentiles=(1.0, 3.0),
                    samples=[1.0, 2.0, 3.0],
                ),
            ]
        ),
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert len(body.charts) == 2
    first, second = body.charts
    assert isinstance(first, DistributionChart)
    assert isinstance(second, DistributionChart)
    assert first.panels[0].heading == "Climate change, GWP100 (kg CO2-Eq)"
    assert second.panels[0].heading == "Water use (m3)"
    assert body.notes == [
        "Climate change, GWP100: 95\u202f% of 100 draws lie between 2.00 and 6.00 kg CO2-Eq",
        "Water use: 95\u202f% of 3 draws lie between 1.00 and 3.00 m3",
    ]
    assert_charts_finite(body)


def test_a_variant_and_draws_draw_both_and_not_the_variant_s_draws() -> None:
    result = impact(
        [GWP],
        [score(GWP, 3.0)],
        variants=[
            VariantScores(
                name="more",
                scores=[score(GWP, 4.0)],
                deltas=[1.0],
                total_deltas=[],
                credit_loops=[],
                uncertainty=run(
                    [
                        category(
                            GWP,
                            n=3,
                            median=1.0,
                            percentiles=(1.0, 1.0),
                            samples=[1.0, 1.0, 1.0],
                        )
                    ],
                    n=3,
                ),
            )
        ],
        uncertainty=run(
            [
                category(
                    GWP,
                    n=5,
                    median=3.0,
                    percentiles=(1.0, 5.0),
                    samples=[1.0, 2.0, 3.0, 4.0, 5.0],
                )
            ],
            n=5,
        ),
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.headline is None
    assert body.facts[1] == "1 case against the base case"
    assert [type(chart) for chart in body.charts] == [BarsChart, DistributionChart]
    distribution = body.charts[1]
    assert isinstance(distribution, DistributionChart)
    assert len(distribution.panels) == 1
    assert body.notes == ["95\u202f% of 5 draws lie between 1.00 and 5.00 kg CO2-Eq"]
    assert_charts_finite(body)


def test_impact_warnings_stand_in_their_place_in_each_language() -> None:
    linked = [LinkedLoop(product_system_id=uuid.UUID(int=1), at_hash="linked", codes=["C", "D"])]
    behind = [PinBehind(product_system_id=uuid.UUID(int=2), name="Copper", at_hash="old")]
    variant_run = run([], dropped_draws=[0], n=1)
    base_run = run([], dropped_draws=[1, 5], n=98)
    variant_with_warnings = VariantScores(
        name="alt",
        scores=[score(GWP, 101.0)],
        deltas=[1.0],
        total_deltas=[],
        credit_loops=[["E", "F"]],
        uncertainty=variant_run,
    )
    result = impact(
        [GWP],
        [score(GWP, 100.0)],
        variants=[variant_with_warnings],
        uncertainty=base_run,
        credit_loops=[["A", "B"]],
        linked_credit_loops=linked,
        credit_inside=["Steel"],
        links_behind=behind,
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.warnings == [
        "The loop through A, B holds a credit; whether it delivers what it makes is not checked.",
        "In a linked product system, the loop through C, D holds a credit; whether it delivers "
        "what it makes is not checked.",
        "Steel already credits what it recovers: beside an avoided product of the same process "
        "the credit may be counted twice.",
        "Copper changed after this product system linked it: this result counts the state it "
        "was linked at.",
        "In alt, the loop through E, F holds a credit; whether it delivers what it makes is not "
        "checked.",
        "2 of 100 draws were dropped: in each, a process or a loop made no more than it used.",
        "alt: 1 of 2 draws were dropped: in each, a process or a loop made no more than it used.",
    ]
    spanish = impact_body("Copper", "por 1 kilogram Copper cathode", result, "es")
    assert spanish.warnings == [
        "El ciclo que pasa por A, B contiene un crédito; no se comprueba si entrega lo que "
        "produce.",
        "En un sistema de producto enlazado, el ciclo que pasa por C, D contiene un crédito; no "
        "se comprueba si entrega lo que produce.",
        "Steel ya acredita lo que recupera: junto a un producto evitado del mismo proceso, el "
        "crédito puede contarse dos veces.",
        "Copper cambió después de que este sistema de producto lo enlazara: este resultado cuenta "
        "el estado en que se enlazó.",
        "En alt, el ciclo que pasa por E, F contiene un crédito; no se comprueba si entrega lo "
        "que produce.",
        "Se descartaron 2 de 100 sorteos: en cada uno, un proceso o un ciclo produjo no más de lo "
        "que usó.",
        "alt: Se descartaron 1 de 2 sorteos: en cada uno, un proceso o un ciclo produjo no más de "
        "lo que usó.",
    ]


def test_impact_body_speaks_spanish_for_its_facts_and_notes() -> None:
    simple = impact_body(
        "Copper",
        "por 1 kilogram Copper cathode",
        impact([GWP], [score(GWP, 4.4998)]),
        "es",
    )
    assert simple.headline == Figure(printed="4,50", unit="kg CO2-Eq")
    assert simple.facts == [
        "por 1 kilogram Copper cathode",
        "Caso base",
        "Método: EF v3.1 Climate change, GWP100",
        f"Base de datos: {FIXTURE_DATABASE.name}",
    ]
    two = impact_body(
        "Copper",
        "por 1 kilogram Copper cathode",
        impact(
            [GWP],
            [score(GWP, 100.0)],
            variants=[
                variant("more", GWP, 127.4, 100.0),
                variant("same", GWP, 100.0, 100.0),
            ],
        ),
        "es",
    )
    assert two.facts[1] == "2 casos frente al caso base"
    bars = two.charts[0].panels[0].bars
    assert [bar.label for bar in bars] == ["Caso base", "more", "same"]
    assert [bar.share for bar in bars] == ["", "+27,4\u202f%", "0,0\u202f%"]
    samples = impact_body(
        "Copper",
        "por 1 kilogram Copper cathode",
        impact(
            [GWP],
            [score(GWP, 3.0)],
            uncertainty=run(
                [
                    category(
                        GWP,
                        n=5,
                        median=3.0,
                        percentiles=(1.0, 5.0),
                        samples=[1.0, 2.0, 3.0, 4.0, 5.0],
                    )
                ],
                n=5,
            ),
        ),
        "es",
    )
    assert samples.notes == ["El 95\u202f% de 5 sorteos está entre 1,00 y 5,00 kg CO2-Eq"]
    histogram = impact_body(
        "Copper",
        "por 1 kilogram Copper cathode",
        impact(
            [GWP],
            [score(GWP, 4.0)],
            uncertainty=run(
                [
                    category(
                        GWP,
                        n=100,
                        median=4.0,
                        percentiles=(2.0, 6.0),
                        histogram=Histogram(low=1.0, high=5.0, counts=[5] * 20),
                    )
                ]
            ),
        ),
        "es",
    )
    panel = histogram.charts[0].panels[0]
    assert panel.note == "Frecuencia por intervalo de 0,200 kg CO2-Eq."
    assert histogram.notes == ["El 95\u202f% de 100 sorteos está entre 2,00 y 6,00 kg CO2-Eq"]
    equal = impact_body(
        "Copper",
        "por 1 kilogram Copper cathode",
        impact(
            [GWP],
            [score(GWP, 2.0)],
            uncertainty=run(
                [
                    category(
                        GWP,
                        n=6,
                        median=2.0,
                        percentiles=(2.0, 2.0),
                        samples=[2.0] * 6,
                    )
                ],
                n=6,
            ),
        ),
        "es",
    )
    assert equal.notes == ["Los 6 sorteos dan el mismo resultado"]


def test_every_impact_body_in_spanish_holds_no_english_word() -> None:
    histogram = Histogram(low=1.0, high=5.0, counts=[5] * 20)
    linked = [LinkedLoop(product_system_id=uuid.UUID(int=1), at_hash="linked", codes=["C", "D"])]
    behind = [PinBehind(product_system_id=uuid.UUID(int=2), name="Copper", at_hash="old")]
    results: list[ImpactResult] = [
        impact([GWP], [score(GWP, 4.4998)]),
        impact(
            [GWP, WATER, SCARCITY],
            [score(GWP, 4.2), score(WATER, 1.0), score(SCARCITY, 2.0)],
        ),
        impact(
            [GWP],
            [score(GWP, 100.0)],
            variants=[
                variant("more", GWP, 127.4, 100.0),
                variant("same", GWP, 100.0, 100.0),
            ],
        ),
        impact(
            [GWP],
            [score(GWP, 4.0)],
            uncertainty=run(
                [
                    category(
                        GWP,
                        n=100,
                        median=4.0,
                        percentiles=(2.0, 6.0),
                        histogram=histogram,
                    )
                ]
            ),
        ),
        impact(
            [GWP],
            [score(GWP, 3.0)],
            uncertainty=run(
                [
                    category(
                        GWP,
                        n=5,
                        median=3.0,
                        percentiles=(1.0, 5.0),
                        samples=[1.0, 2.0, 3.0, 4.0, 5.0],
                    )
                ],
                n=5,
            ),
        ),
        impact(
            [GWP],
            [score(GWP, 2.0)],
            uncertainty=run(
                [
                    category(
                        GWP,
                        n=6,
                        median=2.0,
                        percentiles=(2.0, 2.0),
                        samples=[2.0] * 6,
                    )
                ],
                n=6,
            ),
        ),
        impact(
            [GWP],
            [score(GWP, 100.0)],
            variants=[variant("more", GWP, 127.4, 100.0)],
            uncertainty=run(
                [
                    category(
                        GWP,
                        n=5,
                        median=3.0,
                        percentiles=(1.0, 5.0),
                        samples=[1.0, 2.0, 3.0, 4.0, 5.0],
                    )
                ],
                n=5,
            ),
        ),
        impact(
            [GWP],
            [score(GWP, 100.0)],
            variants=[
                VariantScores(
                    name="alt",
                    scores=[score(GWP, 101.0)],
                    deltas=[1.0],
                    total_deltas=[],
                    credit_loops=[["E", "F"]],
                    uncertainty=run([], dropped_draws=[0], n=1),
                )
            ],
            uncertainty=run([], dropped_draws=[1, 5], n=98),
            credit_loops=[["A", "B"]],
            linked_credit_loops=linked,
            credit_inside=["Steel"],
            links_behind=behind,
        ),
    ]
    for result in results:
        body = impact_body("Copper", "por 1 kilogram Copper cathode", result, "es")
        assert_no_english(body)


def hotspot_of(
    index: int,
    name: str,
    value: float,
    location: str | None = None,
) -> Hotspot:
    return Hotspot(
        rank=index,
        ref=ForegroundRef(code=f"process-{index}"),
        name=name,
        location=location,
        reference_product=f"{name} product",
        score=value,
        fraction=None,
    )


def flow_of(
    index: int,
    name: str,
    value: float,
    compartment: str = "air",
    sub_compartment: str | None = None,
    flow_id: str | None = None,
) -> FlowHotspot:
    return FlowHotspot(
        rank=index,
        flow=ElementaryFlowRef(
            database="bio",
            id=f"flow-{index}" if flow_id is None else flow_id,
        ),
        name=name,
        compartment=compartment,
        sub_compartment=sub_compartment,
        amount=value,
        unit="kilogram",
        score=value,
        fraction=None,
    )


def stage_of(stage: str | None, value: float) -> StagePart:
    return StagePart(stage=stage, score=value, fraction=None, processes=[])


def avoided_of(
    index: int,
    name: str,
    value: float,
    taken_by: str,
    location: str | None = None,
) -> AvoidedPart:
    return AvoidedPart(
        taken_by=ForegroundRef(code=f"taker-{index}"),
        taken_by_name=taken_by,
        stage="End of life",
        exchange_id=uuid.UUID(int=index),
        type="product",
        ref=BackgroundRef(database=FIXTURE_DATABASE.name, id=f"avoided-{index}"),
        name=name,
        location=location,
        score=value,
        counted=False,
    )


def contribution_result(
    by: Decomposition,
    total: float,
    *,
    processes: list[Hotspot] | None = None,
    flows: list[FlowHotspot] | None = None,
    stages: list[StagePart] | None = None,
    root: TreeNode | None = None,
    truncated: bool | None = None,
    avoided_products: list[AvoidedPart] | None = None,
    without_avoided: Score | None = None,
    avoided_total: Score | None = None,
    cut: Cut | None = None,
    variant: str | None = None,
    credit_loops: list[list[str]] | None = None,
    linked_credit_loops: list[LinkedLoop] | None = None,
    credit_inside: list[str] | None = None,
) -> ContributionResult:
    return ContributionResult(
        database=FIXTURE_DATABASE,
        by=by,
        method=GWP,
        total=score(GWP, total),
        credit_loops=[] if credit_loops is None else credit_loops,
        linked_credit_loops=[] if linked_credit_loops is None else linked_credit_loops,
        credit_inside=[] if credit_inside is None else credit_inside,
        processes=processes,
        root=root,
        truncated=truncated,
        flows=flows,
        stages=stages,
        avoided_products=avoided_products,
        without_avoided=without_avoided,
        avoided_total=avoided_total,
        cut=cut,
        variant=variant,
    )


def test_twelve_processes_draw_five_bars_and_a_rest_that_sums_to_the_total() -> None:
    values = [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, -1.0, 1.5, 0.25]
    processes = [hotspot_of(i, f"Process {i}", value) for i, value in enumerate(values, 1)]
    cut = Cut(
        cutoff=0.01,
        below=2,
        below_burdens=1.0,
        below_credits=-0.5,
        unlisted=1,
        unlisted_burdens=0.75,
        unlisted_credits=-0.25,
    )
    result = contribution_result("process", 55.75, processes=processes, cut=cut)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    bars = body.charts[0].panels[0].bars
    assert [bar.label for bar in bars] == [
        "Process 1",
        "Process 2",
        "Process 3",
        "Process 4",
        "Process 5",
        "Rest",
    ]
    assert [bar.printed for bar in bars] == [
        "10.0",
        "9.00",
        "8.00",
        "7.00",
        "6.00",
        "15.8",
    ]
    scale = body.charts[0].panels[0].scale
    values = [scale.low + bar.end * (scale.high - scale.low) for bar in bars if bar.credit is False]
    assert sum(values) == 55.75
    assert [row.label for row in body.rows] == [f"Process {i}" for i in range(1, 13)]
    assert all(row.share == "" for row in body.rows)
    assert body.notes == [
        "The rest is 10 processes: 17.5 kg CO2-Eq of burdens and \u22121.75 kg CO2-Eq of credits."
    ]
    spanish = contribution_body("Copper", "por 1 kilogram Copper cathode", result, [], "es")
    assert spanish.notes == [
        "El resto son 10 procesos: 17,5 kg CO2-Eq de cargas y \u22121,75 kg CO2-Eq de créditos."
    ]


def test_seven_stages_draw_the_five_largest_in_the_life_cycle_s_order() -> None:
    names = [
        "Raw materials",
        "Manufacturing",
        "Transport",
        "Use",
        "End of life",
        "Assembly",
        "Disposal",
    ]
    values = [1.0, 10.0, 2.0, 9.0, 3.0, 8.0, 0.5]
    stages = [stage_of(name, value) for name, value in zip(names, values, strict=True)]
    result = contribution_result("stage", 33.5, stages=stages)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    panel = body.charts[0].panels[0]
    assert panel.heading == "By life-cycle stage (kg CO2-Eq, % of the total)"
    assert body.charts[0].total == ""
    assert body.words.total == "Total"
    assert body.rows_heading == "By life-cycle stage"
    assert [bar.label for bar in panel.bars] == [
        "Manufacturing",
        "Transport",
        "Use",
        "End of life",
        "Assembly",
        "Rest",
    ]
    assert [bar.printed for bar in panel.bars] == [
        "10.0",
        "2.00",
        "9.00",
        "3.00",
        "8.00",
        "1.50",
    ]
    assert panel.bars[0].share == "29.85 %"
    assert panel.bars[-1].share == "4.48 %"
    assert [row.label for row in body.rows] == names


def test_a_stage_named_by_its_module_code_is_explained_to_a_chat_s_reader() -> None:
    stages = [stage_of(name, value) for name, value in [("A1", 6.0), ("A3", 3.0), ("Mina", 1.0)]]
    result = contribution_result("stage", 10.0, stages=stages)
    explained = ["A1 · Raw materials", "A3 · Manufacturing", "Mina"]
    body = contribution_body("Box", "per 1 kilogram Box", result, [], "en")
    assert [bar.label for bar in body.charts[0].panels[0].bars] == explained
    assert [row.label for row in body.rows] == explained


def test_six_stages_with_no_cut_draw_all_six_and_no_rest() -> None:
    names = ["A", "B", "C", "D", "E", "F"]
    stages = [stage_of(name, float(index)) for index, name in enumerate(names, 1)]
    result = contribution_result("stage", 21.0, stages=stages)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    bars = body.charts[0].panels[0].bars
    assert [bar.label for bar in bars] == names
    assert [bar.printed for bar in bars] == [
        "1.00",
        "2.00",
        "3.00",
        "4.00",
        "5.00",
        "6.00",
    ]
    assert len(body.rows) == 6


def test_avoided_products_take_the_headline_below_zero_and_stand_apart_without_shares() -> None:
    names = ["Assembly", "Manufacturing", "Transport", "Use", "End of life", "Raw materials"]
    values = [40.0, 30.0, 20.0, 5.0, 3.0, 0.33]
    stages = [stage_of(name, value) for name, value in zip(names, values, strict=True)]
    avoided = [
        avoided_of(1, "Steel", -100.0, "assembly", "GLO"),
        avoided_of(2, "Natural gas", -63.66, "assembly", "RER"),
    ]
    result = contribution_result(
        "stage",
        -65.33,
        stages=stages,
        avoided_products=avoided,
        without_avoided=score(GWP, 98.33),
        avoided_total=score(GWP, -163.66),
    )
    body = contribution_body("Glulam", "per 1 kilogram Glulam", result, [], "en")
    assert body.headline == Figure(printed="\u221265.3", unit="kg CO2-Eq")
    assert body.facts == [
        "per 1 kilogram Glulam",
        "Base case",
        "Method: EF v3.1 Climate change, GWP100",
        f"Database: {FIXTURE_DATABASE.name}",
    ]
    assert body.words.total == "Without avoided products"
    chart = body.charts[0]
    assert chart.total == "98.3"
    panel = chart.panels[0]
    assert panel.heading == "By life-cycle stage (kg CO2-Eq)"
    assert [bar.label for bar in panel.bars] == names
    assert [bar.label for bar in panel.separate] == [
        "Steel [GLO], taken by assembly",
        "Natural gas [RER], taken by assembly",
    ]
    assert [bar.printed for bar in panel.separate] == ["\u2212100", "\u221263.7"]
    assert all(bar.credit for bar in panel.separate)
    assert all(bar.end < bar.start for bar in panel.separate)
    assert all(bar.share == "" for bar in panel.bars)
    assert all(bar.share == "" for bar in panel.separate)
    assert all(row.share == "" for row in body.rows)
    assert [row.label for row in body.rows] == [
        *names,
        "Steel [GLO]",
        "Natural gas [RER]",
    ]
    assert [row.under for row in body.rows] == [
        *([""] * 6),
        "taken by assembly",
        "taken by assembly",
    ]
    assert [row.separate for row in body.rows] == [*([False] * 6), True, True]
    assert [row.printed for row in body.rows[:2]] == ["40.0", "30.0"]
    assert [row.unit for row in body.rows] == ["kg CO2-Eq"] * 8
    assert [row.level for row in body.rows] == [0] * 8
    spanish = contribution_body("Glulam", "por 1 kilogram Glulam", result, [], "es")
    assert spanish.headline == Figure(printed="\u221265,3", unit="kg CO2-Eq")
    assert spanish.facts[1] == "Caso base"
    assert spanish.words.total == "Sin productos evitados"
    assert spanish.charts[0].total == "98,3"
    assert spanish.charts[0].panels[0].heading == "Por etapa del ciclo de vida (kg CO2-Eq)"
    assert spanish.rows_heading == "Por etapa del ciclo de vida"
    assert spanish.charts[0].panels[0].separate[0].label == "Steel [GLO], tomado por assembly"
    assert spanish.rows[-1].under == "tomado por assembly"


def test_a_credit_among_the_processes_withholds_every_share() -> None:
    processes = [
        hotspot_of(1, "Mine", 10.0),
        hotspot_of(2, "Mill", 3.0),
        hotspot_of(3, "Recovery", -2.0),
    ]
    result = contribution_result("process", 11.0, processes=processes)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert body.headline == Figure(printed="11.0", unit="kg CO2-Eq")
    panel = body.charts[0].panels[0]
    assert panel.heading == "By process (kg CO2-Eq)"
    assert body.rows_heading == "By process"
    assert panel.bars[2].credit is True
    assert panel.bars[2].end < panel.bars[2].start
    assert all(bar.share == "" for bar in panel.bars)
    assert all(row.share == "" for row in body.rows)


def test_contribution_warnings_name_result_lists_locations_and_a_link_behind() -> None:
    linked = [LinkedLoop(product_system_id=uuid.UUID(int=1), at_hash="linked", codes=["C", "D"])]
    behind = [PinBehind(product_system_id=uuid.UUID(int=2), name="Copper", at_hash="old")]
    result = contribution_result(
        "process",
        10.0,
        processes=[hotspot_of(1, "Mine", 10.0, "RER")],
        credit_loops=[["A", "B"]],
        linked_credit_loops=linked,
        credit_inside=["Steel"],
    )
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, behind, "en")
    assert body.rows[0].label == "Mine [RER]"
    assert body.warnings == [
        "The loop through A, B holds a credit; whether it delivers what it makes is not checked.",
        "In a linked product system, the loop through C, D holds a credit; whether it delivers "
        "what it makes is not checked.",
        "Steel already credits what it recovers: beside an avoided product of the same process "
        "the credit may be counted twice.",
        "Copper changed after this product system linked it: this result counts the state it "
        "was linked at.",
    ]


def test_a_credit_in_a_tree_withholds_every_share() -> None:
    root = TreeNode(
        name="Assembly",
        location=None,
        score=10.0,
        fraction=None,
        level=0,
        children=[TreeNode(name="Recovery", location=None, score=-2.0, fraction=None, level=1)],
    )
    result = contribution_result("path", 10.0, root=root, truncated=False)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert body.charts == []
    assert all(row.share == "" for row in body.rows)
    assert body.notes == []


def test_a_total_of_zero_withholds_every_share() -> None:
    processes = [hotspot_of(1, "Burden", 5.0), hotspot_of(2, "Credit", -5.0)]
    result = contribution_result("process", 0.0, processes=processes)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert body.headline == Figure(printed="0", unit="kg CO2-Eq")
    panel = body.charts[0].panels[0]
    assert panel.scale.zero is not None
    assert panel.bars[1].credit is True
    assert panel.bars[1].end < panel.bars[1].start
    assert all(bar.share == "" for bar in panel.bars)
    assert all(row.share == "" for row in body.rows)


def test_a_net_below_zero_prints_its_minus_and_keeps_a_zero_line() -> None:
    processes = [hotspot_of(1, "Mine", -6.0), hotspot_of(2, "Mill", -4.0)]
    result = contribution_result("process", -10.0, processes=processes)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert body.headline == Figure(printed="\u221210.0", unit="kg CO2-Eq")
    panel = body.charts[0].panels[0]
    assert panel.scale.zero is not None
    assert all(bar.credit for bar in panel.bars)
    assert all(bar.end < bar.start for bar in panel.bars)
    assert all(bar.share == "" for bar in panel.bars)
    assert all(row.share == "" for row in body.rows)


def test_one_part_alone_is_drawn_with_no_rest() -> None:
    result = contribution_result("process", 4.5, processes=[hotspot_of(1, "Only", 4.5)])
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    bars = body.charts[0].panels[0].bars
    assert [bar.label for bar in bars] == ["Only"]
    assert bars[0].share == "100.00 %"
    assert [row.label for row in body.rows] == ["Only"]
    assert body.rows[0].share == "100.00 %"


def test_a_flow_twice_in_one_compartment_with_two_sub_compartments_gives_two_labels() -> None:
    flows = [
        flow_of(1, "Carbon dioxide", 3.0, "air", "urban air", flow_id="same"),
        flow_of(2, "Carbon dioxide", 7.0, "air", "rural air", flow_id="same"),
    ]
    result = contribution_result("flow", 10.0, flows=flows)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    panel = body.charts[0].panels[0]
    assert panel.heading == "By elementary flow (kg CO2-Eq, % of the total)"
    assert body.rows_heading == "By elementary flow"
    assert [bar.label for bar in panel.bars] == [
        "Carbon dioxide (air, urban air)",
        "Carbon dioxide (air, rural air)",
    ]
    assert [row.label for row in body.rows] == [
        "Carbon dioxide (air, urban air)",
        "Carbon dioxide (air, rural air)",
    ]
    assert len({row.key for row in body.rows}) == 2
    assert [bar.share for bar in panel.bars] == ["30.00 %", "70.00 %"]


def test_a_tree_three_levels_deep_lists_each_node_with_its_level_and_a_note() -> None:
    root = TreeNode(
        name="Assembly",
        location=None,
        score=10.0,
        fraction=None,
        level=0,
        children=[
            TreeNode(
                name="Part",
                location="RER",
                score=6.0,
                fraction=None,
                level=1,
                children=[
                    TreeNode(
                        name="Steel",
                        location="GLO",
                        score=4.0,
                        fraction=None,
                        level=2,
                    )
                ],
            )
        ],
    )
    result = contribution_result("path", 10.0, root=root, truncated=True)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert body.charts == []
    assert body.rows_heading == "Along the supply chain"
    assert [row.label for row in body.rows] == ["Assembly", "Part [RER]", "Steel [GLO]"]
    assert [row.level for row in body.rows] == [0, 1, 2]
    assert [row.share for row in body.rows] == [
        "100.00 %",
        "60.00 %",
        "40.00 %",
    ]
    assert body.notes == []
    assert body.rows_line == (
        "Each row includes the rows indented under it, so the rows do not add up. "
        "The tree goes deeper than the levels shown."
    )
    spanish = contribution_body("Copper", "por 1 kilogram Copper cathode", result, [], "es")
    assert spanish.rows_heading == "A lo largo de la cadena de suministro"
    assert spanish.notes == []
    assert spanish.rows_line == (
        "Cada fila incluye las que tiene debajo con sangría, así que las filas no se suman. "
        "El árbol sigue más allá de los niveles mostrados."
    )


def test_rows_that_nest_nothing_say_nothing_of_adding_up() -> None:
    alone = TreeNode(name="Assembly", location=None, score=10.0, fraction=None, level=0)
    path = contribution_result("path", 10.0, root=alone, truncated=False)
    assert contribution_body("Copper", "per 1 kilogram Copper", path, [], "en").rows_line == ""
    staged = contribution_result("stage", 10.0, stages=[stage_of("Use", 10.0)])
    assert contribution_body("Copper", "per 1 kilogram Copper", staged, [], "en").rows_line == ""


def test_a_remainder_node_with_an_empty_location_stands_alone_and_keeps_it() -> None:
    root = TreeNode(
        name="Assembly",
        location=None,
        score=10.0,
        fraction=None,
        level=0,
        children=[TreeNode(name="remainder", location="", score=2.0, fraction=None, level=1)],
    )
    result = contribution_result("path", 10.0, root=root, truncated=False)
    body = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert [row.label for row in body.rows] == ["Assembly", "remainder"]
    assert result.root is not None
    assert result.root.children[0].location == ""


def test_a_stage_of_none_is_labelled_in_each_language() -> None:
    result = contribution_result("stage", 5.0, stages=[stage_of(None, 5.0)])
    english = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    spanish = contribution_body("Copper", "por 1 kilogram Copper cathode", result, [], "es")
    assert english.charts[0].panels[0].bars[0].label == "no stage"
    assert english.rows[0].label == "no stage"
    assert english.rows[0].share == "100.00 %"
    assert spanish.charts[0].panels[0].bars[0].label == "sin etapa"
    assert spanish.rows[0].label == "sin etapa"
    assert spanish.rows[0].share == "100,00 %"


def test_contribution_body_speaks_spanish_for_its_axes_and_notes() -> None:
    process = contribution_result(
        "process", 4.0, processes=[hotspot_of(1, "Mine", 4.0)], variant="alt"
    )
    process_body = contribution_body("Copper", "por 1 kilogram Copper cathode", process, [], "es")
    assert process_body.facts[1] == "alt"
    assert process_body.rows_heading == "Por proceso"
    assert process_body.charts[0].panels[0].heading == "Por proceso (kg CO2-Eq, % del total)"
    flow = contribution_result("flow", 4.0, flows=[flow_of(1, "Arsénico", 4.0, "water")])
    flow_body = contribution_body("Copper", "por 1 kilogram Copper cathode", flow, [], "es")
    assert flow_body.rows_heading == "Por flujo elemental"
    assert flow_body.charts[0].panels[0].heading == "Por flujo elemental (kg CO2-Eq, % del total)"
    assert flow_body.rows[0].label == "Arsénico (water)"
    root = TreeNode(name="Ensamble", location=None, score=4.0, fraction=None, level=0)
    path = contribution_result("path", 4.0, root=root, truncated=False)
    path_body = contribution_body("Copper", "por 1 kilogram Copper cathode", path, [], "es")
    assert path_body.rows_heading == "A lo largo de la cadena de suministro"
    assert path_body.notes == []
    for body in (process_body, flow_body, path_body):
        assert_no_english(body)


SOURCE_HASH = "a" * 64
OTHER_DATABASE = Database(
    name="other-db",
    elementary_flows="other-bio",
    scheme="olca",
    version="2",
    system_model="unit process",
)


def panel_source(alias: str, **fields: object) -> HydratedSource:
    held: dict[str, object] = {
        "alias": alias,
        "label": alias,
        "product_system_id": uuid.uuid5(uuid.NAMESPACE_DNS, alias),
        "content_hash": SOURCE_HASH,
        "short_hash": f"{SOURCE_HASH[:6]}\u2026{SOURCE_HASH[-4:]}",
        "variant": None,
        "quantity": 1.0,
        "role": None,
        "metadata": {},
        "name": f"{alias} system",
        "current_hash": SOURCE_HASH,
        "current": True,
        "unit": "kg",
        "reference_product": "widget",
        "database": FIXTURE_DATABASE,
        "state": "ok",
        "reason": None,
        "reported_separately": None,
        "avoided": [],
        "avoided_label": None,
        "stages_out": [],
        "counted": [],
        "counts_avoided": False,
        "separates_avoided": False,
        "decided": True,
    }
    return HydratedSource.model_validate(held | fields)


def method_column(method: Method, short: str) -> TableColumn:
    return TableColumn(key=method.id, label=short, short_label=short, unit=method.unit)


def comparison_value(
    sources: list[HydratedSource],
    columns: list[TableColumn],
    rows: list[TableRow],
    notes: list[str] | None = None,
) -> Comparison:
    table = HydratedTable(
        kind="comparison_matrix",
        id="comparison",
        title="",
        state="ok",
        columns=columns,
        rows=rows,
        notes=[] if notes is None else notes,
    )
    return Comparison(sources=sources, table=table)


def comparison_demands(
    sources: list[HydratedSource], *, treated: bool = False
) -> list[list[DemandLine]]:
    return [
        [
            DemandLine(
                amount=source.quantity,
                unit=source.unit or "",
                product=source.reference_product or "",
                treated=treated,
            )
        ]
        for source in sources
        if source.state == "ok"
    ]


def test_comparison_body_draws_three_sources_with_the_reference_second_and_a_credit() -> None:
    sources = [
        panel_source("a", label="Alpha"),
        panel_source("b", label="Beta", role="reference"),
        panel_source("c", label="Gamma"),
    ]
    columns = [method_column(GWP, GWP_LABEL), method_column(WATER, WATER_LABEL)]
    rows = [
        TableRow(key="a", label="Alpha", cells=[10.0, 1.0], printed=["10.00", "1.000"]),
        TableRow(key="b", label="Beta", cells=[8.0, 2.0], printed=["8.000", "2.000"]),
        TableRow(key="c", label="Gamma", cells=[-3.0, 3.0], printed=["\u22123.000", "3.000"]),
    ]
    value = comparison_value(sources, columns, rows)
    body = comparison_body(
        value, ["EF v3.1"], "en", warnings=[], demands=comparison_demands(sources)
    )
    assert body.title == "Comparison of 3 cases"
    assert body.headline is None
    assert body.rows == []
    assert body.rows_heading == ""
    assert body.warnings == []
    assert body.facts == [
        "against Beta",
        "per 1 kg widget",
        "Method: EF v3.1",
        f"Database: {FIXTURE_DATABASE.name}",
    ]
    assert len(body.charts) == 2
    first = body.charts[0]
    assert first.total == ""
    panel = first.panels[0]
    assert panel.heading == "Climate change, GWP100 (kg CO2-Eq)"
    assert [bar.label for bar in panel.bars] == ["Alpha", "Beta", "Gamma"]
    assert [bar.printed for bar in panel.bars] == ["10.0", "8.00", "\u22123.00"]
    assert [bar.share for bar in panel.bars] == [
        "+25.0\u202f%",
        "",
        "\u2212137.5\u202f%",
    ]
    assert [bar.credit for bar in panel.bars] == [False, False, True]
    second = body.charts[1].panels[0]
    assert second.heading == "EF v3.1 > water use > deprivation (m3)"
    assert [bar.share for bar in second.bars] == ["\u221250.0\u202f%", "", "+50.0\u202f%"]


def test_comparison_body_takes_the_first_source_where_no_role_is_stated() -> None:
    sources = [panel_source("a", label="Alpha"), panel_source("b", label="Beta")]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [
        TableRow(key="a", label="Alpha", cells=[10.0], printed=["10.00"]),
        TableRow(key="b", label="Beta", cells=[14.0], printed=["14.00"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    assert body.title == "Comparison of 2 cases"
    assert body.facts[0] == "against Alpha"
    assert [bar.share for bar in body.charts[0].panels[0].bars] == ["", "+40.0\u202f%"]


def test_comparison_body_joins_the_families_of_its_methods_in_order() -> None:
    sources = [panel_source("a"), panel_source("b")]
    columns = [
        method_column(GWP, GWP_LABEL),
        method_column(IPCC_CLIMATE, "Climate change, GWP100"),
    ]
    rows = [
        TableRow(key="a", label="a", cells=[1.0, 2.0], printed=["1.000", "2.000"]),
        TableRow(key="b", label="b", cells=[2.0, 3.0], printed=["2.000", "3.000"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1", "IPCC 2021"],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    assert body.facts[2] == "Method: EF v3.1, IPCC 2021"


def test_comparison_body_leaves_the_family_fact_out_where_it_holds_none() -> None:
    sources = [panel_source("a")]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [TableRow(key="a", label="a", cells=[1.0], printed=["1.000"])]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        [],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    assert body.facts == ["per 1 kg widget", f"Database: {FIXTURE_DATABASE.name}"]


def test_comparison_body_heads_a_column_with_no_unit_by_its_short_label_alone() -> None:
    sources = [panel_source("a"), panel_source("b")]
    columns = [TableColumn(key=GWP.id, label=GWP_LABEL, short_label="Climate change", unit=None)]
    rows = [
        TableRow(key="a", label="a", cells=[0.0], printed=["0"]),
        TableRow(key="b", label="b", cells=[2.0], printed=["2.000"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    panel = body.charts[0].panels[0]
    assert panel.heading == "Climate change"
    assert [bar.share for bar in panel.bars] == ["", "+2.00"]


def test_comparison_body_prints_a_change_in_the_column_s_unit() -> None:
    sources = [panel_source("a"), panel_source("b")]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [
        TableRow(key="a", label="a", cells=[0.0], printed=["0"]),
        TableRow(key="b", label="b", cells=[2.0], printed=["2.000"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    panel = body.charts[0].panels[0]
    assert panel.heading == "Climate change, GWP100 (kg CO2-Eq)"
    assert [bar.share for bar in panel.bars] == ["", "+2.00 kg CO2-Eq"]


def test_comparison_body_prints_no_change_where_the_base_was_not_read() -> None:
    sources = [
        panel_source(
            "a",
            label="Alpha",
            role="reference",
            state="system_missing",
            reason="the store holds no product system",
        ),
        panel_source("b", label="Beta"),
        panel_source("c", label="Gamma"),
    ]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [
        TableRow(key="a", label="Alpha", cells=[None], printed=[""]),
        TableRow(key="b", label="Beta", cells=[5.0], printed=["5.000"]),
        TableRow(key="c", label="Gamma", cells=[7.0], printed=["7.000"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    assert body.facts[0] == "per 1 kg widget"
    assert body.facts[1] == "Method: EF v3.1"
    assert body.notes == ["Alpha is not calculated: the store holds no product system"]
    bars = body.charts[0].panels[0].bars
    assert [bar.label for bar in bars] == ["Beta", "Gamma"]
    assert [bar.share for bar in bars] == ["", ""]


def test_comparison_body_notes_a_second_database_and_a_missing_figure() -> None:
    sources = [
        panel_source("a", label="Alpha"),
        panel_source("b", label="Beta", database=OTHER_DATABASE),
    ]
    columns = [method_column(GWP, GWP_LABEL), method_column(WATER, WATER_LABEL)]
    rows = [
        TableRow(key="a", label="Alpha", cells=[10.0, 2.0], printed=["10.00", "2.000"]),
        TableRow(key="b", label="Beta", cells=[None, 4.0], printed=["", "4.000"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows, notes=["A note."]),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    assert body.facts[-1] == f"Database: {FIXTURE_DATABASE.name}, other-db"
    assert body.notes == [
        "A note.",
        "Beta holds no figure for Climate change, GWP100",
    ]
    assert [bar.label for bar in body.charts[0].panels[0].bars] == ["Alpha"]
    assert [bar.label for bar in body.charts[1].panels[0].bars] == ["Alpha", "Beta"]
    assert body.charts[1].panels[0].bars[1].share == "+100.0\u202f%"


def test_comparison_body_states_what_every_read_source_is_per_only_when_alike() -> None:
    same = [panel_source("a"), panel_source("b")]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [
        TableRow(key="a", label="a", cells=[1.0], printed=["1.000"]),
        TableRow(key="b", label="b", cells=[2.0], printed=["2.000"]),
    ]
    shared = comparison_body(
        comparison_value(same, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(same),
    )
    assert shared.facts[1] == "per 1 kg widget"
    unread = [
        panel_source("a"),
        panel_source("b"),
        panel_source("c", unit="lb", state="system_missing", reason="missing"),
    ]
    with_unread = comparison_body(
        comparison_value(
            unread,
            columns,
            [
                *rows,
                TableRow(key="c", label="c", cells=[None], printed=[""]),
            ],
        ),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(unread),
    )
    assert with_unread.facts[1] == "per 1 kg widget"
    different = [panel_source("a"), panel_source("b", reference_product="other")]
    apart = comparison_body(
        comparison_value(different, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(different),
    )
    assert apart.facts == ["against a", "Method: EF v3.1", f"Database: {FIXTURE_DATABASE.name}"]
    other_unit = [panel_source("a"), panel_source("b", unit="lb")]
    apart_unit = comparison_body(
        comparison_value(other_unit, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(other_unit),
    )
    assert apart_unit.facts == [
        "against a",
        "Method: EF v3.1",
        f"Database: {FIXTURE_DATABASE.name}",
    ]
    other_amount = [panel_source("a"), panel_source("b", quantity=2.0)]
    apart_amount = comparison_body(
        comparison_value(other_amount, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(other_amount),
    )
    assert apart_amount.facts == [
        "against a",
        "Method: EF v3.1",
        f"Database: {FIXTURE_DATABASE.name}",
    ]


def inventory_row_of(
    name: str,
    amount: float,
    *,
    flow_id: str = "flow",
    compartment: CompartmentName = "air",
    sub_compartment: str | None = None,
    flow_type: FlowType = "emission",
    unit: str = "kilogram",
    source: ForegroundRef | None = None,
) -> InventoryRow:
    return InventoryRow(
        flow=ElementaryFlowRef(database="bio", id=flow_id),
        name=name,
        compartment=compartment,
        sub_compartment=sub_compartment,
        flow_type=flow_type,
        unit=unit,
        amount=amount,
        source=source,
    )


def test_inventory_body_tells_apart_two_flows_alike_but_for_the_sub_compartment() -> None:
    rows = [
        inventory_row_of(
            "Carbon dioxide, fossil",
            2.0,
            flow_id="same",
            sub_compartment="urban air",
            source=ForegroundRef(code="assembly"),
        ),
        inventory_row_of(
            "Carbon dioxide, fossil",
            1.0,
            flow_id="same",
            sub_compartment="rural air",
            source=ForegroundRef(code="assembly"),
        ),
    ]
    listed = Listed(
        order="compartment",
        side=None,
        compartment=None,
        query=None,
        variant=None,
        more=False,
    )
    body = inventory_body(
        "HDPE container",
        "per 1 kilogram HDPE container",
        FIXTURE_DATABASE.name,
        rows,
        listed,
        ["A warning."],
        "en",
    )
    assert body.headline is None
    assert body.charts == []
    assert body.rows_heading == ""
    assert body.warnings == ["A warning."]
    assert body.facts == [
        "per 1 kilogram HDPE container",
        "Base case",
        "Every elementary flow",
        "by compartment, then name",
        f"Database: {FIXTURE_DATABASE.name}",
    ]
    assert [row.label for row in body.rows] == [
        "Carbon dioxide, fossil",
        "Carbon dioxide, fossil",
    ]
    assert [row.under for row in body.rows] == [
        "air \u00b7 urban air \u00b7 assembly",
        "air \u00b7 rural air \u00b7 assembly",
    ]
    assert body.rows[0].key != body.rows[1].key
    assert [row.printed for row in body.rows] == ["2.00", "1.00"]
    assert [row.unit for row in body.rows] == ["kilogram", "kilogram"]
    assert all(row.share == "" for row in body.rows)
    assert all(row.level == 0 for row in body.rows)
    assert all(row.separate is False for row in body.rows)


def test_inventory_body_prints_a_tiny_amount_in_scientific_notation() -> None:
    rows = [inventory_row_of("Radon-222", 6.583e-19)]
    listed = Listed(
        order="amount",
        side=None,
        compartment=None,
        query=None,
        variant=None,
        more=False,
    )
    body = inventory_body(
        "HDPE container",
        "per 1 kilogram HDPE container",
        FIXTURE_DATABASE.name,
        rows,
        listed,
        [],
        "en",
    )
    assert body.rows[0].printed == "6.58\u202f\u00d7\u202f10\u207b\u00b9\u2079"
    assert body.rows[0].under == "air"
    assert body.facts[3] == "largest amounts first"
    spanish = inventory_body(
        "HDPE container",
        "por 1 kilogram HDPE container",
        FIXTURE_DATABASE.name,
        rows,
        listed,
        [],
        "es",
    )
    assert spanish.rows[0].printed == "6,58\u202f\u00d7\u202f10\u207b\u00b9\u2079"


def test_inventory_body_names_each_way_the_list_is_narrowed_alone_and_together() -> None:
    rows = [inventory_row_of("Carbon dioxide, fossil", 1.0)]
    cases = [
        (None, None, None, "Every elementary flow"),
        ("input", None, None, "Inputs"),
        ("output", None, None, "Outputs"),
        (None, "air", None, "air"),
        (None, None, "carbon", "named carbon"),
        ("input", "air", "carbon", "Inputs, air, named carbon"),
    ]
    for side, compartment, query, expected in cases:
        listed = Listed(
            order="compartment",
            side=side,
            compartment=compartment,
            query=query,
            variant=None,
            more=False,
        )
        body = inventory_body(
            "Container", "per 1 kilogram Container", FIXTURE_DATABASE.name, rows, listed, [], "en"
        )
        assert body.facts[2] == expected
    narrowed = Listed(
        order="amount",
        side=None,
        compartment=None,
        query=None,
        variant="alt",
        more=True,
    )
    body = inventory_body(
        "Container", "per 1 kilogram Container", FIXTURE_DATABASE.name, rows, narrowed, [], "en"
    )
    assert body.facts == [
        "per 1 kilogram Container",
        "alt",
        "Every elementary flow",
        "largest amounts first",
        "more on the next page",
        f"Database: {FIXTURE_DATABASE.name}",
    ]


def test_inventory_body_notes_an_empty_page_narrowed_and_not() -> None:
    narrowed = Listed(
        order="compartment",
        side="input",
        compartment=None,
        query=None,
        variant=None,
        more=False,
    )
    whole = Listed(
        order="compartment",
        side=None,
        compartment=None,
        query=None,
        variant=None,
        more=False,
    )
    english = inventory_body(
        "Container", "per 1 kilogram Container", FIXTURE_DATABASE.name, [], narrowed, [], "en"
    )
    assert english.notes == ["No flow matches."]
    unfiltered = inventory_body(
        "Container", "per 1 kilogram Container", FIXTURE_DATABASE.name, [], whole, [], "en"
    )
    assert unfiltered.notes == ["The inventory holds no flow."]
    spanish_narrowed = inventory_body(
        "Container", "por 1 kilogram Container", FIXTURE_DATABASE.name, [], narrowed, [], "es"
    )
    assert spanish_narrowed.notes == ["Ning\u00fan flujo coincide."]
    spanish_whole = inventory_body(
        "Container", "por 1 kilogram Container", FIXTURE_DATABASE.name, [], whole, [], "es"
    )
    assert spanish_whole.notes == ["El inventario no tiene ning\u00fan flujo."]
    assert spanish_whole.facts == [
        "por 1 kilogram Container",
        "Caso base",
        "Todos los flujos elementales",
        "por compartimento y nombre",
        f"Base de datos: {FIXTURE_DATABASE.name}",
    ]
    inputs = Listed(
        order="compartment",
        side="input",
        compartment=None,
        query=None,
        variant=None,
        more=False,
    )
    spanish_inputs = inventory_body(
        "Container", "por 1 kilogram Container", FIXTURE_DATABASE.name, [], inputs, [], "es"
    )
    assert spanish_inputs.facts[2] == "Entradas"
    assert_no_english(spanish_whole)
    assert_no_english(spanish_inputs)


def test_comparison_and_inventory_bodies_speak_spanish() -> None:
    sources = [
        panel_source(
            "a",
            label="Alfa",
            role="reference",
            state="system_missing",
            reason="no existe",
        ),
        panel_source("b", label="Beta"),
    ]
    columns = [method_column(GWP, GWP_LABEL), method_column(WATER, WATER_LABEL)]
    rows = [
        TableRow(key="a", label="Alfa", cells=[None, None], printed=["", ""]),
        TableRow(key="b", label="Beta", cells=[None, 2.0], printed=["", "2.000"]),
    ]
    comparison = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "es",
        warnings=[],
        demands=comparison_demands(sources),
    )
    assert comparison.title == "Comparaci\u00f3n de 2 casos"
    assert comparison.facts[0] == "por 1 kg widget"
    assert comparison.facts[1] == "Método: EF v3.1"
    assert comparison.notes == [
        "Alfa est\u00e1 sin calcular: no existe",
        "Beta no tiene cifra de Climate change, GWP100",
    ]
    assert len(comparison.charts) == 1
    assert comparison.charts[0].panels[0].heading == "EF v3.1 > water use > deprivation (m3)"
    assert [bar.share for bar in comparison.charts[0].panels[0].bars] == [""]
    listed = Listed(
        order="amount",
        side="output",
        compartment="air",
        query="carbon",
        variant="alt",
        more=True,
    )
    inventory = inventory_body(
        "Contenedor",
        "por 1 kilogram Contenedor",
        FIXTURE_DATABASE.name,
        [],
        listed,
        [],
        "es",
    )
    assert inventory.facts == [
        "por 1 kilogram Contenedor",
        "alt",
        "Salidas, air, con nombre carbon",
        "de mayor a menor cantidad",
        "hay m\u00e1s en la p\u00e1gina siguiente",
        f"Base de datos: {FIXTURE_DATABASE.name}",
    ]
    assert inventory.notes == ["Ning\u00fan flujo coincide."]
    assert_no_english(comparison)
    assert_no_english(inventory)


def test_a_family_row_taken_in_states_a_net_subtracts_it() -> None:
    result = impact([GWP, REMOVALS], [score(GWP, 4.2), score(REMOVALS, 0.27)])
    english = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert [row.under for row in english.rows] == ["", "taken in: a net subtracts it"]
    spanish = impact_body("Copper", "por 1 kilogram Copper cathode", result, "es")
    assert [row.under for row in spanish.rows] == ["", "lo que se absorbe: un neto lo resta"]


def test_an_impact_of_a_category_taken_in_carries_its_note_in_each_language() -> None:
    result = impact([REMOVALS], [score(REMOVALS, 0.27)])
    english = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert english.notes == ["This category counts what is taken in: a net subtracts it."]
    spanish = impact_body("Copper", "por 1 kilogram Copper cathode", result, "es")
    assert spanish.notes == ["Esta categoría cuenta lo que se absorbe: un neto lo resta."]


def test_a_contribution_by_a_category_taken_in_carries_its_note_in_each_language() -> None:
    result = contribution_result("process", 0.27, processes=[hotspot_of(1, "Mine", 0.27)])
    result = result.model_copy(update={"method": REMOVALS})
    english = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert english.notes == ["This category counts what is taken in: a net subtracts it."]
    spanish = contribution_body("Copper", "por 1 kilogram Copper cathode", result, [], "es")
    assert spanish.notes == ["Esta categoría cuenta lo que se absorbe: un neto lo resta."]


def test_a_caveat_stands_first_beside_a_loop_warning_in_each_language() -> None:
    result = impact([GWP_CAVEAT], [score(GWP_CAVEAT, 4.0)], credit_loops=[["A", "B"]])
    english = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert english.warnings == [
        CAVEAT,
        "The loop through A, B holds a credit; whether it delivers what it makes is not checked.",
    ]
    spanish = impact_body("Copper", "por 1 kilogram Copper cathode", result, "es")
    assert spanish.warnings == [
        CAVEAT,
        "El ciclo que pasa por A, B contiene un crédito; no se comprueba si entrega lo que "
        "produce.",
    ]


def test_a_contribution_caveat_stands_first_beside_a_loop_warning_in_each_language() -> None:
    result = contribution_result(
        "process", 4.0, processes=[hotspot_of(1, "Mine", 4.0)], credit_loops=[["A", "B"]]
    )
    result = result.model_copy(update={"method": GWP_CAVEAT})
    english = contribution_body("Copper", "per 1 kilogram Copper cathode", result, [], "en")
    assert english.warnings == [
        CAVEAT,
        "The loop through A, B holds a credit; whether it delivers what it makes is not checked.",
    ]
    spanish = contribution_body("Copper", "por 1 kilogram Copper cathode", result, [], "es")
    assert spanish.warnings == [
        CAVEAT,
        "El ciclo que pasa por A, B contiene un crédito; no se comprueba si entrega lo que "
        "produce.",
    ]


def test_two_methods_each_carry_their_caveat_after_their_label_in_each_language() -> None:
    result = impact([GWP_CAVEAT, WATER_CAVEAT], [score(GWP_CAVEAT, 4.0), score(WATER_CAVEAT, 1.0)])
    english = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert english.warnings == [
        f"Climate change, GWP100: {CAVEAT}",
        "Water use: water use depends on region",
    ]
    spanish = impact_body("Copper", "por 1 kilogram Copper cathode", result, "es")
    assert spanish.warnings == [
        f"Climate change, GWP100: {CAVEAT}",
        "Water use: water use depends on region",
    ]


def test_the_rest_names_elementary_flows_and_life_cycle_stages_in_each_language() -> None:
    values = [10.0, 9.0, 8.0, 7.0, 6.0, 1.0, -0.5]
    flows = [
        flow_of(index, f"Flow {index}", value, flow_id=f"flow-{index}")
        for index, value in enumerate(values, 1)
    ]
    flow = contribution_result("flow", 40.5, flows=flows)
    english_flow = contribution_body("Copper", "per 1 kilogram Copper cathode", flow, [], "en")
    assert english_flow.notes == [
        "The rest is 2 elementary flows: 1.00 kg CO2-Eq of burdens and "
        "\u22120.500 kg CO2-Eq of credits."
    ]
    spanish_flow = contribution_body("Copper", "por 1 kilogram Copper cathode", flow, [], "es")
    assert spanish_flow.notes == [
        "El resto son 2 flujos elementales: 1,00 kg CO2-Eq de cargas y "
        "\u22120,500 kg CO2-Eq de créditos."
    ]
    stages = [stage_of(f"Stage {index}", value) for index, value in enumerate(values, 1)]
    stage = contribution_result("stage", 40.5, stages=stages)
    english_stage = contribution_body("Copper", "per 1 kilogram Copper cathode", stage, [], "en")
    assert english_stage.notes == [
        "The rest is 2 life-cycle stages: 1.00 kg CO2-Eq of burdens and "
        "\u22120.500 kg CO2-Eq of credits."
    ]
    spanish_stage = contribution_body("Copper", "por 1 kilogram Copper cathode", stage, [], "es")
    assert spanish_stage.notes == [
        "El resto son 2 etapas del ciclo de vida: 1,00 kg CO2-Eq de cargas y "
        "\u22120,500 kg CO2-Eq de créditos."
    ]


def test_comparison_body_carries_the_warnings_it_is_given() -> None:
    sources = [panel_source("a", label="Alpha"), panel_source("b", label="Beta")]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [
        TableRow(key="a", label="Alpha", cells=[1.0], printed=["1.000"]),
        TableRow(key="b", label="Beta", cells=[2.0], printed=["2.000"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=["Alpha: A loop.", "Beta: A caveat."],
        demands=comparison_demands(sources),
    )
    assert body.warnings == ["Alpha: A loop.", "Beta: A caveat."]


def test_comparison_body_names_a_treated_demand_in_the_per_line_in_each_language() -> None:
    sources = [panel_source("a"), panel_source("b")]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [
        TableRow(key="a", label="a", cells=[1.0], printed=["1.000"]),
        TableRow(key="b", label="b", cells=[2.0], printed=["2.000"]),
    ]
    demands = [
        [DemandLine(amount=1.0, unit="kilogram", product="scrap", treated=True)],
        [DemandLine(amount=1.0, unit="kilogram", product="scrap", treated=True)],
    ]
    english = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=demands,
    )
    assert english.facts[1] == "per 1 kilogram scrap treated"
    spanish = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "es",
        warnings=[],
        demands=demands,
    )
    assert spanish.facts[1] == "por 1 kilogram scrap tratado"
    apart = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=[
            demands[0],
            [DemandLine(amount=1.0, unit="kilogram", product="scrap", treated=False)],
        ],
    )
    assert all(not fact.startswith("per ") for fact in apart.facts)


def test_comparison_body_omits_the_against_fact_where_the_base_holds_no_figure() -> None:
    sources = [panel_source("a", label="Alpha"), panel_source("b", label="Beta")]
    columns = [method_column(GWP, GWP_LABEL)]
    rows = [
        TableRow(key="a", label="Alpha", cells=[None], printed=[""]),
        TableRow(key="b", label="Beta", cells=[5.0], printed=["5.000"]),
    ]
    body = comparison_body(
        comparison_value(sources, columns, rows),
        ["EF v3.1"],
        "en",
        warnings=[],
        demands=comparison_demands(sources),
    )
    assert body.facts == [
        "per 1 kg widget",
        "Method: EF v3.1",
        f"Database: {FIXTURE_DATABASE.name}",
    ]
    assert body.notes == ["Alpha holds no figure for Climate change, GWP100"]
    assert [bar.share for bar in body.charts[0].panels[0].bars] == [""]


def test_a_histogram_whose_bounds_are_a_rounding_apart_gives_no_chart_and_the_note() -> None:
    histogram = Histogram(low=2.0, high=2.0 + 1e-13, counts=[100] + [0] * 19)
    result = impact(
        [GWP],
        [score(GWP, 2.0)],
        uncertainty=run(
            [
                category(
                    GWP,
                    n=100,
                    median=2.0,
                    percentiles=(2.0, 2.0),
                    histogram=histogram,
                    median_ci95=(2.0, 2.0),
                )
            ]
        ),
    )
    body = impact_body("Copper", "per 1 kilogram Copper cathode", result, "en")
    assert body.charts == []
    assert body.notes == ["All 100 draws give the same result"]


def _step(name: str, score: float, level: int, children: list[TreeNode]) -> TreeNode:
    """A node of the model's own process."""
    return TreeNode(
        ref=ForegroundRef(code=name.lower()),
        name=name,
        location=None,
        score=score,
        fraction=None,
        level=level,
        children=children,
    )


def _bought(
    name: str, score: float, level: int, children: list[TreeNode] | None = None
) -> TreeNode:
    """A node of a background process."""
    return TreeNode(
        ref=BackgroundRef(database="fixture", id=name.lower()),
        name=name,
        location="GLO",
        score=score,
        fraction=None,
        level=level,
        children=children or [],
    )


def _folded(score: float, level: int) -> TreeNode:
    """The node a tree folds the branches under its cut-off into."""
    return TreeNode(
        kind="remainder", name="remainder", location="", score=score, fraction=None, level=level
    )


def test_a_supply_chain_opens_on_what_its_steps_take_in_each_supplier_once() -> None:
    mill = _bought("Mill", 0.5, 4)
    moulding = _step(
        "Moulding", 7.0, 1, [_bought("Resin", 5.0, 2, [mill]), _bought("Power", 2.0, 2)]
    )
    root = _step("Packing", 10.0, 0, [moulding, _bought("Board", 1.0, 1), _bought("Power", 2.0, 1)])
    result = contribution_result("path", 10.0, root=root, truncated=False)
    body = contribution_body("Box", "per 1 kilogram Box", result, [], "en")
    panel = body.charts[0].panels[0]
    assert panel.heading == "Where it comes from (kg CO2-Eq, % of the total)"
    # the chain's own steps are opened, and the power of two of them is one bar
    assert [(bar.label, bar.printed, bar.share) for bar in panel.bars] == [
        ("Resin [GLO]", "5.00", "50.00 %"),
        ("Power [GLO]", "4.00", "40.00 %"),
        ("Board [GLO]", "1.00", "10.00 %"),
    ]
    assert body.rows_heading == "Along the supply chain"
    assert [row.level for row in body.rows] == [0, 1, 2, 4, 2, 1, 1]
    spanish = contribution_body("Caja", "por 1 kilogram Caja", result, [], "es")
    assert spanish.charts[0].panels[0].heading == "De dónde viene (kg CO2-Eq, % del total)"


def test_a_chain_s_folded_branches_and_smallest_suppliers_are_its_rest() -> None:
    suppliers = [_bought(f"S{n}", float(n), 1) for n in range(1, 8)]
    root = _step("Packing", 30.0, 0, [*suppliers, _folded(2.0, 1)])
    result = contribution_result("path", 30.0, root=root, truncated=True)
    bars = contribution_body("Box", "per 1 kilogram Box", result, [], "en").charts[0].panels[0].bars
    # the five largest, then 1 and 2 with the 2 the tree folds
    assert [(bar.label, bar.printed) for bar in bars] == [
        ("S7 [GLO]", "7.00"),
        ("S6 [GLO]", "6.00"),
        ("S5 [GLO]", "5.00"),
        ("S4 [GLO]", "4.00"),
        ("S3 [GLO]", "3.00"),
        ("Rest", "5.00"),
    ]


def test_a_step_the_tree_stops_at_and_a_linked_system_s_own_steps() -> None:
    linked = TreeNode(
        ref=LinkedProcessRef(product_system_id=uuid.UUID(int=7), at_hash="0" * 64, code="frame"),
        name="Frame",
        location=None,
        score=4.0,
        fraction=None,
        level=1,
        children=[_bought("Steel", 3.0, 2), _bought("Paint", 1.0, 2)],
    )
    root = _step("Assembly", 10.0, 0, [linked, _step("Casting", 6.0, 1, [])])
    result = contribution_result("path", 10.0, root=root, truncated=True)
    bars = contribution_body("Bike", "per 1 unit Bike", result, [], "en").charts[0].panels[0].bars
    assert [(bar.label, bar.printed) for bar in bars] == [
        ("Casting", "6.00"),
        ("Steel [GLO]", "3.00"),
        ("Paint [GLO]", "1.00"),
    ]


def test_a_chain_of_the_database_alone_opens_on_its_rows() -> None:
    root = _bought("Power", 4.0, 0, [_bought("Coal", 3.0, 1), _folded(1.0, 1)])
    result = contribution_result("path", 4.0, root=root, truncated=False)
    body = contribution_body("Power", "per 1 megajoule Power", result, [], "en")
    assert body.charts == []
    assert len(body.rows) == 3


def test_a_panel_says_what_its_method_and_database_are() -> None:
    root = _step("Packing", 3.0, 0, [_bought("Board", 2.0, 1), _bought("Power", 1.0, 1)])
    result = contribution_result("path", 3.0, root=root, truncated=False)
    english = contribution_body("Box", "per 1 kilogram Box", result, [], "en")
    assert english.facts == [
        "per 1 kilogram Box",
        "Base case",
        "Method: EF v3.1 Climate change, GWP100",
        "Database: fixture",
    ]
    spanish = contribution_body("Caja", "por 1 kilogram Caja", result, [], "es")
    assert spanish.facts[2:] == ["Método: EF v3.1 Climate change, GWP100", "Base de datos: fixture"]


def test_a_chart_with_shares_says_what_they_are_of() -> None:
    root = _step("Packing", 3.0, 0, [_bought("Board", 2.0, 1), _bought("Power", 1.0, 1)])
    result = contribution_result("path", 3.0, root=root, truncated=False)
    body = contribution_body("Box", "per 1 kilogram Box", result, [], "en")
    assert body.charts[0].panels[0].heading == "Where it comes from (kg CO2-Eq, % of the total)"
    # a credit withholds every share, and nothing is said of them
    root = _step("Packing", 1.0, 0, [_bought("Board", 2.0, 1), _bought("Power", -1.0, 1)])
    result = contribution_result("path", 1.0, root=root, truncated=False)
    body = contribution_body("Box", "per 1 kilogram Box", result, [], "en")
    assert [bar.share for bar in body.charts[0].panels[0].bars] == ["", ""]
    assert body.charts[0].panels[0].heading == "Where it comes from (kg CO2-Eq)"


def test_a_place_is_named_where_the_database_names_its_code() -> None:
    places = {
        "GLO": "Global",
        "US": "United States of America (the)",
        "MISO": "Midcontinent Operator",
    }
    nodes = [
        ("Board", "GLO"),
        ("Power", "US"),
        ("Power, Midcontinent Operator", "MISO"),
        ("Ore", "Nowhere"),
    ]
    children = [_bought(name, 1.0, 1).model_copy(update={"location": code}) for name, code in nodes]
    result = contribution_result("path", 4.0, root=_step("Box", 4.0, 0, children), truncated=False)
    body = contribution_body("Box", "per 1 kilogram Box", with_places(result, places), [], "en")
    assert [bar.label for bar in body.charts[0].panels[0].bars] == [
        "Board [Global]",
        "Power [United States of America]",
        # the name says the place already, and one the database does not name stays its code
        "Power, Midcontinent Operator [MISO]",
        "Ore [Nowhere]",
    ]
