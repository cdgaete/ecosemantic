from __future__ import annotations

import json
import math
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from ecosemantic.conformance.data import CODES, FIXTURE_DB, GWP
from ecosemantic.model.entities import method_id

GWP_ID = method_id(" > ".join(GWP))


async def _error(client: Client, tool: str, args: dict[str, object]) -> dict[str, object]:
    with pytest.raises(ToolError) as caught:
        await client.call_tool(tool, args)
    return json.loads(str(caught.value))


async def _electricity_bottle(client: Client, system_id: str) -> str:
    """A bottle drawing elec_kwh kilowatt hours of electricity, the system's reference process;
    returns the exchange id."""
    await client.call_tool(
        "create_process",
        {
            "product_system_id": system_id,
            "code": "bottle",
            "name": "bottle",
            "unit": "unit",
            "reference_product": "bottle",
        },
    )
    await client.call_tool(
        "update_product_system", {"product_system_id": system_id, "reference_process": "bottle"}
    )
    await client.call_tool(
        "set_parameters",
        {"product_system_id": system_id, "parameters": [{"name": "elec_kwh", "value": 2.0}]},
    )
    made = await client.call_tool(
        "create_exchange",
        {
            "product_system_id": system_id,
            "code": "bottle",
            "type": "product",
            "formula": "elec_kwh",
            "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["elec"]},
        },
    )
    return made.structured_content["value"]["id"]


async def _steel_bottle(client: Client, system_id: str) -> str:
    """A bottle drawing a kilogram of steel, the system's reference process; returns the
    exchange id."""
    await client.call_tool(
        "create_process",
        {
            "product_system_id": system_id,
            "code": "bottle",
            "name": "bottle",
            "unit": "unit",
            "reference_product": "bottle",
        },
    )
    await client.call_tool(
        "update_product_system", {"product_system_id": system_id, "reference_process": "bottle"}
    )
    made = await client.call_tool(
        "create_exchange",
        {
            "product_system_id": system_id,
            "code": "bottle",
            "type": "product",
            "amount": 1.0,
            "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
        },
    )
    return made.structured_content["value"]["id"]


async def test_set_parameters_drives_a_formula_and_a_case(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        exchange_id = await _electricity_bottle(client, bottle)
        space = (
            await client.call_tool(
                "set_parameters",
                {
                    "product_system_id": bottle,
                    "parameters": [{"name": "elec_kwh", "value": 3.0}],
                    "cases": [{"name": "lean", "values": {"elec_kwh": 1.0}}],
                },
            )
        ).structured_content
        assert [p["name"] for p in space["value"]["parameters"]] == ["elec_kwh"]
        assert [c["name"] for c in space["value"]["cases"]] == ["lean"]
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content["value"]
        exchange = next(e for e in whole["processes"][0]["exchanges"] if e["id"] == exchange_id)
        assert exchange["amount"] == 3.0
        out = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": bottle, "method_id": GWP_ID, "variants": ["lean"]},
            )
        ).structured_content["value"]
        assert out["scores"][0]["value"] == pytest.approx(3.0)
        assert out["variants"][0]["scores"][0]["value"] == pytest.approx(1.0)


async def test_set_parameters_refusals(full_server: FastMCP, bottle: str) -> None:
    async with Client(full_server) as client:
        await _electricity_bottle(client, bottle)
        used = await _error(
            client,
            "set_parameters",
            {"product_system_id": bottle, "delete_parameters": ["elec_kwh"]},
        )
        assert used["error"] == "invalid" and "bottle" in used["message"]
        empty = await _error(client, "set_parameters", {"product_system_id": bottle})
        assert empty["error"] == "invalid"
        derived = await _error(
            client,
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [{"name": "twice", "formula": "elec_kwh * 2"}],
                "cases": [{"name": "x", "values": {"twice": 1.0}}],
            },
        )
        assert derived["error"] == "invalid" and "twice" in derived["message"]


def _override_input_kinds(schema: dict[str, Any]) -> set[str]:
    """The kind each input the schema lets an exchange override name declares."""
    branches = schema["properties"]["overrides"]["items"]["oneOf"]
    exchange = next(
        branch for branch in branches if branch["properties"]["kind"]["const"] == "exchange"
    )
    return {
        option["properties"]["kind"]["const"]
        for option in exchange["properties"]["input"]["anyOf"][0]["oneOf"]
    }


async def test_create_scenario_schema_takes_a_process_input_alone(full_server: FastMCP) -> None:
    async with Client(full_server) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
    assert _override_input_kinds(tools["create_scenario"].input_schema) == {
        "background",
        "foreground",
    }


async def test_a_scenario_is_refused_when_stale_and_calculates_when_rebased(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        exchange_id = await _electricity_bottle(client, bottle)
        made = (
            await client.call_tool(
                "create_scenario",
                {
                    "product_system_id": bottle,
                    "name": "half",
                    "overrides": [
                        {"kind": "exchange", "exchange_id": exchange_id, "multiplier": 0.5}
                    ],
                },
            )
        ).structured_content
        assert made["value"]["name"] == "half" and len(made["value"]["base_hash"]) == 64
        args = {"product_system_id": bottle, "method_id": GWP_ID, "variants": ["half"]}
        out = (await client.call_tool("calculate_impact", args)).structured_content["value"]
        assert out["variants"][0]["scores"][0]["value"] == pytest.approx(1.0)

        await client.call_tool(
            "set_parameters",
            {"product_system_id": bottle, "parameters": [{"name": "elec_kwh", "value": 4.0}]},
        )
        stale = await _error(client, "calculate_impact", args)
        assert stale["error"] == "invalid" and "rebase_scenario" in stale["message"]

        rebased = (
            await client.call_tool("rebase_scenario", {"product_system_id": bottle, "name": "half"})
        ).structured_content
        assert rebased["value"]["base_hash"] != made["value"]["base_hash"]
        out = (await client.call_tool("calculate_impact", args)).structured_content["value"]
        assert out["variants"][0]["scores"][0]["value"] == pytest.approx(2.0)

        blocked = await _error(
            client, "delete_exchange", {"product_system_id": bottle, "exchange_id": exchange_id}
        )
        assert blocked["error"] == "invalid"
        deleted = (
            await client.call_tool("delete_scenario", {"product_system_id": bottle, "name": "half"})
        ).structured_content
        assert deleted["value"] == "half" and deleted["open_requests"] == 0
        entry = deleted["entry"]
        assert entry["changes"] == [
            {
                "op": "delete",
                "entity": "scenario",
                "id": "half",
                "field": None,
                "before": rebased["value"],
                "after": None,
            }
        ]
        gone = await _error(
            client, "rebase_scenario", {"product_system_id": bottle, "name": "half"}
        )
        assert gone["error"] == "not_found"


async def test_a_scenario_swap_records_the_suppliers_name_and_applying_it_names_the_exchange(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        exchange_id = await _steel_bottle(client, bottle)
        made = (
            await client.call_tool(
                "create_scenario",
                {
                    "product_system_id": bottle,
                    "name": "glass",
                    "overrides": [
                        {
                            "kind": "exchange",
                            "exchange_id": exchange_id,
                            "input": {
                                "kind": "background",
                                "database": FIXTURE_DB,
                                "id": CODES["glass"],
                            },
                        }
                    ],
                },
            )
        ).structured_content
        assert made["value"]["overrides"][0]["name"] == "glass"
        whole = (
            await client.call_tool(
                "get_product_system",
                {"product_system_id": bottle, "variant": "glass", "detail": "full"},
            )
        ).structured_content["value"]
    exchange = next(e for e in whole["processes"][0]["exchanges"] if e["id"] == exchange_id)
    assert exchange["name"] == "glass"
    assert exchange["input"] == {
        "kind": "background",
        "database": FIXTURE_DB,
        "id": CODES["glass"],
    }


async def test_a_swap_to_a_supplier_in_another_unit_is_refused(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        exchange_id = await _steel_bottle(client, bottle)
        refused = await _error(
            client,
            "create_scenario",
            {
                "product_system_id": bottle,
                "name": "wrong_unit",
                "overrides": [
                    {
                        "kind": "exchange",
                        "exchange_id": exchange_id,
                        "input": {
                            "kind": "background",
                            "database": FIXTURE_DB,
                            "id": CODES["elec"],
                        },
                    }
                ],
            },
        )
    assert refused["error"] == "invalid"
    assert "kilowatt hour" in str(refused["message"])
    assert "kilogram" in str(refused["message"])


async def test_get_parameters_answers_the_space_and_the_matrix(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [{"name": "transport_km", "value": 120.0, "unit": "km"}],
                "cases": [{"name": "lean", "values": {"transport_km": 80.0}}],
            },
        )
        out = await client.call_tool("get_parameters", {"product_system_id": bottle})
    space = out.structured_content["value"]
    assert [p["name"] for p in space["parameters"]] == ["transport_km"]
    assert [c["name"] for c in space["cases"]] == ["lean"]
    assert space["matrix"]["cases"] == ["lean"]
    assert space["matrix"]["rows"] == [{"parameter": "transport_km", "values": [80.0]}]


async def test_set_parameters_answers_the_matrix_too(full_server: FastMCP, bottle: str) -> None:
    async with Client(full_server) as client:
        out = await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [{"name": "yield_factor", "value": 0.9}],
                "cases": [{"name": "high", "values": {"yield_factor": 0.95}}],
            },
        )
    assert out.structured_content["value"]["matrix"]["cases"] == ["high"]


async def test_get_parameters_answers_the_parameters_in_the_order_they_were_written(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [
                    {"name": "kwh_per_kg", "value": 1.2, "unit": "kWh/kg"},
                    {"name": "grid_loss", "value": 0.08},
                    {"name": "distance_km", "value": 240.0, "unit": "km"},
                ],
            },
        )
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [
                    {"name": "kwh_per_kg", "value": 1.4, "unit": "kWh/kg"},
                    {"name": "tkm", "value": 12.0, "unit": "tkm"},
                ],
            },
        )
        space = await client.call_tool("get_parameters", {"product_system_id": bottle})
    parameters = space.structured_content["value"]["parameters"]
    assert [p["name"] for p in parameters] == [
        "kwh_per_kg",
        "grid_loss",
        "distance_km",
        "tkm",
    ]
    assert parameters[0]["value"] == 1.4


async def test_get_parameters_answers_a_past_version_when_given_its_hash(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        first = await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [{"name": "transport_km", "value": 120.0, "unit": "km"}],
                "cases": [{"name": "lean", "values": {"transport_km": 80.0}}],
            },
        )
        at = first.structured_content["entry"]["result_hash"]
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [{"name": "transport_km", "value": 500.0, "unit": "km"}],
            },
        )
        now = await client.call_tool("get_parameters", {"product_system_id": bottle})
        then = await client.call_tool(
            "get_parameters", {"product_system_id": bottle, "content_hash": at}
        )
    assert now.structured_content["value"]["parameters"][0]["value"] == 500.0
    assert then.structured_content["value"]["parameters"][0]["value"] == 120.0
    assert then.structured_content["value"]["matrix"]["rows"] == [
        {"parameter": "transport_km", "values": [80.0]}
    ]


async def test_get_parameters_refuses_a_hash_the_system_never_had(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        refused = await _error(
            client,
            "get_parameters",
            {"product_system_id": bottle, "content_hash": "0" * 64},
        )
    assert refused["error"] == "not_found"


async def test_a_scenario_that_zeroes_a_production_amount_is_refused_by_the_tool(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _electricity_bottle(client, bottle)
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content["value"]
        production = next(
            e for e in whole["processes"][0]["exchanges"] if e["type"] == "production"
        )
        refused = await _error(
            client,
            "create_scenario",
            {
                "product_system_id": bottle,
                "name": "empty",
                "overrides": [
                    {"kind": "exchange", "exchange_id": production["id"], "multiplier": 0}
                ],
            },
        )
        assert refused["error"] == "invalid" and "bottle" in refused["message"]


async def test_get_parameters_answers_each_derived_parameter_with_its_value(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [
                    {"name": "mass", "value": 0.2},
                    {"name": "waste", "value": 0.1},
                    {"name": "supplied", "formula": "mass * (1 + waste)"},
                ],
            },
        )
        space = await client.call_tool("get_parameters", {"product_system_id": bottle})
    values = space.structured_content["value"]["values"]
    # 0.2 × 1.1
    assert values["supplied"] == pytest.approx(0.22)
    assert values["mass"] == 0.2


async def test_set_parameters_takes_a_distribution_and_get_parameters_answers_it(
    full_server: FastMCP, bottle: str
) -> None:
    spread = {
        "type": "lognormal",
        "params": {"loc": math.log(120.0), "scale": 0.2, "minimum": 80.0, "maximum": 200.0},
    }
    async with Client(full_server) as client:
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [
                    {"name": "transport_km", "value": 120.0, "unit": "km", "uncertainty": spread}
                ],
            },
        )
        space = (
            await client.call_tool("get_parameters", {"product_system_id": bottle})
        ).structured_content["value"]
    [parameter] = space["parameters"]
    assert parameter["uncertainty"]["type"] == "lognormal"
    assert parameter["uncertainty"]["params"] == {
        "loc": pytest.approx(math.log(120.0)),
        "scale": 0.2,
        "minimum": 80.0,
        "maximum": 200.0,
    }
    assert space["values"]["transport_km"] == 120.0


async def test_set_parameters_patches_a_parameter_and_keeps_what_the_call_omits(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [
                    {
                        "name": "elec_kwh",
                        "value": 2.0,
                        "unit": "kilowatt hour",
                        "description": "metered at the plant",
                        "uncertainty": {
                            "type": "lognormal",
                            "params": {"loc": math.log(2.0), "scale": 0.1},
                        },
                    }
                ],
            },
        )
        await client.call_tool(
            "set_parameters",
            {"product_system_id": bottle, "parameters": [{"name": "elec_kwh", "value": 3.0}]},
        )
        space = (
            await client.call_tool("get_parameters", {"product_system_id": bottle})
        ).structured_content["value"]
    [patched] = space["parameters"]
    assert patched["value"] == 3.0
    assert patched["description"] == "metered at the plant"
    assert patched["unit"] == "kilowatt hour"
    assert patched["uncertainty"]["type"] == "lognormal"
    assert patched["uncertainty"]["params"] == {
        "loc": pytest.approx(math.log(3.0)),
        "scale": 0.1,
    }


async def test_set_parameters_clears_the_distribution_a_call_states_null(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [
                    {
                        "name": "elec_kwh",
                        "value": 2.0,
                        "description": "metered at the plant",
                        "uncertainty": {"type": "normal", "params": {"loc": 2.0, "scale": 0.1}},
                    }
                ],
            },
        )
        cleared = (
            await client.call_tool(
                "set_parameters",
                {
                    "product_system_id": bottle,
                    "parameters": [{"name": "elec_kwh", "uncertainty": None}],
                },
            )
        ).structured_content["value"]
    [patched] = cleared["parameters"]
    assert patched["uncertainty"] is None
    assert patched["value"] == 2.0
    assert patched["description"] == "metered at the plant"


async def test_a_scenario_swap_type_must_agree_through_the_tool(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        steel = await _steel_bottle(client, bottle)
        product = await _error(
            client,
            "create_scenario",
            {
                "product_system_id": bottle,
                "name": "to_landfill",
                "overrides": [
                    {
                        "kind": "exchange",
                        "exchange_id": steel,
                        "input": {
                            "kind": "background",
                            "database": FIXTURE_DB,
                            "id": CODES["landfill"],
                        },
                        "name": "Combustion of magazines",
                    }
                ],
            },
        )
        assert product["error"] == "invalid"
        assert "'scrap metal, to landfill' treats waste" in str(product["message"])
        assert "Combustion of magazines" not in str(product["message"])
        assert "type waste" in str(product["message"])
        waste = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": bottle,
                    "code": "bottle",
                    "type": "waste",
                    "amount": 1.0,
                    "input": {
                        "kind": "background",
                        "database": FIXTURE_DB,
                        "id": CODES["landfill"],
                    },
                },
            )
        ).structured_content["value"]["id"]
        to_product = await _error(
            client,
            "create_scenario",
            {
                "product_system_id": bottle,
                "name": "to_steel",
                "overrides": [
                    {
                        "kind": "exchange",
                        "exchange_id": waste,
                        "input": {
                            "kind": "background",
                            "database": FIXTURE_DB,
                            "id": CODES["steel"],
                        },
                        "name": "aluminium scrap, new",
                    }
                ],
            },
        )
        assert to_product["error"] == "invalid"
        assert "'steel production' makes a product" in str(to_product["message"])
        assert "aluminium scrap, new" not in str(to_product["message"])
        assert "type product" in str(to_product["message"])
        await client.call_tool(
            "create_process",
            {
                "product_system_id": bottle,
                "code": "burn",
                "name": "Combustion of magazines",
                "unit": "kilogram",
                "reference_product": "magazines",
                "treats_waste": True,
            },
        )
        await client.call_tool(
            "create_process",
            {
                "product_system_id": bottle,
                "code": "mine",
                "name": "aluminium scrap, new",
                "unit": "kilogram",
                "reference_product": "aluminium scrap, new",
            },
        )
        foreground = await _error(
            client,
            "create_scenario",
            {
                "product_system_id": bottle,
                "name": "to_burn",
                "overrides": [
                    {
                        "kind": "exchange",
                        "exchange_id": steel,
                        "input": {"kind": "foreground", "code": "burn"},
                    }
                ],
            },
        )
        assert foreground["error"] == "invalid"
        assert "'Combustion of magazines' treats waste" in str(foreground["message"])
        assert "type waste" in str(foreground["message"])
        foreground_product = await _error(
            client,
            "create_scenario",
            {
                "product_system_id": bottle,
                "name": "waste_to_mine",
                "overrides": [
                    {
                        "kind": "exchange",
                        "exchange_id": waste,
                        "input": {"kind": "foreground", "code": "mine"},
                    }
                ],
            },
        )
        assert foreground_product["error"] == "invalid"
        assert "'aluminium scrap, new' makes a product" in str(foreground_product["message"])
        assert "type product" in str(foreground_product["message"])
        await client.call_tool(
            "create_process",
            {
                "product_system_id": bottle,
                "code": "sink",
                "name": "scrap treatment",
                "unit": "kilogram",
                "reference_product": "scrap",
                "treats_waste": True,
            },
        )
        allowed = (
            await client.call_tool(
                "create_scenario",
                {
                    "product_system_id": bottle,
                    "name": "waste_to_sink",
                    "overrides": [
                        {
                            "kind": "exchange",
                            "exchange_id": waste,
                            "input": {"kind": "foreground", "code": "sink"},
                        }
                    ],
                },
            )
        ).structured_content["value"]
        assert allowed["overrides"][0]["name"] == "scrap"
        negative = await _error(
            client,
            "create_scenario",
            {
                "product_system_id": bottle,
                "name": "negative",
                "overrides": [{"kind": "exchange", "exchange_id": waste, "amount": -5.0}],
            },
        )
        assert negative["error"] == "invalid"
