from __future__ import annotations

import dataclasses
import json
import math
import statistics
import uuid

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import Implementation
from pydantic import ValidationError

from ecosemantic.compute.parameters import materialize
from ecosemantic.conformance.data import (
    CODES,
    FIXTURE_BIO,
    FIXTURE_DB,
    FIXTURE_FINGERPRINT,
    FLOW_IDS,
    GWP,
    WATER,
)
from ecosemantic.mcp import calculation
from ecosemantic.mcp.calculation import (
    MAX_ITERATIONS,
    ImpactMonteCarlo,
    impact_of,
    unit_hint,
)
from ecosemantic.mcp.context import ServerContext
from ecosemantic.model.canonical import base_pin
from ecosemantic.model.entities import (
    Case,
    Exchange,
    ExchangeOverride,
    Parameter,
    Process,
    ProductSystem,
    Scenario,
    Uncertainty,
    method_id,
)
from ecosemantic.model.refs import BackgroundRef, DemandItem, ForegroundRef
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.ports.types import (
    MAX_DRAWS,
    VALUE_CHOICES,
    MonteCarloConfig,
    System,
    WeightingFactor,
    WeightingSet,
)
from tests.memory_background import MemoryInventory
from tests.registered import registered

GWP_ID = method_id(" > ".join(GWP))
WIDGET_DEMAND = [{"ref": {"kind": "foreground", "code": "widget"}, "amount": 1.0}]


@pytest.fixture(scope="module")
def server(context: ServerContext) -> FastMCP:
    return registered(context, calculation)


@pytest.fixture(scope="module")
async def widget(fixture_system_stored: ProductSystem) -> uuid.UUID:
    return fixture_system_stored.id


async def steel_parameterised(
    context: ServerContext, stored: ProductSystem, *, name: str, uncertain: bool
) -> uuid.UUID:
    """The widget with its steel input read from a parameter, drawn when `uncertain`, and a case
    that halves it."""
    system = stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, name)
    system.name = name
    steel = system.process("widget").exchanges[1]
    steel.formula = "steel_kg"
    steel.uncertainty = None
    steel.amount = 0.5
    system.parameters = [
        Parameter(
            name="steel_kg",
            value=0.5,
            uncertainty=Uncertainty(type="lognormal", params={"loc": math.log(0.5), "scale": 0.2})
            if uncertain
            else None,
        )
    ]
    system.cases = [Case(name="light steel", values={"steel_kg": 0.25})]
    await context.storage.put_product_system(system, context.actor, "created")
    return system.id


@pytest.fixture(scope="module")
async def steel_drawn(context: ServerContext, fixture_system_stored: ProductSystem) -> uuid.UUID:
    return await steel_parameterised(
        context, fixture_system_stored, name="widget_steel_drawn", uncertain=True
    )


@pytest.fixture(scope="module")
async def steel_fixed(context: ServerContext, fixture_system_stored: ProductSystem) -> uuid.UUID:
    return await steel_parameterised(
        context, fixture_system_stored, name="widget_steel_fixed", uncertain=False
    )


async def test_score_of_the_stored_system(server: FastMCP, widget: uuid.UUID) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": str(widget), "method_id": GWP_ID},
            )
        ).structured_content["value"]
        assert out["scores"][0]["value"] == pytest.approx(4.158)
        assert out["scores"][0]["unit"] == "kg CO2-Eq"
        assert out["database"]["fingerprint"] == FIXTURE_FINGERPRINT


async def test_a_specification_resolves_and_hints_the_id(
    server: FastMCP, widget: uuid.UUID
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": str(widget), "method_id": " > ".join(GWP)},
            )
        ).structured_content
        assert out["value"]["scores"][0]["value"] == pytest.approx(4.158)
        assert GWP_ID in out["hint"]


async def makes(context: ServerContext, stored: ProductSystem, amount: float) -> uuid.UUID:
    """The widget under an id of its own, its process making `amount` from the same inputs."""
    system = stored.model_copy(deep=True, update={"hash": None, "id": uuid.uuid4()})
    system.process("widget").exchanges[0].amount = amount
    await context.storage.put_product_system(system, context.actor, "created")
    return system.id


ONE_OF_TWO = (
    "this is for 1 unit of widget, and its process 'widget' makes 2: "
    "a demand of 2 answers for all of it"
)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("calculate_impact", {"method_id": GWP_ID}),
        ("contribution_analysis", {"method_id": GWP_ID}),
        ("calculate_inventory", {}),
    ],
)
async def test_a_calculation_given_no_demand_says_it_is_for_one_of_what_the_process_makes(
    server: FastMCP,
    context: ServerContext,
    fixture_system_stored: ProductSystem,
    tool: str,
    arguments: dict[str, object],
) -> None:
    two = {"product_system_id": str(await makes(context, fixture_system_stored, 2.0)), **arguments}
    one = {"product_system_id": str(fixture_system_stored.id), **arguments}
    async with Client(server) as client:
        assert (await client.call_tool(tool, two)).structured_content["hint"] == ONE_OF_TWO
        assert (await client.call_tool(tool, one)).structured_content["hint"] is None
        # A demand the caller states is what they meant, one unit included.
        for amount in (1.0, 2.0):
            stated = {**two, "demand": [{**WIDGET_DEMAND[0], "amount": amount}]}
            assert (await client.call_tool(tool, stated)).structured_content["hint"] is None


async def test_the_demand_the_hint_names_answers_for_all_the_process_makes(
    server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = str(await makes(context, fixture_system_stored, 2.0))
    call = {"product_system_id": system, "method_id": GWP_ID}
    whole = {**call, "demand": [{**WIDGET_DEMAND[0], "amount": 2.0}]}
    async with Client(server) as client:
        for arguments, expected in ((call, 2.079), (whole, 4.158)):
            out = (await client.call_tool("calculate_impact", arguments)).structured_content
            assert out["value"]["scores"][0]["value"] == pytest.approx(expected)


def test_a_process_that_treats_a_waste_is_said_to_treat_it(
    fixture_system_stored: ProductSystem,
) -> None:
    system = fixture_system_stored.model_copy(deep=True)
    process = system.process("widget")
    process.treats_waste = True
    process.exchanges[0].amount = 0.5
    assert unit_hint(system, "demand") == (
        "this is for 1 unit of widget, and its process 'widget' treats 0.5: "
        "a demand of 0.5 answers for all of it"
    )


async def test_the_hint_of_the_unit_joins_the_one_of_the_method_and_keeps_an_amount_whole(
    server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = str(await makes(context, fixture_system_stored, 1234567.5))
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": system, "method_id": " > ".join(GWP)}
            )
        ).structured_content
    assert "makes 1234567.5: a demand of 1234567.5 answers" in out["hint"]
    assert GWP_ID in out["hint"]


async def test_a_wrong_specification_returns_suggestions(
    server: FastMCP, widget: uuid.UUID
) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(widget),
                    "method_id": "fixture > gwp > Climate Change > GWP 100",
                },
            )
        payload = json.loads(str(caught.value))
        assert payload["error"] == "method_not_found"
        assert GWP_ID in [s["id"] for s in payload["details"]["suggestions"]]


async def test_an_impact_method_that_is_no_family_names_the_nearest_or_the_vocabulary(
    server: FastMCP, widget: uuid.UUID
) -> None:
    async with Client(server) as client:
        said = []
        for name in ("GWP", "zzz"):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(
                    "calculate_impact", {"product_system_id": str(widget), "impact_method": name}
                )
            payload = json.loads(str(caught.value))
            assert payload["error"] == "not_found"
            said.append(payload["message"])
    assert said == [
        "no impact method 'GWP' in 'fixture'; the nearest are 'gwp'",
        "no impact method 'zzz' in 'fixture'; list_vocabulary with kind 'impact_methods' lists "
        "them",
    ]


async def test_an_impact_method_scores_every_category(server: FastMCP, widget: uuid.UUID) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": str(widget), "impact_method": "gwp"},
            )
        ).structured_content["value"]
        assert [m["impact_method"] for m in out["methods"]] == ["gwp"]
        assert [s["method_id"] for s in out["scores"]] == [m["id"] for m in out["methods"]]


async def test_naming_neither_method_is_invalid(server: FastMCP, widget: uuid.UUID) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("calculate_impact", {"product_system_id": str(widget)})
        assert json.loads(str(caught.value))["error"] == "invalid"


async def test_monte_carlo_is_reproducible(server: FastMCP, widget: uuid.UUID) -> None:
    args = {
        "product_system_id": str(widget),
        "method_id": GWP_ID,
        "monte_carlo": {"n": 5, "seed": 3},
        "samples": True,
    }
    async with Client(server) as client:
        first = (await client.call_tool("calculate_impact", args)).structured_content["value"]
        second = (await client.call_tool("calculate_impact", args)).structured_content["value"]
    a = first["uncertainty"]["categories"][0]["samples"]
    assert a == second["uncertainty"]["categories"][0]["samples"] and len(a) == 5
    assert first["uncertainty"]["database"]["fingerprint"] == FIXTURE_FINGERPRINT


async def test_a_count_above_the_ceiling_is_refused_at_the_arguments(
    full_server: FastMCP, widget: uuid.UUID
) -> None:
    async with Client(full_server) as client:
        for above in ({"n": 300}, {"n_max": 300}):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(
                    "calculate_impact",
                    {
                        "product_system_id": str(widget),
                        "method_id": GWP_ID,
                        "monte_carlo": above,
                    },
                )
            assert json.loads(str(caught.value))["error"] == "invalid"


async def test_calculate_impact_s_schema_states_its_ceiling(full_server: FastMCP) -> None:
    async with Client(full_server) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

    def bounded(name: str, ceiling: int) -> None:
        block = tools[name].input_schema["properties"]["monte_carlo"]["anyOf"][0]
        for field in ("n", "n_min", "n_max"):
            stated = block["properties"][field]
            assert stated["description"]
            limit = stated if "maximum" in stated else stated["anyOf"][0]
            assert limit["maximum"] == ceiling

    bounded("calculate_impact", 200)
    bounded("start_monte_carlo", 1000)


async def test_variants_are_scored_against_the_base(server: FastMCP, varied: uuid.UUID) -> None:
    # electricity 1 kWh at 1.0 kg CO2-Eq; steel 0.5 kg at 2.78 kg CO2-Eq per kg
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(varied),
                    "method_id": GWP_ID,
                    "variants": ["half", "double_steel"],
                },
            )
        ).structured_content["value"]
    assert out["scores"][0]["value"] == pytest.approx(4.158)
    by_name = {v["name"]: v for v in out["variants"]}
    assert by_name["half"]["scores"][0]["value"] == pytest.approx(3.658)
    assert by_name["half"]["deltas"] == [pytest.approx(-0.5)]
    assert by_name["double_steel"]["scores"][0]["value"] == pytest.approx(5.548)
    assert by_name["double_steel"]["deltas"] == [pytest.approx(1.39)]


async def test_under_monte_carlo_each_variant_carries_its_samples_and_its_paired_delta(
    server: FastMCP, varied: uuid.UUID
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(varied),
                    "method_id": GWP_ID,
                    "variants": ["half", "double_steel"],
                    "monte_carlo": {"n": 8, "seed": 3},
                    "samples": True,
                },
            )
        ).structured_content["value"]
    base = out["uncertainty"]["categories"][0]["samples"]
    for variant in out["variants"]:
        [category] = variant["uncertainty"]["categories"]
        assert len(category["samples"]) == 8
        assert category["summary"]["median"] == pytest.approx(
            statistics.median(category["samples"])
        )
        differences = [v - b for b, v in zip(base, category["samples"], strict=True)]
        [paired] = variant["paired_deltas"]
        assert paired["delta_abs"] == pytest.approx(statistics.median(differences))
        assert variant["deltas"] == [
            pytest.approx(score["value"] - point["value"])
            for score, point in zip(variant["scores"], out["scores"], strict=True)
        ]
        # eight pairs give an interval, which needs six
        low, high = paired["delta_ci95"]
        assert low <= paired["delta_abs"] <= high
        assert paired["delta_pct"] == pytest.approx(
            paired["delta_abs"] / statistics.median(base) * 100.0
        )


async def test_under_monte_carlo_a_variant_s_deltas_are_its_scores_less_the_base_s(
    server: FastMCP, varied: uuid.UUID
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(varied),
                    "method_id": GWP_ID,
                    "variants": ["half", "double_steel"],
                    "monte_carlo": {"n": 8, "seed": 3},
                    "samples": True,
                },
            )
        ).structured_content["value"]
    for variant in out["variants"]:
        assert variant["deltas"] == [
            pytest.approx(score["value"] - base["value"])
            for score, base in zip(variant["scores"], out["scores"], strict=True)
        ]
        assert variant["paired_deltas"] is not None


async def test_a_scenario_swapping_an_input_to_an_ordinary_foreground_process_calculates(
    context: ServerContext, server: FastMCP, fixture_system_stored: ProductSystem
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, "light")
    system.name = "widget_light"
    frame = system.process("frame")
    light = frame.model_copy(deep=True, update={"id": uuid.uuid5(system.id, "frame_light")})
    light.code = "frame_light"
    for n, exchange in enumerate(light.exchanges):
        exchange.id = uuid.uuid5(system.id, f"frame_light_{n}")
    light.exchanges[1].amount = 1.2
    system.processes.append(light)
    assembly = system.process("widget")
    assembly.exchanges.append(
        Exchange(
            id=uuid.uuid5(system.id, "light_use"),
            type="product",
            name="frame",
            amount=0.0,
            unit="kilogram",
            input=ForegroundRef(code="frame_light"),
        )
    )
    system.scenarios = [
        Scenario(
            name="light",
            overrides=[
                ExchangeOverride(
                    exchange_id=assembly.exchanges[3].id,
                    input=ForegroundRef(code="frame_light"),
                    name="frame",
                )
            ],
        )
    ]
    system.scenarios[0].base_hash = base_pin(system)
    await context.storage.put_product_system(system, context.actor, "created")
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": str(system.id), "method_id": GWP_ID, "variants": ["light"]},
            )
        ).structured_content["value"]
    # the frame's 0.25 kg at 6.672 gives way to the light frame's 0.25 kg at 3.336
    assert out["scores"][0]["value"] == pytest.approx(4.158)
    assert out["variants"][0]["scores"][0]["value"] == pytest.approx(3.324)


async def test_a_parameters_spread_reaches_the_score(
    server: FastMCP, steel_drawn: uuid.UUID, steel_fixed: uuid.UUID
) -> None:
    args = {"method_id": GWP_ID, "monte_carlo": {"n": 50, "seed": 3}, "samples": True}
    async with Client(server) as client:
        drawn = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": str(steel_drawn), **args}
            )
        ).structured_content["value"]
        fixed = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": str(steel_fixed), **args}
            )
        ).structured_content["value"]
    low, high = drawn["uncertainty"]["categories"][0]["summary"]["percentiles"]
    # the widget's 0.5 kg of steel at 2.78 kg CO2-Eq per kg is drawn about 20 % either way
    assert high - low > 0.4
    assert drawn["scores"][0]["value"] == pytest.approx(4.158)
    # with no distribution on the parameter every draw scores the deterministic point
    assert len(set(fixed["uncertainty"]["categories"][0]["samples"])) == 1
    assert fixed["uncertainty"]["categories"][0]["summary"]["percentiles"] == [
        pytest.approx(4.158),
        pytest.approx(4.158),
    ]


async def test_a_case_moves_a_parameters_distribution_and_paired_deltas_hold(
    server: FastMCP, steel_drawn: uuid.UUID
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(steel_drawn),
                    "method_id": GWP_ID,
                    "variants": ["light steel"],
                    "monte_carlo": {"n": 100, "seed": 3},
                    "samples": True,
                },
            )
        ).structured_content["value"]
    [variant] = out["variants"]
    [delta] = variant["deltas"]
    [paired] = variant["paired_deltas"]
    low, high = paired["delta_ci95"]
    # the case sets steel_kg to 0.25, so the deterministic delta is half the steel's 1.39
    assert delta == pytest.approx(-0.695)
    assert low <= delta <= high
    assert paired["delta_abs"] == pytest.approx(delta, abs=0.05)
    base = out["uncertainty"]["categories"][0]["summary"]["percentiles"]
    moved = variant["uncertainty"]["categories"][0]["summary"]["percentiles"]
    # the distribution moved onto the case's value keeps its relative spread
    assert moved[1] - moved[0] > 0.2
    assert moved[1] - moved[0] == pytest.approx(0.5 * (base[1] - base[0]), rel=1e-9)


async def test_an_unknown_variant_is_not_found(server: FastMCP, varied: uuid.UUID) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": str(varied), "method_id": GWP_ID, "variants": ["big"]},
            )
    payload = json.loads(str(caught.value))
    assert payload["error"] == "not_found" and "half" in payload["message"]


async def test_an_unpinned_scenario_is_stale(
    context: ServerContext, server: FastMCP, fixture_system_stored: ProductSystem
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, "unpinned")
    system.name = "widget_unpinned"
    steel = system.process("widget").exchanges[1]
    system.scenarios = [
        Scenario(name="more", overrides=[ExchangeOverride(exchange_id=steel.id, multiplier=2.0)])
    ]
    await context.storage.put_product_system(system, context.actor, "created")
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": str(system.id), "method_id": GWP_ID, "variants": ["more"]},
            )
    payload = json.loads(str(caught.value))
    assert payload["error"] == "invalid" and "rebase_scenario" in payload["message"]


async def test_without_a_demand_the_system_needs_a_reference_process(
    server: FastMCP, bottle: str
) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "calculate_impact", {"product_system_id": bottle, "method_id": GWP_ID}
            )
        payload = json.loads(str(caught.value))
        assert payload["error"] == "invalid" and "has no reference process" in payload["message"]


async def test_an_explicit_demand_names_its_reference(server: FastMCP, widget: uuid.UUID) -> None:
    async with Client(server) as client:
        foreground = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(widget),
                    "method_id": GWP_ID,
                    "demand": [{"ref": {"kind": "foreground", "code": "widget"}, "amount": 1.0}],
                },
            )
        ).structured_content["value"]
        background = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(widget),
                    "method_id": GWP_ID,
                    "demand": [
                        {
                            "ref": {
                                "kind": "background",
                                "database": FIXTURE_DB,
                                "id": CODES["steel"],
                            },
                            "amount": 1.0,
                        }
                    ],
                },
            )
        ).structured_content["value"]
    assert foreground["scores"][0]["value"] == pytest.approx(4.158)
    assert background["scores"][0]["value"] == pytest.approx(2.78)


async def test_a_background_demand_on_an_empty_system_is_scored(
    server: FastMCP, context: ServerContext, bottle: str
) -> None:
    demand = DemandItem(ref=BackgroundRef(database=FIXTURE_DB, id=CODES["steel"]), amount=1.0)
    method = await context.inventory.resolve_method(FIXTURE_DB, GWP_ID)
    own = await context.calculation.score(System(database=FIXTURE_DB), [demand], method)
    async with Client(server) as client:
        scored = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": bottle,
                    "method_id": GWP_ID,
                    "demand": [
                        {
                            "ref": {
                                "kind": "background",
                                "database": FIXTURE_DB,
                                "id": CODES["steel"],
                            },
                            "amount": 1.0,
                        }
                    ],
                },
            )
        ).structured_content["value"]
    assert scored["scores"][0]["value"] == pytest.approx(own.value)


async def test_the_answer_carries_the_demand_it_scored_and_its_summary_holds_it(
    context: ServerContext, full_server: FastMCP, widget: uuid.UUID
) -> None:
    ten = [{"ref": {"kind": "foreground", "code": "widget"}, "amount": 10.0}]
    async with Client(
        full_server, client_info=Implementation(name="impact-reader", version="1")
    ) as client:
        default = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": str(widget), "method_id": GWP_ID}
            )
        ).structured_content["value"]
        tenfold = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": str(widget), "method_id": GWP_ID, "demand": ten},
            )
        ).structured_content["value"]
    assert default["demand"] == WIDGET_DEMAND
    assert default["scores"][0]["value"] == pytest.approx(4.158)
    assert tenfold["demand"] == ten
    assert tenfold["scores"][0]["value"] == pytest.approx(41.58)
    calls = await context.activity.list_calls("impact-reader")
    assert [call.summary.demand for call in calls if call.summary is not None] == [
        [DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)],
        [DemandItem(ref=ForegroundRef(code="widget"), amount=10.0)],
    ]


async def test_a_demand_naming_a_product_system_is_refused(
    server: FastMCP, widget: uuid.UUID
) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError, match="product_system_id"):
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": str(widget),
                    "method_id": GWP_ID,
                    "demand": [
                        {
                            "ref": {
                                "kind": "foreground",
                                "code": "widget",
                                "product_system_id": str(uuid.uuid4()),
                            },
                            "amount": 1.0,
                        }
                    ],
                },
            )


async def test_an_impact_answer_lists_each_method_once_and_every_score_names_one_by_id(
    context: ServerContext, varied: uuid.UUID
) -> None:
    stored = await context.storage.get_product_system(varied)
    methods = [
        await context.inventory.resolve_method(stored.database.name, method_id(" > ".join(key)))
        for key in (GWP, WATER)
    ]
    result = await impact_of(
        context.calculation,
        materialize(stored),
        methods,
        variants=["half"],
        monte_carlo=MonteCarloConfig(n=8),
    )
    ids = [method.id for method in methods]
    assert [method.id for method in result.methods] == ids
    assert [score.method_id for score in result.scores] == ids
    assert [[score.method_id for score in v.scores] for v in result.variants] == [ids]
    assert result.uncertainty is not None
    assert [category.method_id for category in result.uncertainty.categories] == ids
    assert result.uncertainty.gating_method is None
    assert result.variants[0].uncertainty is not None
    assert [category.method_id for category in result.variants[0].uncertainty.categories] == ids


async def test_impact_of_scores_a_system_and_each_variant(
    context: ServerContext, varied: uuid.UUID
) -> None:
    stored = await context.storage.get_product_system(varied)
    methods = [await context.inventory.resolve_method(stored.database.name, GWP_ID)]
    result = await impact_of(
        context.calculation, materialize(stored), methods, variants=["half", "double_steel"]
    )
    assert result.product_system == "widget_varied"
    assert result.scores[0].value == pytest.approx(4.158)
    assert [v.name for v in result.variants] == ["half", "double_steel"]
    assert result.variants[0].deltas == [pytest.approx(-0.5)]
    assert result.variants[1].deltas == [pytest.approx(1.39)]
    assert result.uncertainty is None
    assert all(v.uncertainty is None and v.paired_deltas is None for v in result.variants)


async def test_a_loop_holding_a_credit_is_named_beside_the_scores(
    server: FastMCP, widget: uuid.UUID, credited_stored: ProductSystem
) -> None:
    async with Client(server) as client:
        plain = await client.call_tool(
            "calculate_impact", {"product_system_id": str(widget), "method_id": GWP_ID}
        )
        named = await client.call_tool(
            "calculate_impact",
            {
                "product_system_id": str(credited_stored.id),
                "method_id": GWP_ID,
                "demand": WIDGET_DEMAND,
                "variants": ["used"],
            },
        )
    assert plain.structured_content["value"]["credit_loops"] == []
    value = named.structured_content["value"]
    assert value["credit_loops"] == [["frame", "widget"]]
    # the scenario turns the credit into a use of two widgets
    assert value["variants"][0]["credit_loops"] == []


async def test_a_system_that_fails_validation_still_calculates(
    full_server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, "island")
    system.name = "widget_island"
    system.processes.append(
        Process(
            id=uuid.uuid5(system.id, "loose"),
            code="loose",
            name="loose",
            unit="unit",
            location="GLO",
            reference_product="loose",
            exchanges=[
                Exchange(
                    id=uuid.uuid5(system.id, "loose:production"),
                    type="production",
                    name="loose",
                    amount=1.0,
                    unit="unit",
                )
            ],
        )
    )
    await context.storage.put_product_system(system, context.actor, "created")
    async with Client(full_server) as client:
        report = await client.call_tool(
            "validate_product_system", {"product_system_id": str(system.id)}
        )
        scored = await client.call_tool(
            "calculate_impact", {"product_system_id": str(system.id), "method_id": GWP_ID}
        )
    assert [e["code"] for e in report.structured_content["value"]["errors"]] == [
        "island_activities_detected"
    ]
    # nothing uses the loose process, so the widget scores what it scores alone
    assert scored.structured_content["value"]["scores"][0]["value"] == pytest.approx(4.158)


async def test_a_stored_product_of_minus_five_is_not_valid_and_still_calculates(
    full_server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, "signed")
    system.name = "widget_signed"
    steel = system.process("widget").exchanges[1]
    steel.amount = -5.0
    steel.uncertainty = None
    await context.storage.put_product_system(system, context.actor, "created")
    async with Client(full_server) as client:
        report = await client.call_tool(
            "validate_product_system", {"product_system_id": str(system.id)}
        )
        scored = await client.call_tool(
            "calculate_impact", {"product_system_id": str(system.id), "method_id": GWP_ID}
        )
    issues = [e for e in report.structured_content["value"]["errors"] if e["case"] == "words_agree"]
    assert any("widget · steel at -5" in issue["message"] for issue in issues)
    assert isinstance(scored.structured_content["value"]["scores"][0]["value"], float)


async def test_a_stale_scenario_refusal_names_the_entry_that_moved_the_base(
    full_server: FastMCP,
) -> None:
    async with Client(full_server) as client:
        made = await client.call_tool(
            "create_product_system", {"name": "moved", "database": FIXTURE_DB}
        )
        system = made.structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": system,
                "code": "p",
                "name": "p",
                "unit": "unit",
                "reference_product": "p",
            },
        )
        steel = await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system,
                "code": "p",
                "type": "product",
                "amount": 1.0,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
            },
        )
        exchange = steel.structured_content["value"]["id"]
        await client.call_tool(
            "create_scenario",
            {
                "product_system_id": system,
                "name": "double",
                "overrides": [{"kind": "exchange", "exchange_id": exchange, "multiplier": 2}],
            },
        )
        await client.call_tool(
            "update_product_system", {"product_system_id": system, "notes": "no move"}
        )
        moved = await client.call_tool(
            "update_exchange",
            {"product_system_id": system, "exchange_id": exchange, "amount": 3.0},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": system,
                    "method_id": GWP_ID,
                    "demand": [{"ref": {"kind": "foreground", "code": "p"}, "amount": 1.0}],
                    "variants": ["double"],
                },
            )
    seq = moved.structured_content["entry"]["seq"]
    message = json.loads(str(caught.value))["message"]
    assert f"entry {seq}" in message and moved.structured_content["entry"]["message"] in message


async def test_a_system_on_another_build_is_refused_with_its_remedy(
    server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, "another build")
    system.name = "widget_elsewhere"
    system.database = system.database.model_copy(update={"fingerprint": "0" * 64})
    await context.storage.put_product_system(system, context.actor, "created")
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "calculate_impact", {"product_system_id": str(system.id), "method_id": GWP_ID}
            )
    payload = json.loads(str(caught.value))
    assert payload["error"] == "conflict"
    assert payload["details"] == {
        "database": FIXTURE_DB,
        "named": "0" * 64,
        "installed": FIXTURE_FINGERPRINT,
    }
    assert payload["message"].endswith(
        "install the build the system names, or run rebase_database to move it onto the "
        "installed build"
    )


def test_the_call_takes_the_run_defaults_and_caps_them_at_its_own_ceiling():
    for name in ("n_min", "n_max", "n"):
        run = MonteCarloConfig.model_fields[name]
        call = ImpactMonteCarlo.model_fields[name]
        assert call.default == run.default
        assert call.description == run.description
        assert {type(m).__name__: m.le for m in run.metadata if hasattr(m, "le")} == {
            "Le": MAX_DRAWS
        }
        assert {type(m).__name__: m.le for m in call.metadata if hasattr(m, "le")} == {
            "Le": MAX_ITERATIONS
        }
    assert MAX_ITERATIONS < MAX_DRAWS


def test_the_call_refuses_an_adaptive_n_min_below_6() -> None:
    with pytest.raises(ValidationError) as caught:
        ImpactMonteCarlo(n_min=5, n_max=40)
    assert "an adaptive run takes n_min of at least 6" in str(caught.value)
    assert ImpactMonteCarlo(n=3, n_min=1).n_min == 1


async def test_a_monte_carlo_call_answers_a_histogram_unless_the_samples_are_asked_for(
    server: FastMCP, varied: uuid.UUID
) -> None:
    args = {
        "product_system_id": str(varied),
        "method_id": GWP_ID,
        "variants": ["half"],
        "monte_carlo": {"n": 8, "seed": 3},
    }
    async with Client(server) as client:
        bare = (await client.call_tool("calculate_impact", args)).structured_content["value"]
        asked = (
            await client.call_tool("calculate_impact", {**args, "samples": True})
        ).structured_content["value"]
    assert [c["samples"] for c in bare["uncertainty"]["categories"]] == [None]
    bare_category = bare["uncertainty"]["categories"][0]
    assert len(bare_category["histogram"]["counts"]) == 20
    assert sum(bare_category["histogram"]["counts"]) == bare_category["summary"]["n"]
    [variant] = bare["variants"]
    assert [c["samples"] for c in variant["uncertainty"]["categories"]] == [None]
    variant_category = variant["uncertainty"]["categories"][0]
    assert len(variant_category["histogram"]["counts"]) == 20
    assert sum(variant_category["histogram"]["counts"]) == variant_category["summary"]["n"]
    assert variant["paired_deltas"] == asked["variants"][0]["paired_deltas"]
    assert len(asked["uncertainty"]["categories"][0]["samples"]) == 8
    assert asked["uncertainty"]["categories"][0]["histogram"] is None
    assert len(asked["variants"][0]["uncertainty"]["categories"][0]["samples"]) == 8
    assert asked["variants"][0]["uncertainty"]["categories"][0]["histogram"] is None


FAMILY_SETS = [
    WeightingSet(
        impact_method="gwp",
        name="weighted",
        unit="Pt",
        factors=[WeightingFactor(method_id=GWP_ID, normalisation=None, weighting=2.0)],
    ),
    WeightingSet(
        impact_method="gwp",
        name=None,
        unit=None,
        factors=[WeightingFactor(method_id=GWP_ID, normalisation=None, weighting=1.0)],
    ),
]


@pytest.fixture(scope="module")
def family_server(context: ServerContext) -> FastMCP:
    """The calculation tools over a background whose `gwp` family carries two weighting sets."""
    inventory = MemoryInventory(weighting_sets=FAMILY_SETS)
    bound = dataclasses.replace(context, inventory=inventory, resolver=InventoryResolver(inventory))
    return registered(bound, calculation)


async def test_calculate_impact_on_a_family_answers_one_total_per_set(
    family_server: FastMCP, widget: uuid.UUID
) -> None:
    args = {"product_system_id": str(widget), "impact_method": "gwp"}
    async with Client(family_server) as client:
        point = (await client.call_tool("calculate_impact", args)).structured_content["value"]
        drawn = (
            await client.call_tool(
                "calculate_impact", {**args, "monte_carlo": {"n": 6, "seed": 3}, "samples": True}
            )
        ).structured_content["value"]
        single = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": str(widget), "method_id": GWP_ID}
            )
        ).structured_content["value"]
    score = point["scores"][0]["value"]
    assert [
        (total["weighting_set"], total["position"], total["value"], total["unit"])
        for total in point["totals"]
    ] == [
        ("weighted", 0, pytest.approx(2 * score), "Pt"),
        (None, 1, pytest.approx(score), "kg CO2-Eq"),
    ]
    assert [total["categories"] for total in point["totals"]] == [[GWP_ID], [GWP_ID]]
    assert [total["value_choices"] for total in point["totals"]] == [VALUE_CHOICES, VALUE_CHOICES]
    assert point["variants"] == []
    assert single["totals"] == []

    sampled = [total["samples"] for total in drawn["uncertainty"]["totals"]]
    assert len(sampled[0]) == len(sampled[1]) == 6
    assert sampled[0] == pytest.approx([2.0 * draw for draw in sampled[1]])
    assert [total["summary"]["n"] for total in drawn["uncertainty"]["totals"]] == [6, 6]
    assert [total["value_choices"] for total in drawn["uncertainty"]["totals"]] == [
        VALUE_CHOICES,
        VALUE_CHOICES,
    ]


async def test_a_variants_totals_answer_how_far_each_moved(
    family_server: FastMCP, varied: uuid.UUID
) -> None:
    args = {"product_system_id": str(varied), "impact_method": "gwp", "variants": ["half"]}
    async with Client(family_server) as client:
        value = (await client.call_tool("calculate_impact", args)).structured_content["value"]
    [variant] = value["variants"]
    assert variant["total_deltas"] == [
        pytest.approx(total["value"] - base["value"])
        for total, base in zip(variant["totals"], value["totals"], strict=True)
    ]
    assert variant["total_deltas"][1] == pytest.approx(
        variant["scores"][0]["value"] - value["scores"][0]["value"]
    )


async def _waste_plant(
    client: Client,
    name: str,
    *,
    waste: float,
    avoided: float,
    formulas: bool = False,
) -> tuple[str, str, str]:
    made = await client.call_tool("create_product_system", {"name": name, "database": FIXTURE_DB})
    system_id = made.structured_content["value"]["id"]
    await client.call_tool(
        "create_process",
        {
            "product_system_id": system_id,
            "code": "plant",
            "name": "plant",
            "unit": "kilogram",
            "reference_product": "plant",
        },
    )
    await client.call_tool(
        "update_product_system",
        {"product_system_id": system_id, "reference_process": "plant"},
    )
    if formulas:
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": system_id,
                "parameters": [
                    {"name": "waste_kg", "value": waste},
                    {"name": "avoided_kwh", "value": avoided},
                ],
            },
        )
    fields = {"code": "plant"}
    if formulas:
        waste_args = {**fields, "formula": "waste_kg"}
        avoided_args = {**fields, "formula": "avoided_kwh"}
    else:
        waste_args = {**fields, "amount": waste}
        avoided_args = {**fields, "amount": avoided}
    waste_id = (
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "type": "waste",
                "input": {
                    "kind": "background",
                    "database": FIXTURE_DB,
                    "id": CODES["landfill"],
                },
                **waste_args,
            },
        )
    ).structured_content["value"]["id"]
    avoided_id = (
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "type": "product",
                "avoided": True,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["elec"]},
                **avoided_args,
            },
        )
    ).structured_content["value"]["id"]
    return system_id, waste_id, avoided_id


async def test_waste_and_avoided_product_score_and_follow_their_scenarios(
    full_server: FastMCP,
) -> None:
    async with Client(full_server) as client:
        system_id, waste, avoided = await _waste_plant(
            client, "recycling", waste=8.0, avoided=100.0, formulas=True
        )
        await client.call_tool(
            "create_process",
            {
                "product_system_id": system_id,
                "code": "sink",
                "name": "incinerator",
                "unit": "kilogram",
                "reference_product": "scrap",
                "treats_waste": True,
            },
        )
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "code": "sink",
                "type": "elementary",
                "amount": 2.0,
                "input": {
                    "kind": "elementary_flow",
                    "database": FIXTURE_BIO,
                    "id": FLOW_IDS["co2"],
                },
            },
        )
        for name, override in (
            (
                "waste_amount",
                {"kind": "exchange", "exchange_id": waste, "amount": 4.0},
            ),
            (
                "avoided_amount",
                {"kind": "exchange", "exchange_id": avoided, "amount": 50.0},
            ),
            (
                "waste_multiplier",
                {"kind": "exchange", "exchange_id": waste, "multiplier": 0.5},
            ),
            (
                "avoided_multiplier",
                {"kind": "exchange", "exchange_id": avoided, "multiplier": 0.5},
            ),
            ("waste_parameter", {"kind": "parameter", "name": "waste_kg", "value": 4.0}),
            (
                "waste_swap",
                {
                    "kind": "exchange",
                    "exchange_id": waste,
                    "input": {"kind": "foreground", "code": "sink"},
                },
            ),
        ):
            await client.call_tool(
                "create_scenario",
                {
                    "product_system_id": system_id,
                    "name": name,
                    "overrides": [override],
                },
            )
        names = [
            "waste_amount",
            "avoided_amount",
            "waste_multiplier",
            "avoided_multiplier",
            "waste_parameter",
            "waste_swap",
        ]
        out = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": system_id, "method_id": GWP_ID, "variants": names},
            )
        ).structured_content["value"]
    # 8 kg to landfill at 1.4 kg CO2-Eq per kg, less 100 kWh at 1.0
    assert out["scores"][0]["value"] == pytest.approx(8 * 1.4 - 100)
    scores = {v["name"]: v["scores"][0]["value"] for v in out["variants"]}
    assert scores == {
        "waste_amount": pytest.approx(4 * 1.4 - 100),
        "avoided_amount": pytest.approx(8 * 1.4 - 50),
        "waste_multiplier": pytest.approx(4 * 1.4 - 100),
        "avoided_multiplier": pytest.approx(8 * 1.4 - 50),
        "waste_parameter": pytest.approx(4 * 1.4 - 100),
        "waste_swap": pytest.approx(8 * 2.0 - 100),
    }


async def test_twenty_draws_with_a_lognormal_on_each_stand_on_the_right_side_of_zero(
    full_server: FastMCP,
) -> None:
    async with Client(full_server) as client:
        system_id, waste, avoided = await _waste_plant(client, "drawn", waste=100.0, avoided=1.0)
        for exchange_id, amount in ((waste, 100.0), (avoided, 1.0)):
            await client.call_tool(
                "update_exchange",
                {
                    "product_system_id": system_id,
                    "exchange_id": exchange_id,
                    "uncertainty": {
                        "type": "lognormal",
                        "params": {"loc": math.log(amount), "scale": 0.05},
                    },
                },
            )
        out = (
            await client.call_tool(
                "calculate_impact",
                {
                    "product_system_id": system_id,
                    "method_id": GWP_ID,
                    "monte_carlo": {"n": 20, "seed": 7},
                    "samples": True,
                },
            )
        ).structured_content["value"]
    samples = out["uncertainty"]["categories"][0]["samples"]
    assert len(samples) == 20 and all(sample > 0 for sample in samples)


async def test_a_case_that_turns_an_avoided_net_flow_negative_scores_as_a_burden(
    full_server: FastMCP,
) -> None:
    async with Client(full_server) as client:
        made = await client.call_tool(
            "create_product_system", {"name": "net flow", "database": FIXTURE_DB}
        )
        system_id = made.structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": system_id,
                "code": "plant",
                "name": "plant",
                "unit": "kilogram",
                "reference_product": "plant",
            },
        )
        await client.call_tool(
            "update_product_system",
            {"product_system_id": system_id, "reference_process": "plant"},
        )
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": system_id,
                "parameters": [
                    {"name": "collected", "value": 0.9},
                    {"name": "content", "value": 0.4},
                ],
            },
        )
        exchange = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": system_id,
                    "code": "plant",
                    "type": "product",
                    "avoided": True,
                    "formula": "collected - content",
                    "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
                },
            )
        ).structured_content["value"]["id"]
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": system_id,
                "cases": [{"name": "beyond", "values": {"content": 0.95}}],
            },
        )
        out = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": system_id, "method_id": GWP_ID, "variants": ["beyond"]},
            )
        ).structured_content["value"]
        read = (
            await client.call_tool(
                "get_product_system",
                {"product_system_id": system_id, "variant": "beyond", "detail": "full"},
            )
        ).structured_content["value"]
    # steel scores 2.78 kg CO2-Eq per kg: 0.5 kg avoided is a credit, -0.05 kg a burden
    assert out["scores"][0]["value"] == pytest.approx(-(0.9 - 0.4) * 2.78)
    assert out["variants"][0]["scores"][0]["value"] == pytest.approx((0.95 - 0.9) * 2.78)
    read_exchange = next(e for e in read["processes"][0]["exchanges"] if e["id"] == exchange)
    assert read_exchange["amount"] == pytest.approx(-0.05)
