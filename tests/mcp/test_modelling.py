from __future__ import annotations

import json
import math
import re

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from ecosemantic.conformance.data import CODES, FIXTURE_BIO, FIXTURE_DB, FLOW_IDS


async def _error(client: Client, tool: str, args: dict[str, object]) -> dict[str, object]:
    with pytest.raises(ToolError) as caught:
        await client.call_tool(tool, args)
    return json.loads(str(caught.value))


async def test_create_update_delete_a_process(full_server: FastMCP, bottle: str) -> None:
    async with Client(full_server) as client:
        made = (
            await client.call_tool(
                "create_process",
                {
                    "product_system_id": bottle,
                    "code": "bottle",
                    "name": "bottle assembly",
                    "unit": "unit",
                    "reference_product": "bottle",
                },
            )
        ).structured_content
        assert made["entry"]["seq"] == 2
        assert [e["type"] for e in made["value"]["exchanges"]] == ["production"]
        assert {c["entity"] for c in made["entry"]["changes"]} == {"process", "exchange"}

        patched = (
            await client.call_tool(
                "update_process",
                {
                    "product_system_id": bottle,
                    "code": "bottle",
                    "location": "CH",
                    "unit": "kilogram",
                },
            )
        ).structured_content
        assert patched["value"]["location"] == "CH"
        assert patched["value"]["exchanges"][0]["unit"] == "kilogram"

        deleted = (
            await client.call_tool(
                "delete_process", {"product_system_id": bottle, "code": "bottle"}
            )
        ).structured_content
        # a delete answers as every write does: what it removed, the entry, the open requests
        assert deleted["value"] == "bottle" and deleted["open_requests"] == 0
        entry = deleted["entry"]
        assert entry["seq"] == 4 and entry["changes"][0]["op"] == "delete"
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content["value"]
        assert whole["processes"] == []


async def test_create_process_refuses_a_staging_argument(full_server: FastMCP, bottle: str) -> None:
    args = {
        "product_system_id": bottle,
        "code": "draft",
        "name": "draft",
        "unit": "kilogram",
        "reference_product": "draft",
        "staging": True,
    }
    async with Client(full_server) as client:
        with pytest.raises(ToolError, match="staging"):
            await client.call_tool("create_process", args)


async def test_refusals_arrive_as_their_envelopes(full_server: FastMCP, bottle: str) -> None:
    args = {
        "product_system_id": bottle,
        "code": "cap",
        "name": "cap",
        "unit": "kilogram",
        "reference_product": "cap",
    }
    async with Client(full_server) as client:
        await client.call_tool("create_process", args)
        assert (await _error(client, "create_process", args))["error"] == "conflict"
        assert (await _error(client, "create_process", {**args, "code": "a b"}))[
            "error"
        ] == "invalid"
        assert (
            await _error(client, "update_process", {"product_system_id": bottle, "code": "cap"})
        )["error"] == "invalid"
        assert (
            await _error(client, "delete_process", {"product_system_id": bottle, "code": "lid"})
        )["error"] == "not_found"


async def _process(client: Client, system_id: str, code: str, unit: str) -> None:
    await client.call_tool(
        "create_process",
        {
            "product_system_id": system_id,
            "code": code,
            "name": code,
            "unit": unit,
            "reference_product": code,
        },
    )


async def test_create_exchange_resolves_its_provider(full_server: FastMCP, bottle: str) -> None:
    async with Client(full_server) as client:
        await _process(client, bottle, "bottle", "unit")
        steel = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": bottle,
                    "code": "bottle",
                    "type": "product",
                    "amount": 0.5,
                    "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
                },
            )
        ).structured_content
        assert steel["value"]["unit"] == "kilogram" and steel["value"]["name"] == "steel"
        co2 = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": bottle,
                    "code": "bottle",
                    "type": "elementary",
                    "amount": 0.1,
                    "input": {
                        "kind": "elementary_flow",
                        "database": FIXTURE_BIO,
                        "id": FLOW_IDS["co2"],
                    },
                },
            )
        ).structured_content
        assert co2["value"]["name"] == "Carbon dioxide, fossil"
        assert co2["value"]["unit"] == "kilogram"
        wrong = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "bottle",
                "type": "product",
                "amount": 1.0,
                "unit": "kilowatt hour",
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
            },
        )
        assert wrong["error"] == "invalid" and "kilogram" in wrong["message"]
        missing = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "bottle",
                "type": "product",
                "amount": 1.0,
                "input": {
                    "kind": "background",
                    "database": FIXTURE_DB,
                    "id": CODES["steel"][:-1] + "0",
                },
            },
        )
        assert missing["error"] == "not_found"


async def test_update_and_delete_an_exchange(full_server: FastMCP, bottle: str) -> None:
    async with Client(full_server) as client:
        await _process(client, bottle, "bottle", "unit")
        await _process(client, bottle, "cap", "kilogram")
        made = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": bottle,
                    "code": "bottle",
                    "type": "product",
                    "formula": "2 * 0.01",
                    "input": {"kind": "foreground", "code": "cap"},
                },
            )
        ).structured_content["value"]
        assert made["unit"] == "kilogram" and made["amount"] == pytest.approx(0.02)
        blocked = await _error(
            client,
            "update_exchange",
            {"product_system_id": bottle, "exchange_id": made["id"], "amount": 0.03},
        )
        assert blocked["error"] == "invalid" and "formula" in blocked["message"]
        patched = (
            await client.call_tool(
                "update_exchange",
                {
                    "product_system_id": bottle,
                    "exchange_id": made["id"],
                    "amount": 0.03,
                    "clear": ["formula"],
                    "comment": "two caps",
                },
            )
        ).structured_content["value"]
        assert patched["amount"] == 0.03 and patched["formula"] is None
        assert patched["comment"] == "two caps"
        deleted = (
            await client.call_tool(
                "delete_exchange", {"product_system_id": bottle, "exchange_id": made["id"]}
            )
        ).structured_content
        assert deleted["value"] == made["id"] and deleted["open_requests"] == 0
        entry = deleted["entry"]
        assert entry["changes"] == [
            {
                "op": "delete",
                "entity": "exchange",
                "id": made["id"],
                "field": None,
                "before": patched,
                "after": None,
            }
        ]
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content["value"]
        assert [len(p["exchanges"]) for p in whole["processes"]] == [1, 1]


async def test_an_exchange_as_the_read_answers_it_writes_back(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _process(client, bottle, "bottle", "unit")
        await _process(client, bottle, "cap", "kilogram")
        args = {
            "product_system_id": bottle,
            "code": "bottle",
            "type": "product",
            "input": {"kind": "foreground", "code": "cap"},
        }
        await client.call_tool("create_exchange", {**args, "formula": "2 * 0.01"})
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content["value"]
        read = next(p for p in whole["processes"] if p["code"] == "bottle")["exchanges"][1]
        assert read["formula"] == "2 * 0.01" and read["amount"] == pytest.approx(0.02)
        again = (
            await client.call_tool(
                "create_exchange", {**args, "amount": read["amount"], "formula": read["formula"]}
            )
        ).structured_content["value"]
        assert again["amount"] == read["amount"] and again["formula"] == read["formula"]
        kept = (
            await client.call_tool(
                "update_exchange",
                {
                    "product_system_id": bottle,
                    "exchange_id": again["id"],
                    "amount": read["amount"],
                    "formula": read["formula"],
                    "comment": "as read",
                },
            )
        ).structured_content["value"]
        assert kept["amount"] == read["amount"] and kept["comment"] == "as read"
        refused = await _error(
            client, "create_exchange", {**args, "amount": 0.03, "formula": "2 * 0.01"}
        )
        assert refused["error"] == "invalid"
        assert "amount 0.03 is not what formula '2 * 0.01' evaluates to" in refused["message"]


async def test_a_lognormals_written_scale_survives_the_next_write(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _process(client, bottle, "bottle", "unit")
        made = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": bottle,
                    "code": "bottle",
                    "type": "product",
                    "amount": 0.5,
                    "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
                    "uncertainty": {
                        "type": "lognormal",
                        "params": {"loc": math.log(0.5), "scale": 0.1823},
                    },
                },
            )
        ).structured_content["value"]
        await client.call_tool(
            "update_exchange",
            {"product_system_id": bottle, "exchange_id": made["id"], "comment": "checked"},
        )
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content["value"]
        read = next(e for p in whole["processes"] for e in p["exchanges"] if e["id"] == made["id"])
        assert read["uncertainty"]["params"]["scale"] == 0.1823
        assert read["uncertainty"]["params"]["loc"] == math.log(0.5)


async def test_an_object_sent_as_its_json_text_is_refused_naming_what_to_send(
    full_server: FastMCP, bottle: str
) -> None:
    base = {"product_system_id": bottle, "code": "bottle", "type": "product"}
    async with Client(full_server) as client:
        as_text = await _error(
            client, "create_exchange", {**base, "input": '{"code": "bottle", "kind": "foreground"}'}
        )
        spread = await _error(
            client,
            "create_exchange",
            {**base, "amount": 1, "uncertainty": '{"type": "lognormal", "params": {}}'},
        )
        wrong = await _error(client, "create_exchange", {**base, "amount": "lots"})
    for payload, field in ((as_text, "'input'"), (spread, "'uncertainty'")):
        message = str(payload["message"])
        assert payload["error"] == "invalid" and field in message
        assert "does not take" not in message
        assert "a string holding JSON" in message and "the object itself" in message
    message = str(wrong["message"])
    assert "'amount'" in message and "it got 'lots'" in message
    assert "does not take" not in message and "holding JSON" not in message


async def test_an_unknown_argument_answers_the_typed_envelope_with_its_remedy(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        payload = await _error(
            client,
            "update_exchange",
            {
                "product_system_id": bottle,
                "exchange_id": "00000000-0000-0000-0000-000000000000",
                "input": {"kind": "foreground", "code": "x"},
            },
        )
    assert payload["error"] == "invalid"
    message = str(payload["message"])
    assert "'input'" in message and "exchange_id" in message and "formula" in message
    assert "delete_exchange" in message and "create_exchange" in message
    assert "rebase" in message and "errors.pydantic.dev" not in message


async def test_a_distribution_on_an_exchange_reading_an_uncertain_parameter_is_refused(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _process(client, bottle, "bottle", "unit")
        await client.call_tool(
            "set_parameters",
            {
                "product_system_id": bottle,
                "parameters": [
                    {
                        "name": "cap_mass",
                        "value": 0.02,
                        "uncertainty": {
                            "type": "normal",
                            "params": {"loc": 0.02, "scale": 0.002},
                        },
                    }
                ],
            },
        )
        refused = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "bottle",
                "type": "product",
                "amount": 0.5,
                "formula": "cap_mass * 25",
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
                "uncertainty": {"type": "normal", "params": {"loc": 0.5, "scale": 0.05}},
            },
        )
        assert refused["error"] == "invalid"
        message = str(refused["message"])
        assert "reads the uncertain parameters ['cap_mass']" in message
        assert "an amount takes one spread: remove one of them" in message


async def test_the_words_survive_a_read_and_its_log_entry(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        made = (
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
        ).structured_content
        assert made["value"]["treats_waste"] is True
        logged = (
            await client.call_tool("get_product_system_log", {"product_system_id": bottle})
        ).structured_content["items"]
        added_process = next(
            c
            for entry in logged
            for c in entry["changes"]
            if c["entity"] == "process" and c["op"] == "add"
        )
        assert added_process["after"]["treats_waste"] is True
        changed = (
            await client.call_tool(
                "update_process",
                {"product_system_id": bottle, "code": "sink", "treats_waste": False},
            )
        ).structured_content
        assert changed["value"]["treats_waste"] is False
        field = next(c for c in changed["entry"]["changes"] if c["field"] == "treats_waste")
        assert (field["before"], field["after"]) == (True, False)
        await _process(client, bottle, "maker", "kilogram")
        waste = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": bottle,
                    "code": "maker",
                    "type": "waste",
                    "amount": 8.0,
                    "avoided": True,
                    "input": {
                        "kind": "background",
                        "database": FIXTURE_DB,
                        "id": CODES["landfill"],
                    },
                },
            )
        ).structured_content
        assert waste["value"]["type"] == "waste" and waste["value"]["avoided"] is True
        logged = (
            await client.call_tool("get_product_system_log", {"product_system_id": bottle})
        ).structured_content["items"]
        added_exchange = next(
            c
            for entry in logged
            for c in entry["changes"]
            if c["entity"] == "exchange" and c["op"] == "add" and c["id"] == waste["value"]["id"]
        )
        assert added_exchange["after"]["type"] == "waste"
        assert added_exchange["after"]["avoided"] is True
        patched = (
            await client.call_tool(
                "update_exchange",
                {
                    "product_system_id": bottle,
                    "exchange_id": waste["value"]["id"],
                    "avoided": False,
                },
            )
        ).structured_content
        assert patched["value"]["avoided"] is False
        avoided_change = next(c for c in patched["entry"]["changes"] if c["field"] == "avoided")
        assert (avoided_change["before"], avoided_change["after"]) == (True, False)
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content["value"]
        assert next(p for p in whole["processes"] if p["code"] == "sink")["treats_waste"] is False
        exchange = next(
            e for p in whole["processes"] for e in p["exchanges"] if e["id"] == waste["value"]["id"]
        )
        assert exchange["type"] == "waste" and exchange["avoided"] is False


async def test_exchange_types_must_agree_through_the_tools(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _process(client, bottle, "maker", "kilogram")
        product = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "maker",
                "type": "product",
                "amount": 1.0,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["landfill"]},
            },
        )
        assert product["error"] == "invalid"
        assert "'scrap metal, to landfill' treats waste" in str(product["message"])
        assert "type waste" in str(product["message"])
        waste = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "maker",
                "type": "waste",
                "amount": 1.0,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
            },
        )
        assert waste["error"] == "invalid"
        assert "'steel production' makes a product" in str(waste["message"])
        assert "type product" in str(waste["message"])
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
                "reference_product": "aluminium",
            },
        )
        foreground = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "maker",
                "type": "product",
                "amount": 1.0,
                "input": {"kind": "foreground", "code": "burn"},
            },
        )
        assert "'Combustion of magazines' treats waste" in str(foreground["message"])
        assert "type waste" in str(foreground["message"])
        product = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "maker",
                "type": "waste",
                "amount": 1.0,
                "input": {"kind": "foreground", "code": "mine"},
            },
        )
        assert "'aluminium scrap, new' makes a product" in str(product["message"])
        assert "type product" in str(product["message"])
        part = (
            await client.call_tool(
                "create_product_system", {"name": "part", "database": FIXTURE_DB}
            )
        ).structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": part,
                "code": "part",
                "name": "part process",
                "unit": "kilogram",
                "reference_product": "part product",
                "treats_waste": True,
            },
        )
        await client.call_tool(
            "update_product_system", {"product_system_id": part, "reference_process": "part"}
        )
        whole = (
            await client.call_tool(
                "create_product_system", {"name": "whole", "database": FIXTURE_DB}
            )
        ).structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": whole,
                "code": "whole",
                "name": "whole",
                "unit": "kilogram",
                "reference_product": "whole",
            },
        )
        await client.call_tool(
            "update_product_system", {"product_system_id": whole, "reference_process": "whole"}
        )
        linked = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": whole,
                "code": "whole",
                "type": "product",
                "amount": 1.0,
                "input": {"kind": "system", "product_system_id": part},
            },
        )
        assert "'part' treats waste" in str(linked["message"])
        assert "part process" not in str(linked["message"])


async def test_update_exchange_refuses_a_sign_and_an_avoided_word_on_production(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        made = (
            await client.call_tool(
                "create_process",
                {
                    "product_system_id": bottle,
                    "code": "maker",
                    "name": "maker",
                    "unit": "kilogram",
                    "reference_product": "maker",
                },
            )
        ).structured_content["value"]
        production = made["exchanges"][0]["id"]
        avoided = await _error(
            client,
            "update_exchange",
            {"product_system_id": bottle, "exchange_id": production, "avoided": True},
        )
        assert avoided["error"] == "invalid"
        assert "avoided marks a product or a waste" in str(avoided["message"])
        negative = await _error(
            client,
            "update_exchange",
            {"product_system_id": bottle, "exchange_id": production, "amount": -5.0},
        )
        assert negative["error"] == "invalid"
        assert "a production amount is positive" in str(negative["message"])
        assert "treats_waste" in str(negative["message"])
        assert "maker (maker)" in str(negative["message"])


async def test_a_refused_new_exchange_names_its_name_and_process_without_an_id(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _process(client, bottle, "maker", "kilogram")
        exchange = await _error(
            client,
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "maker",
                "type": "product",
                "amount": -1.0,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
            },
        )
        process = await _error(
            client,
            "create_process",
            {
                "product_system_id": bottle,
                "code": "dye",
                "name": "dyeing",
                "unit": "kilogram",
                "reference_product": "dye",
                "production_amount": -1.0,
            },
        )
    for message, named, remedy in (
        (str(exchange["message"]), "steel (maker)", "an amount is positive"),
        (str(process["message"]), "dye (dyeing)", "a production amount is positive"),
    ):
        assert named in message and remedy in message
        assert not re.search(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", message
        )


async def test_rebase_links_refuses_a_supplier_that_became_a_treatment(
    full_server: FastMCP,
) -> None:
    async with Client(full_server) as client:
        part = (
            await client.call_tool(
                "create_product_system", {"name": "part", "database": FIXTURE_DB}
            )
        ).structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": part,
                "code": "part",
                "name": "part",
                "unit": "unit",
                "reference_product": "part",
            },
        )
        await client.call_tool(
            "update_product_system", {"product_system_id": part, "reference_process": "part"}
        )
        whole = (
            await client.call_tool(
                "create_product_system", {"name": "whole", "database": FIXTURE_DB}
            )
        ).structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": whole,
                "code": "whole",
                "name": "whole",
                "unit": "unit",
                "reference_product": "whole",
            },
        )
        await client.call_tool(
            "update_product_system", {"product_system_id": whole, "reference_process": "whole"}
        )
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": whole,
                "code": "whole",
                "type": "product",
                "amount": 1.0,
                "input": {"kind": "system", "product_system_id": part},
            },
        )
        await client.call_tool(
            "update_process",
            {"product_system_id": part, "code": "part", "treats_waste": True},
        )
        refused = await _error(client, "rebase_links", {"product_system_id": whole})
        assert refused["error"] == "invalid"
        assert "part" in str(refused["message"]) and "type waste" in str(refused["message"])
