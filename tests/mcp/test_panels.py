from __future__ import annotations

import dataclasses
import json
import uuid
from importlib import resources
from importlib.metadata import version
from typing import cast
from urllib.parse import parse_qs, urlsplit

import pytest
from fastmcp import Client
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from mcp.types import CallToolRequestParams

from ecosemantic.compute.reports import (
    DIGITS,
    Comparison,
    HydratedSource,
    HydratedTable,
    TableColumn,
    TableRow,
)
from ecosemantic.compute.results import ImpactResult
from ecosemantic.compute.words import printed_number
from ecosemantic.conformance.data import CODES, FIXTURE_DB, GWP
from ecosemantic.conformance.systems import fixture_system, frame_system, widget_linking
from ecosemantic.mcp.calls import Read
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.direct import run_tool
from ecosemantic.mcp.door import ENGINE_DOOR
from ecosemantic.mcp.drawings import Drawing, drawn, result_words
from ecosemantic.mcp.envelopes import Answer
from ecosemantic.mcp.panels import CARRIED_BY, PANELS, html
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import Case, Method, ProductSystem, method_id, state_of
from ecosemantic.model.refs import Database, DemandItem, ForegroundRef
from ecosemantic.package.reports import StoredReports
from ecosemantic.ports.reports import ReportSummary
from tests.memory_reports import MemoryReportRecords
from tests.memory_storage import MemoryStorage

GWP_ID = method_id(" > ".join(GWP))
CARRIERS = {tool: name for name, tool in CARRIED_BY.items()}
COMMON = (resources.files("ecosemantic.mcp") / "panels" / "common.js").read_text(encoding="utf-8")


class Keeps(Middleware):
    """A middleware inside the drawing that puts its own entry beside the panel's."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        result = await call_next(context)
        result.meta = {**(result.meta or {}), "kept": "yes"}
        return result


class CountingStorage:
    """A store that counts how many product systems are read."""

    def __init__(self, inner: MemoryStorage) -> None:
        self.inner = inner
        self.reads = 0

    async def get_product_system(self, system_id: uuid.UUID) -> ProductSystem:
        self.reads += 1
        return await self.inner.get_product_system(system_id)

    def __getattr__(self, name: str) -> object:
        return getattr(self.inner, name)


def fresh_reports(context: ServerContext) -> ServerContext:
    """The fixture context with a report store of its own."""
    return dataclasses.replace(context, reports=StoredReports(MemoryReportRecords()))


async def test_each_carried_tool_writes_its_panel_into_meta_and_keeps_what_meta_held(
    context: ServerContext, fixture_system_stored: ProductSystem, varied: uuid.UUID
) -> None:
    isolated = fresh_reports(context)
    stored = await isolated.storage.get_product_system(fixture_system_stored.id)
    changed = await isolated.storage.get_product_system(varied)
    system = f"widget (product system {stored.id}, hash {state_of(stored)})"
    changed_system = f"widget_varied (product system {varied}, hash {state_of(changed)})"
    server = build_server(isolated)
    server.add_middleware(Keeps())
    async with Client(server) as client:
        report = await client.call_tool("create_report", {"title": "Portfolio"})
        report_id = str(report.structured_content["value"]["id"])
        cases: list[tuple[str, dict[str, object], str | None]] = [
            (
                "calculate_impact",
                {"product_system_id": str(stored.id), "method_id": GWP_ID},
                f"the impact of {system} by gwp > climate change > GWP100, case Base case",
            ),
            (
                "calculate_impact",
                {"product_system_id": str(stored.id), "impact_method": "gwp"},
                f"the impact of {system} by gwp > climate change > GWP100, case Base case",
            ),
            (
                "calculate_impact",
                {
                    "product_system_id": str(varied),
                    "method_id": GWP_ID,
                    "variants": ["half"],
                },
                f"the impact of {changed_system} by gwp > climate change > GWP100, case "
                "Base case, half",
            ),
            (
                "contribution_analysis",
                {
                    "product_system_id": str(varied),
                    "method_id": GWP_ID,
                    "by": "process",
                    "variant": "half",
                },
                f"the contribution by process to the impact of {changed_system} by "
                "gwp > climate change > GWP100, case half",
            ),
            (
                "calculate_inventory",
                {"product_system_id": str(varied), "variant": "half"},
                f"the inventory of {changed_system}, case half",
            ),
            (
                "compare_product_systems",
                {
                    "sources": [
                        {
                            "alias": "first",
                            "product_system_id": str(stored.id),
                            "content_hash": state_of(stored),
                        },
                        {
                            "alias": "second",
                            "product_system_id": str(varied),
                            "content_hash": state_of(changed),
                        },
                    ],
                    "method_ids": [GWP_ID],
                },
                "the comparison by gwp > climate change > GWP100 of "
                f"widget (product system {stored.id}, hash {state_of(stored)}, case Base case); "
                f"widget_varied (product system {varied}, hash {state_of(changed)}, "
                "case Base case)",
            ),
            ("get_report", {"report_id": report_id}, None),
        ]
        for name, arguments, expected in cases:
            result = await client.call_tool(name, arguments)
            meta = result.meta or {}
            assert meta["kept"] == "yes", name
            panel = meta["ecosemantic/panel"]
            assert panel["place"] == "This computer", name
            assert panel["reports"] is True, name
            assert panel["result"] == expected, name
            if name == "get_report":
                assert panel["body"] is None, name
            else:
                assert isinstance(panel["body"], dict), name
            assert panel["again"] is None, name
            assert result.structured_content == await run_tool(server, isolated, name, arguments)
            assert len(result.content) == 1, name
            assert json.loads(result.content[0].text) == result.structured_content, name


async def test_a_tool_no_panel_carries_answers_no_panel_and_a_refused_call_neither(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    isolated = fresh_reports(context)
    async with Client(build_server(isolated)) as client:
        plain = await client.call_tool("list_databases", {})
        refused = await client.call_tool(
            "calculate_inventory",
            {"product_system_id": str(uuid.uuid4())},
            raise_on_error=False,
        )
    assert "ecosemantic/panel" not in (plain.meta or {})
    assert "ecosemantic/panel" not in (refused.meta or {})
    assert refused.is_error


async def test_a_panel_names_whether_its_door_keeps_reports(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    isolated = fresh_reports(context)
    arguments = {"product_system_id": str(fixture_system_stored.id)}
    async with Client(build_server(isolated)) as client:
        before = await client.call_tool("calculate_inventory", arguments)
        await client.call_tool("create_report", {"title": "Portfolio"})
        after = await client.call_tool("calculate_inventory", arguments)
    assert (before.meta or {})["ecosemantic/panel"]["reports"] is True
    assert (after.meta or {})["ecosemantic/panel"]["reports"] is True


async def test_an_impact_of_several_categories_names_its_family(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    gwp = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    water = Method.of(("fixture", "gwp", "water use", "m3"), "m3", direction=None, caveat=None)
    answer = Answer[ImpactResult](
        value=ImpactResult(
            product_system="widget",
            product_system_id=fixture_system_stored.id,
            at_hash="abc",
            database=fixture_system_stored.database,
            methods=[gwp, water],
            scores=[],
            demand=[],
            credit_loops=[],
        )
    )
    said = result_words(answer, [])
    assert said == (
        f"the impact of widget (product system {fixture_system_stored.id}, hash abc) by gwp, "
        "case Base case"
    )


async def test_a_result_words_answer_of_another_type_raises_naming_it(
    context: ServerContext,
) -> None:
    with pytest.raises(RuntimeError, match="str"):
        result_words("plain", [])
    with pytest.raises(RuntimeError, match="str"):
        result_words(Answer[str](value="plain"), [])


async def test_a_drawing_of_another_answer_raises_naming_it(
    context: ServerContext,
) -> None:
    with pytest.raises(RuntimeError, match="str"):
        await drawn("plain", {}, [], context)
    with pytest.raises(RuntimeError, match="str"):
        await drawn(Answer[str](value="plain"), {}, [], context)


@pytest.mark.parametrize(
    ("demand", "per", "score", "printed"),
    [
        (None, "per 1 unit widget", 4.158, "4.16"),
        (
            [{"ref": {"kind": "foreground", "code": "widget"}, "amount": 2.0}],
            "per 2 unit widget",
            8.316,
            "8.32",
        ),
        (
            [
                {
                    "ref": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
                    "amount": 1.5,
                }
            ],
            "per 1.5 kilogram steel",
            4.17,
            "4.17",
        ),
        (
            [
                {
                    "ref": {"kind": "background", "database": FIXTURE_DB, "id": CODES["landfill"]},
                    "amount": 0.5,
                }
            ],
            "per 0.5 kilogram scrap metal treated",
            0.7,
            "0.700",
        ),
        (
            [
                {"ref": {"kind": "foreground", "code": "widget"}, "amount": 1.0},
                {
                    "ref": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
                    "amount": 1.0,
                },
            ],
            "per 1 unit widget and 1 kilogram steel",
            6.938,
            "6.94",
        ),
    ],
)
async def test_the_impact_panel_says_its_title_facts_and_headline(
    context: ServerContext,
    fixture_system_stored: ProductSystem,
    demand: list[dict[str, object]] | None,
    per: str,
    score: float,
    printed: str,
) -> None:
    arguments: dict[str, object] = {
        "product_system_id": str(fixture_system_stored.id),
        "method_id": GWP_ID,
    }
    if demand is not None:
        arguments["demand"] = demand
    async with Client(build_server(context)) as client:
        result = await client.call_tool("calculate_impact", arguments)
    value = result.structured_content["value"]
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert value["scores"][0]["value"] == pytest.approx(score)
    assert body["title"] == "widget"
    assert body["facts"] == [
        per,
        "Base case",
        "Method: gwp Climate change",
        f"Database: {FIXTURE_DB}",
    ]
    assert body["headline"] == {"printed": printed, "unit": "kg CO2-Eq"}
    assert body["warnings"] == []
    assert body["charts"] == []
    assert body["rows"] == []
    assert body["notes"] == []


async def test_the_impact_panel_warns_of_a_loop_holding_a_credit(
    context: ServerContext, credited_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        result = await client.call_tool(
            "calculate_impact",
            {"product_system_id": str(credited_stored.id), "method_id": GWP_ID},
        )
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert body["warnings"] == [
        "The loop through frame, widget holds a credit; whether it delivers what it makes is "
        "not checked."
    ]


async def test_the_impact_panel_warns_that_a_linked_system_changed(
    context: ServerContext,
) -> None:
    frame = frame_system().model_copy(deep=True, update={"id": uuid.uuid4()})
    await context.storage.put_product_system(frame, context.actor, "created")
    stored_frame = await context.storage.get_product_system(frame.id)
    widget = widget_linking(stored_frame).model_copy(
        deep=True,
        update={"id": uuid.uuid4(), "name": "widget_linking_changed"},
    )
    await context.storage.put_product_system(widget, context.actor, "created")
    changed = stored_frame.model_copy(deep=True)
    changed.process("frame").exchanges[1].amount = 3.0
    await context.storage.put_product_system(changed, context.actor, "edited")
    async with Client(build_server(context)) as client:
        result = await client.call_tool(
            "calculate_impact",
            {"product_system_id": str(widget.id), "method_id": GWP_ID},
        )
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert body["warnings"] == [
        "frame changed after this product system linked it: this result counts the state it "
        "was linked at."
    ]


async def test_a_comparison_asks_the_store_once_for_the_links_of_three_cases(
    context: ServerContext,
) -> None:
    frame = frame_system().model_copy(deep=True, update={"id": uuid.uuid4()})
    await context.storage.put_product_system(frame, context.actor, "created")
    stored_frame = await context.storage.get_product_system(frame.id)
    widget = widget_linking(stored_frame).model_copy(
        deep=True, update={"id": uuid.uuid4(), "name": "widget_linking_cases"}
    )
    await context.storage.put_product_system(widget, context.actor, "created")
    stored_widget = await context.storage.get_product_system(widget.id)
    changed = stored_frame.model_copy(deep=True)
    changed.process("frame").exchanges[1].amount = 3.0
    await context.storage.put_product_system(changed, context.actor, "edited")
    counting = CountingStorage(context.storage)
    counted = dataclasses.replace(context, storage=counting)
    sources = [
        {
            "alias": alias,
            "label": label,
            "product_system_id": str(stored_widget.id),
            "content_hash": state_of(stored_widget),
        }
        for alias, label in (("a", "Alpha"), ("b", "Beta"), ("c", "Gamma"))
    ]
    async with Client(build_server(counted)) as client:
        counting.reads = 0
        result = await client.call_tool(
            "compare_product_systems", {"sources": sources, "method_ids": [GWP_ID]}
        )
    assert counting.reads == 1
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    warning = (
        "frame changed after this product system linked it: this result counts the state it "
        "was linked at."
    )
    assert body["warnings"] == [f"{label}: {warning}" for label in ("Alpha", "Beta", "Gamma")]


async def test_no_calculation_reads_the_store_again_to_draw_its_panel(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    stored = await context.storage.get_product_system(fixture_system_stored.id)
    counting = CountingStorage(context.storage)
    counted = dataclasses.replace(context, storage=counting)
    server = build_server(counted)
    cases: list[tuple[str, dict[str, object], int]] = [
        (
            "calculate_impact",
            {"product_system_id": str(stored.id), "method_id": GWP_ID},
            1,
        ),
        (
            "contribution_analysis",
            {"product_system_id": str(stored.id), "method_id": GWP_ID},
            1,
        ),
        ("calculate_inventory", {"product_system_id": str(stored.id)}, 1),
        (
            "compare_product_systems",
            {
                "sources": [
                    {
                        "alias": "widget",
                        "product_system_id": str(stored.id),
                        "content_hash": state_of(stored),
                    }
                ],
                "method_ids": [GWP_ID],
            },
            0,
        ),
    ]
    async with Client(server) as client:
        for name, arguments, expected in cases:
            counting.reads = 0
            await client.call_tool(name, arguments)
            assert counting.reads == expected, name


class BrokenReports(StoredReports):
    """A report store whose reports cannot be listed."""

    async def list_reports(self, *, deleted: bool = False) -> list[ReportSummary]:
        raise RuntimeError("the reports are damaged")


async def test_a_damaged_report_store_answers_all_four_calculations(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    stored = await context.storage.get_product_system(fixture_system_stored.id)
    broken = dataclasses.replace(context, reports=BrokenReports(MemoryReportRecords()))
    cases = [
        (
            "calculate_impact",
            {"product_system_id": str(stored.id), "method_id": GWP_ID},
        ),
        (
            "contribution_analysis",
            {"product_system_id": str(stored.id), "method_id": GWP_ID},
        ),
        ("calculate_inventory", {"product_system_id": str(stored.id)}),
        (
            "compare_product_systems",
            {
                "sources": [
                    {
                        "alias": "widget",
                        "product_system_id": str(stored.id),
                        "content_hash": state_of(stored),
                    }
                ],
                "method_ids": [GWP_ID],
            },
        ),
    ]
    async with Client(build_server(broken)) as client:
        for name, arguments in cases:
            result = await client.call_tool(name, arguments)
            panel = (result.meta or {})["ecosemantic/panel"]
            assert panel["reports"] is True, name
            assert isinstance(panel["body"], dict), name


async def test_a_drawing_outside_a_call_in_progress_raises() -> None:
    drawing = Drawing(ENGINE_DOOR)

    async def answered(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        return ToolResult(content="ok")

    context = MiddlewareContext(
        message=CallToolRequestParams(name="calculate_inventory", arguments={})
    )
    with pytest.raises(RuntimeError):
        await drawing.on_call_tool(context, answered)


async def test_every_tool_a_panel_is_carried_by_names_it_and_no_other_names_one(
    context: ServerContext,
) -> None:
    async with Client(build_server(context)) as client:
        tools = await client.list_tools()
    for tool in tools:
        ui = (tool.meta or {}).get("ui")
        if tool.name in CARRIERS:
            assert ui is not None and ui["resourceUri"] == PANELS[CARRIERS[tool.name]], tool.name
            assert ui["csp"] == {"connectDomains": [], "resourceDomains": []}
        else:
            assert ui is None, tool.name


async def test_the_resources_are_html_documents_speaking_the_protocol(
    context: ServerContext,
) -> None:
    async with Client(build_server(context)) as client:
        listed = {str(r.uri): r for r in await client.list_resources()}
        for name, uri in PANELS.items():
            assert listed[uri].mime_type == "text/html;profile=mcp-app"
            content = (await client.read_resource(uri))[0]
            assert content.mime_type == "text/html;profile=mcp-app"
            text = content.text
            assert text == html(name), uri
            assert text.lstrip().lower().startswith("<!doctype html>")
            for method in (
                "ui/initialize",
                "ui/notifications/initialized",
                "ui/notifications/tool-result",
                "ui/open-link",
            ):
                assert method in text, (uri, method)
            assert "esc(" in text, uri
            assert "/* common */" not in text, uri
            assert "/* common style */" not in text, uri
            assert "http://" not in text and "https://" not in text, uri
            assert "<script src=" not in text and "<link " not in text


def test_the_shared_style_is_carried_by_the_package_and_every_panel() -> None:
    css = (resources.files("ecosemantic.mcp") / "panels" / "common.css").read_text(encoding="utf-8")
    assert "[hidden] { display: none !important; }" in css
    for name in PANELS:
        document = html(name)
        assert css in document, name
        assert "/* common style */" not in document, name


def test_every_panel_introduces_itself_and_reports_its_size_to_the_host() -> None:
    installed = version("ecosemantic-mcp")
    for name in PANELS:
        document = html(name)
        for held in (
            "protocolVersion: PROTOCOL_VERSION",
            '"2026-01-26"',
            "appInfo: APP_INFO",
            installed,
            "ui/notifications/size-changed",
        ):
            assert held in document, (name, held)
        assert "__ECOSEMANTIC_VERSION__" not in document, name


async def test_each_result_links_to_the_page_that_shows_it(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    bound = dataclasses.replace(context, view_url="http://127.0.0.1:1?token=abc")
    system_id = str(fixture_system_stored.id)
    async with Client(build_server(bound)) as client:
        contributions = await client.call_tool(
            "contribution_analysis", {"product_system_id": system_id, "method_id": GWP_ID}
        )
        impact = await client.call_tool(
            "calculate_impact",
            {
                "product_system_id": system_id,
                "impact_method": "gwp",
                "demand": [{"ref": {"kind": "foreground", "code": "widget"}, "amount": 2.0}],
            },
        )
        inventory = await client.call_tool(
            "calculate_inventory", {"product_system_id": system_id, "limit": 5}
        )
    base = f"http://127.0.0.1:1/systems/{system_id}/results"
    assert contributions.structured_content["view_url"] == (
        f"{base}/processes?method_id={GWP_ID}&token=abc"
    )
    assert impact.structured_content["view_url"] == (
        f"{base}/impact?impact_method=gwp&amount=2.0&token=abc"
    )
    assert inventory.structured_content["view_url"] == f"{base}/inventory?token=abc"


async def test_an_impact_link_carries_one_variants_key_per_name(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    store = MemoryStorage(context.resolver)
    named = fixture_system_stored.model_copy(
        deep=True,
        update={
            "id": uuid.uuid4(),
            "cases": [Case(name="a, b", values={}), Case(name="c", values={})],
        },
    )
    await store.put_product_system(named, context.actor, "created")
    bound = dataclasses.replace(context, view_url="http://127.0.0.1:1?token=abc", storage=store)
    async with Client(build_server(bound)) as client:
        impact = await client.call_tool(
            "calculate_impact",
            {
                "product_system_id": str(named.id),
                "impact_method": "gwp",
                "variants": ["a, b", "c"],
            },
        )
    query = parse_qs(urlsplit(impact.structured_content["view_url"]).query)
    assert query["variants"] == ["a, b", "c"]


async def test_each_panel_says_it_is_a_figure_the_host_fills_from_its_call(
    context: ServerContext,
) -> None:
    async with Client(build_server(context)) as client:
        listed = {str(r.uri): r for r in await client.list_resources()}
    for tool, name in CARRIERS.items():
        description = listed[PANELS[name]].description or ""
        assert "carries no data" in description and tool in description, name


def test_no_panel_asks_through_a_modal_its_host_may_refuse() -> None:
    # a host's sandbox may refuse a modal, so each panel asks in place
    for name in PANELS:
        assert "confirm(" not in html(name), name
    report = html("report")
    assert 'class="ask"' not in report
    assert "data-remove-yes" not in report and "data-remove-no" not in report
    assert "restore_report" in report and "delete_report_block" in report


def test_the_report_panel_draws_a_table_s_notes() -> None:
    document = html("report")
    assert "block.notes" in document
    assert 'class="notes"' in document
    assert ".notes {" in document


def test_the_report_panel_computes_no_place_of_a_chart_from_a_cell() -> None:
    report = html("report")
    for held in ("Math.abs", "Math.max", "function magnitude", "function columnAt"):
        assert held not in report, held


async def test_the_contribution_panel_prints_what_its_structured_content_holds(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        result = await client.call_tool(
            "contribution_analysis",
            {
                "product_system_id": str(fixture_system_stored.id),
                "by": "process",
                "method_id": GWP_ID,
            },
        )
    value = result.structured_content["value"]
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert body["title"] == fixture_system_stored.name
    assert body["facts"] == [
        "per 1 unit widget",
        "Base case",
        "Method: gwp Climate change",
        f"Database: {FIXTURE_DB}",
    ]
    assert body["headline"] == {
        "printed": printed_number(value["total"]["value"], DIGITS, "en"),
        "unit": value["total"]["unit"],
    }
    assert [row["printed"] for row in body["rows"]] == [
        printed_number(item["score"], DIGITS, "en") for item in value["processes"]
    ]
    bars = body["charts"][0]["panels"][0]["bars"]
    assert [bar["printed"] for bar in bars] == [
        printed_number(item["score"], DIGITS, "en") for item in value["processes"]
    ]


async def test_contribution_and_inventory_panels_read_the_call_demand(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    demand = [
        {
            "ref": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
            "amount": 1.5,
        }
    ]
    async with Client(build_server(context)) as client:
        contribution = await client.call_tool(
            "contribution_analysis",
            {
                "product_system_id": str(fixture_system_stored.id),
                "method_id": GWP_ID,
                "by": "process",
                "demand": demand,
            },
        )
        inventory = await client.call_tool(
            "calculate_inventory",
            {"product_system_id": str(fixture_system_stored.id), "demand": demand},
        )
    contribution_body = (contribution.meta or {})["ecosemantic/panel"]["body"]
    inventory_body = (inventory.meta or {})["ecosemantic/panel"]["body"]
    assert contribution_body["facts"][0] == "per 1.5 kilogram steel"
    assert inventory_body["facts"][0] == "per 1.5 kilogram steel"


async def test_the_inventory_panel_prints_what_its_structured_content_holds(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        result = await client.call_tool(
            "calculate_inventory", {"product_system_id": str(fixture_system_stored.id)}
        )
    value = result.structured_content
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert body["title"] == fixture_system_stored.name
    assert body["facts"] == [
        "per 1 unit widget",
        "Base case",
        "Every elementary flow",
        "by compartment, then name",
        f"Database: {FIXTURE_DB}",
    ]
    assert [row["label"] for row in body["rows"]] == [item["name"] for item in value["items"]]
    assert [row["printed"] for row in body["rows"]] == [
        printed_number(item["amount"], DIGITS, "en") for item in value["items"]
    ]
    assert (result.meta or {})["ecosemantic/panel"]["again"] is None


async def test_the_comparison_panel_prints_what_its_structured_content_holds(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        result = await client.call_tool(
            "compare_product_systems",
            {
                "sources": [
                    {"alias": "a", "product_system_id": str(fixture_system_stored.id)},
                    {"alias": "b", "product_system_id": str(fixture_system_stored.id)},
                ],
                "method_ids": [GWP_ID],
            },
        )
    value = result.structured_content["value"]
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert body["title"] == "Comparison of 2 cases"
    assert body["facts"] == [
        "against widget (a)",
        "per 1 unit widget",
        "Method: gwp",
        f"Database: {FIXTURE_DB}",
    ]
    bars = body["charts"][0]["panels"][0]["bars"]
    assert [bar["printed"] for bar in bars] == [
        printed_number(row["cells"][0], DIGITS, "en") for row in value["table"]["rows"]
    ]
    assert [bar["share"] for bar in bars] == ["", "0.0\u202f%"]


async def test_compare_answers_with_a_body_for_unknown_methods_and_missing_versions(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    stored = await context.storage.get_product_system(fixture_system_stored.id)
    server = build_server(context)
    valid = {
        "alias": "w",
        "product_system_id": str(stored.id),
        "content_hash": state_of(stored),
    }
    missing = {
        "alias": "w",
        "product_system_id": str(stored.id),
        "content_hash": "0" * 64,
    }
    calls = [
        ({"sources": [valid], "method_ids": ["m_0000000000"]}, 0),
        ({"sources": [valid], "method_ids": ["m_0000000000", GWP_ID]}, 1),
        ({"sources": [missing], "method_ids": [GWP_ID]}, 0),
    ]
    async with Client(server) as client:
        for arguments, charts in calls:
            result = await client.call_tool("compare_product_systems", arguments)
            assert result.structured_content == await run_tool(
                server, context, "compare_product_systems", arguments
            )
            panel = (result.meta or {})["ecosemantic/panel"]
            body = panel["body"]
            assert isinstance(body, dict), arguments
            assert len(body["charts"]) == charts, arguments
            if arguments["method_ids"] == ["m_0000000000"]:
                assert body["notes"] == ["widget holds no figure for m_0000000000"]
                assert "Method: gwp" not in body["facts"]
            elif arguments["method_ids"] == ["m_0000000000", GWP_ID]:
                assert body["notes"] == ["widget holds no figure for m_0000000000"]
                assert body["facts"].count("Method: gwp") == 1
            else:
                assert any(
                    note.startswith("widget is not calculated: ") for note in body["notes"]
                ), body["notes"]
                assert "Method: gwp" not in body["facts"]


async def test_the_inventory_panel_names_its_narrowing_and_reads_the_default_order(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    arguments: dict[str, object] = {
        "product_system_id": str(fixture_system_stored.id),
        "side": "output",
        "compartment": "air",
        "query": "methane",
    }
    async with Client(build_server(context)) as client:
        default = await client.call_tool("calculate_inventory", arguments)
        stated = await client.call_tool("calculate_inventory", {**arguments, "order": "amount"})
    default_body = (default.meta or {})["ecosemantic/panel"]["body"]
    assert default_body["facts"] == [
        "per 1 unit widget",
        "Base case",
        "Outputs, air, named methane",
        "by compartment, then name",
        f"Database: {FIXTURE_DB}",
    ]
    assert [row["label"] for row in default_body["rows"]] == [
        item["name"] for item in default.structured_content["items"]
    ]
    stated_body = (stated.meta or {})["ecosemantic/panel"]["body"]
    assert stated_body["facts"][2] == "Outputs, air, named methane"
    assert stated_body["facts"][3] == "largest amounts first"
    assert [row["label"] for row in stated_body["rows"]] == [
        item["name"] for item in stated.structured_content["items"]
    ]


async def test_the_inventory_panel_names_a_side_alone_and_notes_an_empty_page(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        result = await client.call_tool(
            "calculate_inventory",
            {"product_system_id": str(fixture_system_stored.id), "side": "input"},
        )
    assert result.structured_content["items"] == []
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert body["facts"][2] == "Inputs"
    assert body["notes"] == ["No flow matches."]


async def test_inventory_again_answers_the_next_page_and_is_none_on_the_last(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    arguments = {"product_system_id": str(fixture_system_stored.id), "limit": 1}
    async with Client(build_server(context)) as client:
        first = await client.call_tool("calculate_inventory", arguments)
        panel = (first.meta or {})["ecosemantic/panel"]
        again = panel["again"]
        assert again["name"] == "calculate_inventory"
        assert again["arguments"] == {
            **arguments,
            "cursor": first.structured_content["next_cursor"],
        }
        assert panel["body"]["facts"][4] == "more on the next page"
        second = await client.call_tool(again["name"], again["arguments"])
    second_meta = second.meta or {}
    second_panel = second_meta["ecosemantic/panel"]
    assert second_panel["again"] is None
    assert second.structured_content["has_more"] is False
    assert [row["label"] for row in second_panel["body"]["rows"]] == [
        item["name"] for item in second.structured_content["items"]
    ]
    assert (
        first.structured_content["items"][0]["name"]
        != second.structured_content["items"][0]["name"]
    )


async def test_a_case_is_named_by_a_contribution_and_by_an_inventory(
    context: ServerContext, varied: uuid.UUID
) -> None:
    async with Client(build_server(context)) as client:
        contribution = await client.call_tool(
            "contribution_analysis",
            {
                "product_system_id": str(varied),
                "method_id": GWP_ID,
                "variant": "half",
            },
        )
        inventory = await client.call_tool(
            "calculate_inventory",
            {"product_system_id": str(varied), "variant": "half"},
        )
    contribution_body = (contribution.meta or {})["ecosemantic/panel"]["body"]
    inventory_body = (inventory.meta or {})["ecosemantic/panel"]["body"]
    assert contribution.structured_content["value"]["variant"] == "half"
    assert inventory.structured_content["variant"] == "half"
    assert contribution_body["facts"][1] == "half"
    assert inventory_body["facts"][1] == "half"


async def test_a_link_behind_is_warned_of_by_contribution_and_inventory(
    context: ServerContext,
) -> None:
    frame = frame_system().model_copy(deep=True, update={"id": uuid.uuid4()})
    await context.storage.put_product_system(frame, context.actor, "created")
    stored_frame = await context.storage.get_product_system(frame.id)
    widget = widget_linking(stored_frame).model_copy(
        deep=True,
        update={"id": uuid.uuid4(), "name": "widget_linking_warned"},
    )
    await context.storage.put_product_system(widget, context.actor, "created")
    changed = stored_frame.model_copy(deep=True)
    changed.process("frame").exchanges[1].amount = 3.0
    await context.storage.put_product_system(changed, context.actor, "edited")
    warning = (
        "frame changed after this product system linked it: this result counts the state it "
        "was linked at."
    )
    async with Client(build_server(context)) as client:
        contribution = await client.call_tool(
            "contribution_analysis",
            {"product_system_id": str(widget.id), "method_id": GWP_ID},
        )
        inventory = await client.call_tool(
            "calculate_inventory", {"product_system_id": str(widget.id)}
        )
    assert (contribution.meta or {})["ecosemantic/panel"]["body"]["warnings"] == [warning]
    assert (inventory.meta or {})["ecosemantic/panel"]["body"]["warnings"] == [warning]


class TwoDatabases:
    def __init__(self, method: Method) -> None:
        self.method = method
        self.listed: list[str] = []

    async def list_methods(self, database: str, impact_method: str | None = None) -> list[Method]:
        self.listed.append(database)
        return [self.method] if database == "second" else []


def comparison_source(alias: str, database: Database) -> HydratedSource:
    return HydratedSource(
        alias=alias,
        label=alias,
        product_system_id=uuid.uuid5(uuid.NAMESPACE_DNS, alias),
        content_hash="a" * 64,
        short_hash="aaaaaa\u2026aaaa",
        variant=None,
        quantity=1.0,
        role=None,
        metadata={},
        name=alias,
        current_hash="a" * 64,
        current=True,
        unit="kg",
        reference_product="widget",
        database=database,
        state="ok",
        reason=None,
        reported_separately=None,
        avoided=[],
        avoided_label=None,
        stages_out=[],
        counted=[],
        counts_avoided=False,
        separates_avoided=False,
        decided=True,
    )


async def test_a_comparison_over_two_databases_resolves_its_method_from_the_one_holding_it(
    context: ServerContext,
) -> None:
    method = await context.inventory.resolve_method(FIXTURE_DB, GWP_ID)
    first = Database(
        name="first",
        elementary_flows="first-bio",
        scheme="olca",
        version="1",
        system_model="unit process",
    )
    second = Database(
        name="second",
        elementary_flows="second-bio",
        scheme="olca",
        version="1",
        system_model="unit process",
    )
    columns = [
        TableColumn(
            key=method.id, label=method.spec, short_label="Climate change", unit=method.unit
        )
    ]
    rows = [
        TableRow(key="a", label="a", cells=[1.0], printed=["1.000"]),
        TableRow(key="b", label="b", cells=[2.0], printed=["2.000"]),
        TableRow(key="c", label="c", cells=[3.0], printed=["3.000"]),
    ]
    value = Comparison(
        sources=[
            comparison_source("a", first),
            comparison_source("b", second),
            comparison_source("c", second),
        ],
        table=HydratedTable(
            kind="comparison_matrix",
            id="comparison",
            title="",
            state="ok",
            columns=columns,
            rows=rows,
        ),
    )
    inventory = TwoDatabases(method)
    answer = Answer[Comparison](value=value)
    replaced = cast(ServerContext, dataclasses.replace(context, inventory=inventory))
    base = fixture_system().product_system
    assert base is not None
    item = DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)
    reads = [
        Read(label=alias, base=base, linked={}, demand=[item], quantity=1.0, methods=[method])
        for alias in ("b", "c")
    ]
    body = await drawn(answer, {}, reads, replaced)
    assert body is not None
    assert body.title == "Comparison of 3 cases"
    assert body.facts[2] == f"Method: {method.impact_method}"
    assert body.facts[3] == "Database: first, second"
    assert body.charts[0].panels[0].heading == f"Climate change ({method.unit})"
    assert inventory.listed == []


async def test_comparison_families_follow_column_order_and_are_named_once(
    context: ServerContext,
) -> None:
    gwp = Method.of(
        (FIXTURE_DB, "gwp", "climate change", "GWP100"),
        "kg CO2-Eq",
        direction=None,
        caveat=None,
    )
    gwp_other = Method.of((FIXTURE_DB, "gwp", "water use", "m3"), "m3", direction=None, caveat=None)
    water = Method.of((FIXTURE_DB, "water", "water use", "m3"), "m3", direction=None, caveat=None)
    database = Database(
        name="second",
        elementary_flows="second-bio",
        scheme="olca",
        version="1",
        system_model="unit process",
    )
    columns = [
        TableColumn(key=water.id, label=water.spec, short_label="Water", unit=water.unit),
        TableColumn(key=gwp.id, label=gwp.spec, short_label="GWP", unit=gwp.unit),
        TableColumn(key=gwp_other.id, label=gwp_other.spec, short_label="Other", unit="m3"),
    ]
    rows = [
        TableRow(key="a", label="a", cells=[2.0, 1.0, 3.0], printed=["2", "1", "3"]),
        TableRow(key="b", label="b", cells=[None, None, None], printed=["", "", ""]),
    ]
    unread_database = Database(
        name="unread",
        elementary_flows="unread-bio",
        scheme="olca",
        version="1",
        system_model="unit process",
    )
    unread = comparison_source("b", unread_database).model_copy(
        update={"state": "system_missing", "reason": "missing"}
    )
    value = Comparison(
        sources=[comparison_source("a", database), unread],
        table=HydratedTable(
            kind="comparison_matrix",
            id="comparison",
            title="",
            state="ok",
            columns=columns,
            rows=rows,
        ),
    )

    class Inventory:
        def __init__(self) -> None:
            self.listed: list[str] = []

        async def list_methods(self, name: str, impact_method: str | None = None) -> list[Method]:
            self.listed.append(name)
            return [water, gwp_other, gwp]

    inventory = Inventory()
    replaced = cast(ServerContext, dataclasses.replace(context, inventory=inventory))
    base = fixture_system().product_system
    assert base is not None
    item = DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)
    reads = [
        Read(
            label="a",
            base=base,
            linked={},
            demand=[item],
            quantity=1.0,
            methods=[water, gwp_other, gwp],
        )
    ]
    body = await drawn(Answer[Comparison](value=value), {}, reads, replaced)
    assert body is not None
    assert body.facts[1] == "Method: water, gwp"
    assert inventory.listed == []


def test_every_panel_shows_where_a_call_stands_in_the_host_s_colours() -> None:
    for name in PANELS:
        document = html(name)
        assert 'id="status"' in document, name
        for variable in (
            "--color-background-primary",
            "--color-text-primary",
            "--color-text-secondary",
            "--color-border-primary",
            "--font-sans",
        ):
            assert f"var({variable}," in document, (name, variable)


def test_the_shared_script_takes_the_host_context_fullscreen_and_a_call_s_state() -> None:
    for held in (
        'DISPLAY_MODES = ["inline", "fullscreen"]',
        "appCapabilities: { availableDisplayModes: DISPLAY_MODES }",
        "ui/notifications/host-context-changed",
        "ui/request-display-mode",
        "ui/message",
        "ui/notifications/tool-input",
        "ui/notifications/tool-cancelled",
        "ui/notifications/tool-result",
        '"host-fonts"',
        '"data-theme"',
        "structuredContent",
    ):
        assert held in COMMON, held


def test_the_report_panel_goes_fullscreen_and_asks_about_a_block() -> None:
    report = html("report")
    assert 'id="fullscreen"' in report
    assert "requestDisplayMode(" in report
    assert 'data-ask="' in report
    assert "askHost(" in report


def test_the_report_panel_stacks_a_wide_table_and_turns_a_wide_comparison() -> None:
    # this reads the document; the script runs over recorded answers in page/tests/panels.test.ts
    report = html("report")
    assert report.count("overflow-x") == 1
    assert ".matrix-table { display: none; overflow-x: auto; }" in report
    assert "layout.wide ? records(table) : laid(table)" in report
    assert "layout.transposed" in report


def test_the_report_panel_reads_the_table_layout_and_holds_no_width_rule_of_its_own() -> None:
    report = html("report")
    for held in ("TRANSPOSE_FROM", "STACK_FROM", "function transposed", "function stacks"):
        assert held not in report, held
    assert "item.layout" in report
    assert "layout.transposed" in report
    assert "layout.wide" in report


def test_the_report_panel_draws_a_source_table_s_lead_and_listed_fields_without_stacking_it() -> (
    None
):
    report = html("report")
    assert "function leadOf(block)" in report
    assert "function listedOf(block)" in report
    assert 'block.kind === "source_table"' in report
    assert "layout.wide" in report
    assert 'run.style === "strong"' in report
    assert 'run.style === "code"' in report
    assert 'class="lead"' in report
    assert 'class="listed"' in report


def test_the_report_panel_reads_the_report_s_own_verdict_and_draws_a_draft() -> None:
    report = html("report")
    assert "state.check.passed" in report
    assert "gates.every" not in report
    assert 'id="draft"' in report
    assert "<summary>Details</summary>" in report


def test_the_report_panel_draws_open_points_under_their_heading_from_the_server() -> None:
    report = html("report")
    body = report.split("function openPoints() {", 1)[1].split("\n  }", 1)[0]
    assert "state.check.open" in body
    assert "point.text" in body
    assert "Open points" in body


def test_the_report_panel_names_an_item_by_the_report_s_words() -> None:
    report = html("report")
    assert '"Table "' not in report
    assert '"Figure "' not in report
    assert "state.words.table" in report
    assert "state.words.figure" in report
    assert "finding.check_label" in report
    assert "state.words.version" in report


def test_the_report_panel_draws_a_headline_a_graph_and_an_image() -> None:
    report = html("report")
    for form in ("headline", "graph", "image"):
        assert f'block.form === "{form}"' in report, form
    assert "function headline(block)" in report
    assert "function stageGraph(block, width)" in report
    assert "function imageOf(block)" in report
    body = report.split("function headline(block) {", 1)[1].split("\n  function ", 1)[0]
    for held in (
        "block.printed",
        "block.unit",
        "block.per",
        "block.separate",
        "block.taken",
        "block.case",
        "block.method",
    ):
        assert held in body, held
    assert body.index("block.per") < body.index("block.separate")
    assert "block.facts.map(" in body
    assert "fact.label" in body and "fact.value" in body


def test_the_report_panel_shows_the_opening_first_and_names_it_without_a_number() -> None:
    report = html("report")
    body = report.split("<body>", 1)[1].split("</body>", 1)[0]
    assert body.index('id="opening"') < body.index('id="tabs"')
    drawn = report.split("function openingOf(width, controls) {", 1)[1].split("\n  function ", 1)[0]
    assert "state.opening" in drawn
    assert "groupName(opening)" in drawn
    assert "holds(blockOf(item))" in drawn
    assert "cardOf(opening, item, blockOf(item), width, controls)" in drawn
    named = report.split("function groupName(group) {", 1)[1].split("\n  }", 1)[0]
    assert 'group.number === null ? group.title : group.number + " " + group.title' in named
    tabs = report.split("function draw() {", 1)[1].split("\n  function ", 1)[0]
    assert 'document.getElementById("opening").innerHTML = openingOf(width, true);' in tabs
    assert "state.sections.map((section) =>" in tabs and "state.opening" not in tabs
    groups = report.split("function groups() {", 1)[1].split("\n  }", 1)[0]
    assert "state.opening === null ? state.sections : [state.opening, ...state.sections]" in groups


def test_the_report_panel_moves_a_block_to_the_opening_by_its_title() -> None:
    report = html("report")
    body = report.split("function moveButtons(section, item) {", 1)[1].split("\n  }", 1)[0]
    assert "groups()" in body
    assert "Move to " in body
    assert "groupName(group)" in body
    assert "held.number" not in body


def test_the_report_panel_shows_an_image_as_its_caption_its_credit_and_the_page_s_link() -> None:
    report = html("report")
    body = report.split("function imageOf(block) {", 1)[1].split("\n  }", 1)[0]
    assert "block.credit" in body
    assert 'data-open="view"' in body
    assert "viewUrl === null" in body
    heading = report.split("function headingOf(section, block, item) {", 1)[1].split("\n  }", 1)[0]
    assert "if (section.number !== null) return caption(item);" in heading
    assert 'block.form === "image" && block.title === "" ? block.alt : block.title' in heading
    assert 'title === "" ? "" :' in heading
    for held in ("sha256", "reportImageUrl", "/images/"):
        assert held not in report, held


def test_the_report_panel_draws_the_graph_by_the_page_s_rule_and_lists_it_below_640() -> None:
    report = html("report")
    assert "const DRAWN_FROM = 640;" in report
    assert "const POINT = 4 / 3;" in report
    drawn = report.split("function drawnAt(layout, width) {", 1)[1].split("\n  }", 1)[0]
    assert 'layout.form === "drawn" && width >= DRAWN_FROM' in drawn
    assert "layout.roomy" in drawn
    body = report.split("function stageGraph(block, width) {", 1)[1].split("\n  function ", 1)[0]
    assert "drawnAt(block.layout, width)" in body
    assert "stages(block)" in body
    assert "viewBox=" in body
    assert "drawing.arrows.map(" in body
    assert "described(block)" in body
    assert "block.note" in body
    assert "block.counts" in body
    placed = report.split("function boxStyle(stage) {", 1)[1].split("\n  }", 1)[0]
    assert "100 * stage.x" in placed and "100 * stage.width" in placed
    assert "stage.y" in placed and "stage.height" in placed
    assert ".stage { position: absolute;" in report
    assert ".stage.band {" in report
    assert "border-style: dashed" in report
    assert "justify-content: space-between" in report


def test_the_report_panel_lists_the_graph_where_a_label_is_wider_than_its_box() -> None:
    report = html("report")
    body = report.split("function labelsOverflow() {", 1)[1].split("\n  }", 1)[0]
    assert 'document.querySelectorAll(".stage .stage-label")' in body
    assert "label.scrollWidth > label.clientWidth" in body
    drawn = report.split("function draw() {", 1)[1].split("\n  function ", 1)[0]
    assert "if (!listedByFit && labelsOverflow()) {" in drawn
    assert "listedByFit = true;" in drawn and "draw();" in drawn
    rule = report.split("function drawnAt(layout, width) {", 1)[1].split("\n  }", 1)[0]
    assert "listedByFit" in rule
    assert ".stage { position: absolute;" in report
    assert "overflow-wrap: normal;" in report
    assert "padding: 3px 2px;" in report
    assert ".stage .stage-label { font-size: 10.5px; }" in report
    assert ".stage-label { font-weight: 500; }" in report


def test_the_report_panel_s_figures_and_case_read_in_the_panel_s_secondary_ink() -> None:
    report = html("report")
    ink = "var(--color-text-secondary, var(--panel-muted))"
    case = ".headline-case, .headline-method {{ margin: 0; font-size: 12px; color: {}; }}"
    assert case.format(ink) in report
    facts = ".facts dd {{ margin: 0; color: {}; }}"
    assert facts.format(ink) in report


def test_the_report_panel_names_the_other_blocks_of_the_opening_by_their_caption() -> None:
    report = html("report")
    card = report.split("function cardOf(section, item, block, width, controls) {", 1)[1]
    card = card.split("\n  }", 1)[0]
    kept = 'item.footnote === null || (section.number === null && namesItself(block)) ? "" :'
    assert kept in card
    assert "headingOf(section, block, item)" in card
    named = report.split("function namesItself(block) {", 1)[1].split("\n  }", 1)[0]
    for form in ("headline", "graph", "image"):
        assert f'block.form === "{form}"' in named, form
    heading = report.split("function headingOf(section, block, item) {", 1)[1].split("\n  }", 1)[0]
    assert "if (!namesItself(block)) return caption(item);" in heading
    section = report.split("function sectionOf(section, width) {", 1)[1].split("\n  }", 1)[0]
    assert "section.items.filter((item) => holds(blockOf(item)))" in section
    holds = report.split("function holds(block) {", 1)[1].split("\n  }", 1)[0]
    assert 'block.form === "image" && block.awaiting' in holds


def test_the_report_panel_prints_the_figures_the_server_answered() -> None:
    # this reads the document; the script runs over recorded answers in page/tests/panels.test.ts
    own = (resources.files("ecosemantic.mcp") / "panels" / "report.html").read_text(
        encoding="utf-8"
    )
    assert "block.printed" in own
    assert "node.printed" in own
    for held in ("node.score", "node.share", "block.value", "toLocaleString", "fmt("):
        assert held not in own, held


async def test_the_comparison_panel_labels_the_warning_of_each_read_source(
    context: ServerContext, credited_stored: ProductSystem, fixture_system_stored: ProductSystem
) -> None:
    credited = await context.storage.get_product_system(credited_stored.id)
    plain = await context.storage.get_product_system(fixture_system_stored.id)
    async with Client(build_server(context)) as client:
        result = await client.call_tool(
            "compare_product_systems",
            {
                "sources": [
                    {
                        "alias": "credit",
                        "label": "Credited",
                        "product_system_id": str(credited.id),
                        "content_hash": state_of(credited),
                    },
                    {
                        "alias": "plain",
                        "label": "Plain",
                        "product_system_id": str(plain.id),
                        "content_hash": state_of(plain),
                    },
                ],
                "method_ids": [GWP_ID],
            },
        )
    body = (result.meta or {})["ecosemantic/panel"]["body"]
    assert body["warnings"] == [
        "Credited: The loop through frame, widget holds a credit; whether it delivers what it "
        "makes is not checked."
    ]


async def test_a_comparison_per_line_names_a_treated_demand_as_the_impact_does(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    raw = fixture_system().product_system
    assert raw is not None
    treating = raw.model_copy(
        deep=True, update={"id": uuid.uuid4(), "name": "widget_treating", "hash": None}
    )
    treating.process("widget").treats_waste = True
    await context.storage.put_product_system(treating, context.actor, "created")
    stored = await context.storage.get_product_system(treating.id)
    async with Client(build_server(context)) as client:
        impact = await client.call_tool(
            "calculate_impact", {"product_system_id": str(stored.id), "method_id": GWP_ID}
        )
        comparison = await client.call_tool(
            "compare_product_systems",
            {
                "sources": [
                    {
                        "alias": "a",
                        "product_system_id": str(stored.id),
                        "content_hash": state_of(stored),
                    }
                ],
                "method_ids": [GWP_ID],
            },
        )
    impact_body = (impact.meta or {})["ecosemantic/panel"]["body"]
    comparison_body = (comparison.meta or {})["ecosemantic/panel"]["body"]
    assert impact_body["facts"][0] == "per 1 unit widget treated"
    assert comparison_body["facts"][0] == impact_body["facts"][0]


async def test_three_calls_of_a_comparison_that_cannot_be_read_in_full_still_answer(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    stored = await context.storage.get_product_system(fixture_system_stored.id)
    cases = [
        [
            (
                {
                    "alias": "missing",
                    "product_system_id": str(uuid.uuid4()),
                    "content_hash": "a" * 64,
                },
                "system_missing",
            )
        ],
        [
            (
                {
                    "alias": "stale",
                    "product_system_id": str(stored.id),
                    "content_hash": "0" * 64,
                },
                "version_missing",
            )
        ],
        [
            (
                {
                    "alias": "variant",
                    "product_system_id": str(stored.id),
                    "content_hash": state_of(stored),
                    "variant": "absent",
                },
                "variant_missing",
            )
        ],
    ]
    async with Client(build_server(context)) as client:
        for entries in cases:
            sources = [source for source, _ in entries]
            result = await client.call_tool(
                "compare_product_systems", {"sources": sources, "method_ids": [GWP_ID]}
            )
            panel = (result.meta or {})["ecosemantic/panel"]
            assert panel["body"]["title"] == "Comparison of 1 cases"
            assert panel["body"]["warnings"] == []
            assert result.structured_content["value"]["sources"][0]["state"] == entries[0][1]


async def test_a_comparison_per_line_times_each_demand_by_its_source_quantity(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    stored = await context.storage.get_product_system(fixture_system_stored.id)
    cases = [
        (1000.0, 1000.0, "per 1000 unit widget"),
        (1000.0, 1.0, None),
    ]
    async with Client(build_server(context)) as client:
        for first, second, per in cases:
            sources = [
                {
                    "alias": alias,
                    "product_system_id": str(stored.id),
                    "content_hash": state_of(stored),
                    "quantity": quantity,
                }
                for alias, quantity in (("a", first), ("b", second))
            ]
            result = await client.call_tool(
                "compare_product_systems", {"sources": sources, "method_ids": [GWP_ID]}
            )
            facts = (result.meta or {})["ecosemantic/panel"]["body"]["facts"]
            if per is not None:
                assert per in facts
            else:
                assert all(not fact.startswith("per ") for fact in facts)
