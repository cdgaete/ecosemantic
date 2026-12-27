from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from ecosemantic.conformance.data import CODES, FIXTURE_DB, GWP
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import Method, method_id, state_of
from ecosemantic.model.refs import BackgroundRef, DemandItem
from ecosemantic.ports.reports import (
    ComparisonBlock,
    NamedGroup,
    ReportDocument,
    SourceRef,
    SourceTableBlock,
)
from ecosemantic.ports.types import Score, System
from tests.memory_background import MemoryInventory

GWP_ID = method_id(" > ".join(GWP))


class _CreditingCalculation:
    def __init__(self, inner: object, ref_id: str, value: float) -> None:
        self.inner = inner
        self.ref_id = ref_id
        self.value = value
        self.score_calls = 0

    async def score(self, system: System, demand: list[DemandItem], method: Method) -> Score:
        if (
            system.product_system is None
            and len(demand) == 1
            and isinstance(demand[0].ref, BackgroundRef)
            and demand[0].ref.id == self.ref_id
        ):
            self.score_calls += 1
            return Score(value=self.value, unit=method.unit, method_id=method.id)
        return await self.inner.score(system, demand, method)

    async def scores(
        self, system: System, demand: list[DemandItem], methods: list[Method]
    ) -> list[Score]:
        if (
            system.product_system is None
            and len(demand) == 1
            and isinstance(demand[0].ref, BackgroundRef)
            and demand[0].ref.id == self.ref_id
        ):
            self.score_calls += 1
            return [
                Score(value=self.value, unit=method.unit, method_id=method.id) for method in methods
            ]
        return await self.inner.scores(system, demand, methods)

    def __getattr__(self, name: str) -> object:
        return getattr(self.inner, name)


async def _plant(client: Client, name: str, *, avoided: bool) -> str:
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
    await client.call_tool(
        "create_exchange",
        {
            "product_system_id": system_id,
            "code": "plant",
            "type": "waste",
            "amount": 8.0,
            "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["landfill"]},
        },
    )
    if avoided:
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "code": "plant",
                "type": "product",
                "avoided": True,
                "amount": 100.0,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["elec"]},
            },
        )
    return system_id


async def test_credit_inside_names_a_treatment_below_zero_only_beside_avoided_and_one_method(
    ports_only: ServerContext,
) -> None:
    method = await ports_only.inventory.resolve_method(FIXTURE_DB, GWP_ID)
    landfill = BackgroundRef(database=FIXTURE_DB, id=CODES["landfill"])
    fixture_score = await ports_only.calculation.score(
        System(database=FIXTURE_DB), [DemandItem(ref=landfill, amount=1.0)], method
    )
    assert fixture_score.value > 0
    negative = _CreditingCalculation(ports_only.calculation, CODES["landfill"], -1.4)
    crediting = dataclasses.replace(ports_only, calculation=negative)
    async with Client(build_server(crediting)) as client:
        system_id = await _plant(client, "credited", avoided=True)
        impact = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": system_id, "method_id": GWP_ID}
            )
        ).structured_content["value"]
        decomposed = (
            await client.call_tool(
                "contribution_analysis",
                {"product_system_id": system_id, "method_id": GWP_ID},
            )
        ).structured_content["value"]
        plain = await _plant(client, "plain", avoided=False)
        negative.score_calls = 0
        plain_impact = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": plain, "method_id": GWP_ID}
            )
        ).structured_content["value"]
        assert negative.score_calls == 0
        negative.score_calls = 0
        family = (
            await client.call_tool(
                "calculate_impact",
                {"product_system_id": system_id, "impact_method": "gwp"},
            )
        ).structured_content["value"]
        assert negative.score_calls == 1
    expected = ["plant · scrap metal, to landfill at -1.4 kg CO2-Eq per kilogram"]
    assert family["credit_inside"] == expected
    assert impact["credit_inside"] == expected
    assert decomposed["credit_inside"] == expected
    assert plain_impact["credit_inside"] == []
    positive = _CreditingCalculation(ports_only.calculation, CODES["landfill"], 1.4)
    above = dataclasses.replace(ports_only, calculation=positive)
    async with Client(build_server(above)) as client:
        value = (
            await client.call_tool(
                "calculate_impact", {"product_system_id": system_id, "method_id": GWP_ID}
            )
        ).structured_content["value"]
    assert value["credit_inside"] == [] and positive.score_calls == 1


async def test_inventory_names_no_credits_inside_and_comparison_labels_them(
    ports_only: ServerContext,
) -> None:
    negative = _CreditingCalculation(ports_only.calculation, CODES["landfill"], -1.4)
    crediting = dataclasses.replace(ports_only, calculation=negative)
    async with Client(build_server(crediting)) as client:
        system_id = await _plant(client, "credited", avoided=True)
        negative.score_calls = 0
        inventory = await client.call_tool("calculate_inventory", {"product_system_id": system_id})
        assert negative.score_calls == 0
        comparison = await client.call_tool(
            "compare_product_systems",
            {
                "sources": [
                    {
                        "alias": "credit",
                        "label": "Credited",
                        "product_system_id": system_id,
                    }
                ],
                "method_ids": [GWP_ID],
            },
        )
    inventory_body = (inventory.meta or {})["ecosemantic/panel"]["body"]
    assert inventory_body["warnings"] == []
    comparison_body = (comparison.meta or {})["ecosemantic/panel"]["body"]
    assert comparison_body["warnings"] == [
        "Credited: plant · scrap metal, to landfill at -1.4 kg CO2-Eq per kilogram already "
        "credits what it recovers: beside an avoided product of the same process the credit may "
        "be counted twice."
    ]


async def test_a_waste_to_a_treatment_is_taken_and_a_negative_amount_is_refused(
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
                "type": "waste",
                "amount": 0.5,
                "input": steel,
            },
        )
        issues = sent.structured_content["consequences"]["issues"]
        assert "words_agree" not in {i["case"] for i in issues}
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
        assert scored.structured_content["value"]["scores"][0]["value"] is not None
        for by in ("process", "path", "flow"):
            decomposed = await client.call_tool(
                "contribution_analysis",
                {"product_system_id": system_id, "by": by, "method_id": method_id},
            )
            assert decomposed.structured_content["value"]["total"]["value"] is not None
        listed = await client.call_tool("calculate_inventory", {"product_system_id": system_id})
        assert listed.structured_content["items"] is not None
        exchange_id = sent.structured_content["value"]["id"]
        with pytest.raises(ToolError, match="an amount is positive"):
            await client.call_tool(
                "update_exchange",
                {"product_system_id": system_id, "exchange_id": exchange_id, "amount": -0.5},
            )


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
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == 2
    assert every.structured_content["value"] == []


async def test_the_template_tools_run_over_the_doubles(
    ports_only: ServerContext, cup: tuple[str, str]
) -> None:
    system_id, method_id = cup
    async with Client(build_server(ports_only)) as client:
        made = await client.call_tool(
            "create_report_template",
            {
                "name": "Firm",
                "outline": {
                    "methods": ["gwp: Climate change"],
                    "groups": [
                        {
                            "id": "findings",
                            "title": "Findings",
                            "description": "",
                            "place": "section",
                            "entries": [{"kind": "source_table", "id": "sources"}],
                        }
                    ],
                },
            },
        )
        template_id = made.structured_content["value"]["id"]
        listed = await client.call_tool("list_report_templates", {})
        one = await client.call_tool("get_report_template", {"template_id": template_id})
        changed = await client.call_tool(
            "update_report_template",
            {"template_id": template_id, "description": "Two"},
        )
        report = await client.call_tool(
            "create_report", {"title": "Cup report", "template": template_id}
        )
        report_id = report.structured_content["value"]["id"]
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "cup",
                "product_system_id": system_id,
            },
        )
        sections = await client.call_tool(
            "add_template_sections",
            {"report_id": report_id, "method_ids": [method_id]},
        )
    assert [row["id"] for row in listed.structured_content["value"]] == [template_id]
    assert one.structured_content["value"]["document"]["name"] == "Firm"
    assert changed.structured_content["value"]["description"] == "Two"
    assert report.structured_content["value"]["template"]["id"] == template_id
    assert [entry["block_id"] for entry in sections.structured_content["value"]["placed"]] == [
        "sources"
    ]


async def test_an_impact_draws_its_panel_over_the_doubles(
    ports_only: ServerContext, cup: tuple[str, str]
) -> None:
    system_id, method_id = cup
    async with Client(build_server(ports_only)) as client:
        impact = await client.call_tool(
            "calculate_impact", {"product_system_id": system_id, "method_id": method_id}
        )
        background = await client.call_tool(
            "calculate_impact",
            {
                "product_system_id": system_id,
                "method_id": method_id,
                "demand": [
                    {
                        "ref": {
                            "kind": "background",
                            "database": FIXTURE_DB,
                            "id": CODES["steel"],
                        },
                        "amount": 1.5,
                    }
                ],
            },
        )
    body = (impact.meta or {})["ecosemantic/panel"]["body"]
    assert body["title"] == "cup"
    assert body["facts"] == [
        "per 1 kilogram cup",
        "Base case",
        "Method: gwp Climate change",
        f"Database: {FIXTURE_DB}",
    ]
    assert body["headline"] == {"printed": "1.49", "unit": "kg CO2-Eq"}
    assert body["charts"] == []
    assert body["warnings"] == []
    other = (background.meta or {})["ecosemantic/panel"]["body"]
    assert other["facts"][0] == "per 1.5 kilogram steel"
    assert other["headline"] == {"printed": "4.17", "unit": "kg CO2-Eq"}


async def test_contribution_inventory_and_comparison_draw_over_the_doubles(
    ports_only: ServerContext, cup: tuple[str, str]
) -> None:
    system_id, method_id = cup
    async with Client(build_server(ports_only)) as client:
        contribution = await client.call_tool(
            "contribution_analysis",
            {"product_system_id": system_id, "method_id": method_id, "by": "process"},
        )
        inventory = await client.call_tool("calculate_inventory", {"product_system_id": system_id})
        comparison = await client.call_tool(
            "compare_product_systems",
            {
                "sources": [
                    {"alias": "a", "product_system_id": system_id},
                    {"alias": "b", "product_system_id": system_id},
                ],
                "method_ids": [method_id],
            },
        )
    contribution_body = (contribution.meta or {})["ecosemantic/panel"]["body"]
    assert contribution_body["title"] == "cup"
    assert contribution_body["facts"] == [
        "per 1 kilogram cup",
        "Base case",
        "Method: gwp Climate change",
        f"Database: {FIXTURE_DB}",
    ]
    inventory_body = (inventory.meta or {})["ecosemantic/panel"]["body"]
    assert inventory_body["title"] == "cup"
    assert inventory_body["facts"] == [
        "per 1 kilogram cup",
        "Base case",
        "Every elementary flow",
        "by compartment, then name",
        f"Database: {FIXTURE_DB}",
    ]
    comparison_body = (comparison.meta or {})["ecosemantic/panel"]["body"]
    assert comparison_body["title"] == "Comparison of 2 cases"
    assert comparison_body["facts"][0] == "against cup (a)"
    assert comparison_body["facts"][-1] == f"Database: {FIXTURE_DB}"
