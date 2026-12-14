from __future__ import annotations

import dataclasses
import uuid
from importlib import resources
from importlib.metadata import version
from urllib.parse import parse_qs, urlsplit

from fastmcp import Client

from ecosemantic.conformance.data import GWP
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.panels import CARRIED_BY, PANELS, html
from ecosemantic.mcp.server import build_server
from ecosemantic.model.entities import Case, ProductSystem, method_id
from tests.memory_storage import MemoryStorage

GWP_ID = method_id(" > ".join(GWP))
CARRIERS = {tool: name for name, tool in CARRIED_BY.items()}
COMMON = (resources.files("ecosemantic.mcp") / "panels" / "common.js").read_text(encoding="utf-8")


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
            assert "http://" not in text and "https://" not in text, uri
            assert "<script src=" not in text and "<link " not in text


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


def test_the_impact_panel_draws_its_bars_from_the_histogram_or_from_the_samples() -> None:
    # this reads the document; the script runs over recorded answers in page/tests/panels.test.ts
    document = html("impact")
    body = document.split("function histogram(value, category) {", 1)[1].split("\n  }", 1)[0]
    counted = document.split("function counted(samples) {", 1)[1].split("\n  }", 1)[0]
    assert "category.histogram ? category.histogram.counts" in body
    assert "category.samples.slice()" not in body
    assert "samples.slice().sort(" in counted
    assert "bins = 20" in counted and "new Array(bins).fill(0)" in counted
    first = next(line for line in body.splitlines() if line.strip())
    assert "category.histogram" not in first
    assert "<svg viewBox=" not in body.split("counts === null", 1)[0]
    assert "mean_ci95" not in document
    assert "s.median_ci95" in body


def test_the_impact_panel_reads_each_spec_from_the_answer_s_methods_by_id() -> None:
    # this reads the document; the script runs over recorded answers in page/tests/panels.test.ts
    document = html("impact")
    assert ".method.spec" not in document
    assert "value.methods" in document
    assert "specOf(value, score.method_id)" in document
    assert "specOf(value, category.method_id)" in document


def test_the_shared_script_pins_a_result_into_a_group_of_a_report() -> None:
    # this reads the document; the script runs over recorded answers in page/tests/panels.test.ts
    for name in ("list_reports", "create_report_source", "create_report_block"):
        assert name in COMMON, name
    assert '"g_" + Date.now().toString(36)' in COMMON
    assert '"b_" + Date.now().toString(36)' in COMMON


def test_the_three_panels_offer_pin_to_group_and_the_inventory_offers_none() -> None:
    for name in ("comparison", "contribution", "impact"):
        assert "pin(footer, content," in html(name), name
    assert "pin(" not in html("inventory")


def test_no_panel_asks_through_a_modal_its_host_may_refuse() -> None:
    # a host's sandbox may refuse a modal, so each panel asks in place
    for name in PANELS:
        assert "confirm(" not in html(name), name
    report = html("report")
    assert 'class="ask"' not in report
    assert "data-remove-yes" not in report and "data-remove-no" not in report
    assert "restore_report" in report and "delete_report_block" in report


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
    assert "overflow-x" not in report
    assert "stacks(table) ? records(table) : laid(table)" in report
    assert 'block.kind === "comparison_matrix" && block.columns.length >= TRANSPOSE_FROM' in report
    assert ".length >= STACK_FROM" in report
