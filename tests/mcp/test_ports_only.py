from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from pathlib import Path

import pytest
from fastmcp import Client

from ecosemantic.conformance.data import CODES, FIXTURE_DB
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import state_of
from ecosemantic.ports.reports import (
    ComparisonBlock,
    NamedGroup,
    ReportDocument,
    SourceRef,
    SourceTableBlock,
)
from tests.memory_background import MemoryInventory


async def test_a_positive_input_to_a_treatment_is_named_by_the_write_and_every_calculation(
    ports_only: ServerContext,
) -> None:
    treating = dataclasses.replace(ports_only, inventory=MemoryInventory({CODES["steel"]}))
    steel = {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]}
    async with Client(build_server(treating)) as client:
        created = await client.call_tool(
            "create_product_system", {"name": "cup", "database": FIXTURE_DB}
        )
        system_id = created.structured_content["value"]["id"]
        cup = {"code": "cup", "name": "cup", "unit": "kilogram", "reference_product": "cup"}
        await client.call_tool("create_process", {"product_system_id": system_id, **cup})
        await client.call_tool(
            "update_product_system", {"product_system_id": system_id, "reference_process": "cup"}
        )
        sent = await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "code": "cup",
                "type": "product",
                "amount": 0.5,
                "input": steel,
            },
        )
        issues = sent.structured_content["consequences"]["issues"]
        [issue] = [i for i in issues if i["case"] == "treatments_take_waste"]
        assert issue["code"] == "treatment_runs_backwards" and issue["process_codes"] == ["cup"]
        methods = await client.call_tool(
            "search_methods", {"database": FIXTURE_DB, "query": "climate"}
        )
        method_id = methods.structured_content["items"][0]["id"]
        factors = await client.call_tool(
            "list_factors", {"database": FIXTURE_DB, "method_id": method_id}
        )
        assert [factor["name"] for factor in factors.structured_content["items"]] == [
            "Carbon dioxide, fossil",
            "Methane, fossil",
        ]
        scored = await client.call_tool(
            "calculate_impact", {"product_system_id": system_id, "method_id": method_id}
        )
        [named] = scored.structured_content["value"]["treatments_run_backwards"]
        assert named.startswith("cup · ") and named.endswith(" at 0.5")
        for by in ("process", "path", "flow"):
            decomposed = await client.call_tool(
                "contribution_analysis",
                {"product_system_id": system_id, "by": by, "method_id": method_id},
            )
            assert decomposed.structured_content["value"]["treatments_run_backwards"] == [named]
        listed = await client.call_tool("calculate_inventory", {"product_system_id": system_id})
        assert listed.structured_content["treatments_run_backwards"] == [named]
        exchange_id = sent.structured_content["value"]["id"]
        negated = await client.call_tool(
            "update_exchange",
            {"product_system_id": system_id, "exchange_id": exchange_id, "amount": -0.5},
        )
        cases = {i["case"] for i in negated.structured_content["consequences"]["issues"]}
        assert "treatments_take_waste" not in cases


async def test_every_tool_composes_over_the_ports_alone(
    ports_only: ServerContext, tmp_path: Path
) -> None:
    async with Client(build_server(ports_only)) as client:
        created = await client.call_tool(
            "create_product_system", {"name": "cup", "database": FIXTURE_DB}
        )
        system_id = created.structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": system_id,
                "code": "cup",
                "name": "cup",
                "unit": "kilogram",
                "reference_product": "cup",
            },
        )
        await client.call_tool(
            "update_product_system", {"product_system_id": system_id, "reference_process": "cup"}
        )
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "code": "cup",
                "type": "product",
                "amount": 0.5,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
            },
        )
        methods = await client.call_tool(
            "search_methods", {"database": FIXTURE_DB, "query": "climate"}
        )
        method_id = methods.structured_content["items"][0]["id"]
        scored = await client.call_tool(
            "calculate_impact", {"product_system_id": system_id, "method_id": method_id}
        )
        assert scored.structured_content["value"]["scores"][0]["value"] == pytest.approx(1.39)
        bundle = tmp_path / "cup.zip"
        await client.call_tool(
            "export_product_system", {"product_system_id": system_id, "path": str(bundle)}
        )
        await client.call_tool("delete_product_system", {"product_system_id": system_id})
        back = await client.call_tool("import_product_system", {"path": str(bundle)})
        assert back.structured_content["value"]["id"] == system_id
        log = await client.call_tool("get_product_system_log", {"product_system_id": system_id})
        assert [e["source"] for e in log.structured_content["items"]] == ["import"]
        runs = await client.call_tool("list_runs", {"product_system_id": system_id})
        assert runs.structured_content["value"] == []


async def test_the_install_tools_run_on_the_doubles(ports_only: ServerContext) -> None:
    async with Client(build_server(ports_only)) as client:
        sources = await client.call_tool("list_sources", {})
        assert [source["name"] for source in sources.structured_content["value"]] == ["uslci"]
        posted = await client.call_tool("install_database", {"source": "uslci"})
        install_id = posted.structured_content["value"]["id"]
        one = await client.call_tool("get_install", {"install_id": install_id})
        assert one.structured_content["value"]["pid"] == 4242
        every = await client.call_tool("list_installs", {})
        assert [i["id"] for i in every.structured_content["value"]] == [install_id]
        stopped = await client.call_tool("cancel_install", {"install_id": install_id})
        assert stopped.structured_content["value"]["cancel_requested"] is True
    for task in ports_only.watchers:
        task.cancel()
    await asyncio.gather(*ports_only.watchers, return_exceptions=True)


async def test_the_report_tools_read_a_report_and_compare_over_the_doubles(
    ports_only: ServerContext, cup: tuple[str, str]
) -> None:
    system_id, method_id = cup
    held = await ports_only.storage.get_product_system(uuid.UUID(system_id))
    source = SourceRef(alias="cup", product_system_id=held.id, content_hash=state_of(held))
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Cup",
        sources=[source],
        groups=[
            NamedGroup(
                id="findings",
                title="Findings",
                blocks=[
                    ComparisonBlock(id="scores", aliases=["cup"], method_ids=[method_id]),
                    SourceTableBlock(id="pinned"),
                ],
            )
        ],
    )
    await ports_only.reports.put_report(document, ports_only.actor, "created", base=None)
    async with Client(build_server(ports_only)) as client:
        impact = await client.call_tool(
            "calculate_impact", {"product_system_id": system_id, "method_id": method_id}
        )
        read = await client.call_tool("get_report", {"report_id": str(document.id)})
        compared = await client.call_tool(
            "compare_product_systems",
            {"sources": [source.model_dump(mode="json")], "method_ids": [method_id]},
        )
    scored = impact.structured_content["value"]["scores"][0]["value"]
    hydrated = read.structured_content["value"]
    assert [one["state"] for one in hydrated["sources"]] == ["ok"]
    assert hydrated["blocks"]["scores"]["rows"][0]["cells"][0] == pytest.approx(scored)
    assert hydrated["blocks"]["pinned"]["state"] == "ok"
    table = compared.structured_content["value"]["table"]
    assert table["rows"][0]["cells"][0] == pytest.approx(scored)
    assert compared.structured_content["value"]["sources"][0]["name"] == "cup"


async def test_the_report_tools_write_and_export_a_report_over_the_doubles(
    ports_only: ServerContext, cup: tuple[str, str], tmp_path: Path
) -> None:
    system_id, method_id = cup
    async with Client(build_server(ports_only)) as client:
        impact = await client.call_tool(
            "calculate_impact", {"product_system_id": system_id, "method_id": method_id}
        )
        made = await client.call_tool("create_report", {"title": "Cup report"})
        report_id = made.structured_content["value"]["id"]
        await client.call_tool(
            "create_report_source",
            {"report_id": report_id, "alias": "cup", "product_system_id": system_id},
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "comparison_matrix",
                    "id": "scores",
                    "aliases": ["cup"],
                    "method_ids": [method_id],
                },
            },
        )
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": f"The cup scores {{{{score:cup:{method_id}}}}}.",
                },
            },
        )
        assert placed.structured_content["value"]["check"]["staleness"] == "none"
        read = await client.call_tool("get_report", {"report_id": report_id})
        target = tmp_path / "cup.json"
        exported = await client.call_tool(
            "export_report",
            {"report_id": report_id, "path": str(target), "format": "json"},
        )
        assert exported.structured_content["value"]["seq"] == 5
        rebased = await client.call_tool("rebase_report_sources", {"report_id": report_id})
        assert [one["alias"] for one in rebased.structured_content["value"]["sources"]] == ["cup"]
        await client.call_tool("delete_report", {"report_id": report_id})
        restored = await client.call_tool("restore_report", {"report_id": report_id})
        assert restored.structured_content["value"]["id"] == report_id
        await client.call_tool("delete_report", {"report_id": report_id})
        await client.call_tool("delete_report", {"report_id": report_id, "for_good": True})
        every = await client.call_tool("list_reports", {})
    value = read.structured_content["value"]
    scored = impact.structured_content["value"]["scores"][0]["value"]
    assert value["blocks"]["scores"]["rows"][0]["cells"][0] == pytest.approx(scored)
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == 1
    assert every.structured_content["value"] == []
