from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from ecosemantic.conformance.data import GWP, WATER
from ecosemantic.errors import Conflict
from ecosemantic.mcp import reports, templates
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.effects import effect_of
from ecosemantic.mcp.hydration import hydrate_report, hydrate_source
from ecosemantic.model.entities import Actor, Method, ProductSystem, method_id, state_of
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    KeyResultBlock,
    NamedGroup,
    NarrativeBlock,
    ReportDocument,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
)
from ecosemantic.ports.templates import (
    MonteCarloEntry,
    Outline,
    ReportTemplate,
    TemplateGroup,
)
from ecosemantic.ports.types import Run, RunPatch
from tests.mcp.test_reports import a_result, finished_run, posted_run
from tests.memory_runs import MemoryRuns
from tests.registered import registered

GWP_ID = method_id(" > ".join(GWP))
WATER_ID = method_id(" > ".join(WATER))
NO_SETTINGS = {
    "text_size": None,
    "margins": None,
    "spacing": None,
    "paper": None,
    "primary": None,
    "accent": None,
    "contents": None,
    "section_page": None,
    "appendix": None,
}


class RecordingRuns(MemoryRuns):
    """Runs that record which systems were asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[uuid.UUID | None] = []

    async def list_runs(self, product_system_id: uuid.UUID | None = None) -> list[Run]:
        self.asked.append(product_system_id)
        return await super().list_runs(product_system_id)


async def source_of(
    context: ServerContext, system: ProductSystem, alias: str = "w", **fields: object
) -> SourceRef:
    held = await context.storage.get_product_system(system.id) if system.hash is None else system
    return SourceRef(alias=alias, product_system_id=held.id, content_hash=state_of(held), **fields)


async def report_stored(context: ServerContext, document: ReportDocument) -> ReportDocument:
    await context.reports.put_report(document, context.actor, "created", base=None)
    return document


async def test_create_report_template_saves_a_report_outline(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    source = await source_of(context, widget, "w", role="reference")
    document = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Study",
            language="es",
            look="technical",
            settings=LookSettings(paper="letter", text_size="small"),
            sources=[source],
            groups=[
                NamedGroup(
                    id="findings",
                    title="Findings",
                    blocks=[
                        ContributionBlock(
                            id="parts", alias="w", method_id=GWP_ID, by="process", show_as="chart"
                        ),
                        ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID, WATER_ID]),
                        KeyResultBlock(id="headline", alias="w", method_id=GWP_ID),
                        NarrativeBlock(
                            id="standing",
                            title="Findings",
                            body=f"The score is {{{{score:w:{GWP_ID}}}}}.",
                        ),
                        NarrativeBlock(
                            id="interpretation",
                            title="Interpretation",
                            body=f"Water is {{{{score:w:{WATER_ID}}}}}.",
                        ),
                    ],
                )
            ],
        ),
    )
    server = registered(context, templates)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report_template",
            {
                "name": "Firm standard",
                "description": "Firm standard",
                "report_id": str(document.id),
                "standing": ["standing"],
            },
        )
        read = await client.call_tool(
            "get_report_template", {"template_id": made.structured_content["value"]["id"]}
        )
    value = made.structured_content["value"]
    assert (value["name"], value["description"]) == ("Firm standard", "Firm standard")
    assert (value["language"], value["look"]) == ("es", "technical")
    assert value["settings"] == LookSettings(paper="letter", text_size="small").model_dump(
        mode="json"
    )
    outline = value["outline"]
    assert outline["methods"] == ["gwp: Climate change", "water: Water use"]
    assert [(group["id"], group["title"]) for group in outline["groups"]] == [
        ("findings", "Findings")
    ]
    entries = outline["groups"][0]["entries"]
    assert [entry["kind"] for entry in entries] == [
        "contribution",
        "comparison_matrix",
        "key_result",
        "narrative",
        "narrative",
    ]
    assert (entries[0]["id"], entries[0]["alias"], entries[0]["method_id"]) == (
        "parts",
        "@base",
        "@method1",
    )
    assert (entries[1]["aliases"], entries[1]["method_ids"]) == (
        ["@base"],
        ["@method1", "@method2"],
    )
    assert (entries[2]["id"], entries[2]["alias"], entries[2]["method_id"]) == (
        "headline",
        "@base",
        "@method1",
    )
    assert (entries[3]["id"], entries[3]["body"], entries[3]["prompt"]) == (
        "standing",
        "The score is {{score:@base:@method1}}.",
        "",
    )
    assert (entries[4]["id"], entries[4]["body"], entries[4]["prompt"]) == (
        "interpretation",
        "",
        "Interpretation",
    )
    assert made.structured_content["logged"]["message"] == "created the template"
    assert read.structured_content["value"]["document"] == value
    assert len(read.structured_content["value"]["log"]) == 1


async def test_create_report_template_refuses_fields_set_beside_a_report(
    context: ServerContext,
) -> None:
    document = await report_stored(context, ReportDocument(id=uuid.uuid4(), title="Study"))
    server = registered(context, templates)
    async with Client(server) as client:
        for field, value in (
            ("language", "es"),
            ("look", "plain"),
            ("settings", LookSettings()),
            ("outline", Outline()),
        ):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(
                    "create_report_template",
                    {
                        "name": "Firm",
                        "report_id": str(document.id),
                        field: value.model_dump(mode="json")
                        if hasattr(value, "model_dump")
                        else value,
                    },
                )
            refused = json.loads(str(caught.value))
            assert (refused["error"], refused["message"]) == (
                "invalid",
                f"a template saved from a report takes its {field}; leave it out, or name no "
                "report",
            )
        with pytest.raises(ToolError) as caught:
            await client.call_tool("create_report_template", {"name": "Firm", "standing": []})
        refused = json.loads(str(caught.value))
        assert (refused["error"], refused["message"]) == (
            "invalid",
            "standing names prose of a report; name report_id with it",
        )


async def test_create_report_template_refuses_a_difference_between_two_non_base_sources(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, frame = linked_stored
    document = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Study",
            sources=[
                await source_of(context, widget, "base", role="reference"),
                await source_of(context, widget, "x"),
                await source_of(context, frame, "y"),
            ],
            groups=[
                NamedGroup(
                    id="findings",
                    title="Findings",
                    blocks=[
                        AttributionBlock(
                            id="xy",
                            title="Diff",
                            base_alias="x",
                            other_alias="y",
                            method_id=GWP_ID,
                        )
                    ],
                )
            ],
        ),
    )
    server = registered(context, templates)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_template",
                {"name": "Refused firm", "report_id": str(document.id)},
            )
        listed = await client.call_tool("list_report_templates", {})
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "invalid",
        "block xy compares x and y, and neither is the base; "
        "a template compares the base with one other source",
    )
    assert "Refused firm" not in [summary["name"] for summary in listed.structured_content["value"]]


async def test_create_report_template_refuses_a_comparison_against_a_non_base_source(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, frame = linked_stored
    document = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Study",
            sources=[
                await source_of(context, widget, "base", role="reference"),
                await source_of(context, widget, "x"),
                await source_of(context, frame, "y"),
            ],
            groups=[
                NamedGroup(
                    id="findings",
                    title="Findings",
                    blocks=[
                        ComparisonBlock(
                            id="m",
                            title="Scores",
                            aliases=["x", "y"],
                            method_ids=[GWP_ID],
                            base="x",
                        )
                    ],
                )
            ],
        ),
    )
    server = registered(context, templates)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_template",
                {"name": "Refused firm", "report_id": str(document.id)},
            )
        listed = await client.call_tool("list_report_templates", {})
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "invalid",
        "block m compares against x, which is not the base of the report",
    )
    assert "Refused firm" not in [summary["name"] for summary in listed.structured_content["value"]]


async def test_create_report_template_defaults_and_refuses_an_unheld_look(
    context: ServerContext,
) -> None:
    server = registered(context, templates)
    async with Client(server) as client:
        made = await client.call_tool("create_report_template", {"name": "Plain firm"})
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_template", {"name": "Sepia firm", "look": "sepia"}
            )
        with pytest.raises(ToolError) as changed:
            await client.call_tool(
                "update_report_template",
                {
                    "template_id": made.structured_content["value"]["id"],
                    "look": "sepia",
                },
            )
    value = made.structured_content["value"]
    assert (value["language"], value["look"]) == ("en", "plain")
    assert value["settings"] == NO_SETTINGS
    assert value["outline"] == {"methods": [], "groups": []}
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "not_found",
        "no look sepia; this server holds "
        "briefing, declaration, editorial, plain, sheet, technical",
    )
    assert json.loads(str(changed.value)) == refused


async def test_a_method_no_database_holds_is_refused_naming_it_and_the_block(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    source = await source_of(context, widget, "w", role="reference")
    missing = method_id("fixture > missing > category > unit")
    document = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Study",
            sources=[source],
            groups=[
                NamedGroup(
                    id="findings",
                    title="Findings",
                    blocks=[
                        ContributionBlock(id="parts", alias="w", method_id=missing, by="process")
                    ],
                )
            ],
        ),
    )
    server = registered(context, templates)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_template",
                {"name": "Firm", "report_id": str(document.id)},
            )
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "invalid",
        f"block parts names method {missing}, which no database holds",
    )


async def test_list_report_templates_orders_names_and_lists_retired_apart(
    ports_only: ServerContext,
) -> None:
    shown = dataclasses.replace(ports_only, view_url="http://example.test/?token=t")
    server = registered(shown, templates)
    async with Client(server) as client:
        made = {}
        for name in ("Zulu", "alpha", "Mid"):
            answer = await client.call_tool("create_report_template", {"name": name})
            made[name] = str(answer.structured_content["value"]["id"])
        await client.call_tool(
            "update_report_template", {"template_id": made["Mid"], "retired": True}
        )
        active = await client.call_tool("list_report_templates", {})
        retired = await client.call_tool("list_report_templates", {"retired": True})
        one = await client.call_tool("get_report_template", {"template_id": made["alpha"]})
    assert [summary["name"] for summary in active.structured_content["value"]] == [
        "alpha",
        "Zulu",
    ]
    assert [summary["name"] for summary in retired.structured_content["value"]] == ["Mid"]
    assert active.structured_content["view_url"] == "http://example.test/templates?token=t"
    assert one.structured_content["view_url"] == (
        f"http://example.test/templates/{made['alpha']}?token=t"
    )


class _MoreMethods:
    def __init__(self, inner: object, methods: list[Method]) -> None:
        self._inner = inner
        self._methods = methods

    async def list_methods(self, database: str, impact_method: str | None = None) -> list[Method]:
        return self._methods

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)


async def test_add_template_sections_lets_an_outline_method_be_left_out_to_wait(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    existing = await context.inventory.list_methods("fixture")
    extras = [
        Method.of(
            ("fixture", f"family{i}", f"category{i}", f"indicator{i}"),
            "kg",
            direction=None,
            caveat=None,
        )
        for i in range(1, 5)
    ]
    methods = existing + extras
    six = dataclasses.replace(context, inventory=_MoreMethods(context.inventory, methods))
    source = await source_of(context, frame, "t", role="reference")
    outline = Outline(
        methods=[f"Method {i}" for i in range(1, 7)],
        groups=[
            TemplateGroup(
                id="findings",
                title="Findings",
                entries=[
                    KeyResultBlock(id="first", alias="@base", method_id="@method1"),
                    ComparisonBlock(
                        id="late",
                        aliases=["@base"],
                        method_ids=["@method1", "@method5", "@method6"],
                    ),
                    SourceTableBlock(id="sources"),
                ],
            )
        ],
    )
    template = await templates.create_report_template(six, name="Six", outline=outline)
    report = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Four given", sources=[source])
    )
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    added = await templates.added_sections(
        six, report.id, [one.id for one in methods[:4]], actor=context.actor, base=None
    )
    assert [entry.block_id for entry in added.value.placed] == ["first", "sources"]
    assert [(entry.block_id, entry.waits_for) for entry in added.value.waiting] == [
        ("late", ["method 5: Method 5", "method 6: Method 6"])
    ]
    empty = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="None given", sources=[source])
    )
    await reports.updated_report(
        context,
        empty.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    none = await templates.added_sections(six, empty.id, [], actor=context.actor, base=None)
    assert [entry.block_id for entry in none.value.placed] == ["sources"]
    assert [(entry.block_id, entry.waits_for) for entry in none.value.waiting] == [
        ("first", ["method 1: Method 1"]),
        (
            "late",
            [
                "method 1: Method 1",
                "method 5: Method 5",
                "method 6: Method 6",
            ],
        ),
    ]


async def test_add_template_sections_checks_no_method_on_a_report_with_no_source(
    context: ServerContext,
) -> None:
    template = await templates.create_report_template(
        context,
        name="No base",
        outline=Outline(
            methods=["gwp: Climate change"],
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[
                        ComparisonBlock(id="scores", aliases=["@base"], method_ids=["@method1"]),
                        SourceTableBlock(id="sources"),
                    ],
                )
            ],
        ),
    )
    report = await report_stored(context, ReportDocument(id=uuid.uuid4(), title="No source"))
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    added = await templates.added_sections(
        context, report.id, [GWP_ID], actor=context.actor, base=None
    )
    assert [entry.block_id for entry in added.value.placed] == ["sources"]
    assert [(entry.block_id, entry.waits_for) for entry in added.value.waiting] == [
        ("scores", ["a source"])
    ]


async def test_a_template_saved_from_a_report_whose_prompt_cites_no_database_method_stands(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "w", role="reference")
    missing = method_id("fixture > missing > category > unit")
    document = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Prompt study",
            sources=[source],
            groups=[
                NamedGroup(
                    id="findings",
                    title="Findings",
                    blocks=[
                        NarrativeBlock(
                            id="read",
                            title="Read",
                            body=f"The score is {{{{score:w:{missing}}}}}.",
                        )
                    ],
                )
            ],
        ),
    )
    server = registered(context, templates)
    async with Client(server) as client:
        saved = await client.call_tool(
            "create_report_template",
            {"name": "Prompt to be", "report_id": str(document.id)},
        )
    outline = saved.structured_content["value"]["outline"]
    assert outline["methods"] == []
    assert outline["groups"][0]["entries"][0]["kind"] == "narrative"
    assert outline["groups"][0]["entries"][0]["prompt"] == "Read"
    assert outline["groups"][0]["entries"][0]["body"] == ""


async def test_get_report_template_reads_revision_one_after_two_more_writes(
    context: ServerContext,
) -> None:
    server = registered(context, templates)
    async with Client(server) as client:
        made = await client.call_tool("create_report_template", {"name": "First"})
        template_id = str(made.structured_content["value"]["id"])
        await client.call_tool(
            "update_report_template", {"template_id": template_id, "name": "Second"}
        )
        await client.call_tool(
            "update_report_template", {"template_id": template_id, "description": "Third"}
        )
        first = await client.call_tool(
            "get_report_template", {"template_id": template_id, "revision": 1}
        )
        current = await client.call_tool("get_report_template", {"template_id": template_id})
    created = made.structured_content["value"]
    reading = first.structured_content["value"]
    assert reading["document"] == created
    assert len(reading["log"]) == 1
    assert (reading["log"][0]["seq"], reading["log"][0]["message"]) == (
        1,
        "created the template",
    )
    held = current.structured_content["value"]
    assert [entry["message"] for entry in held["log"]] == [
        "created the template",
        "changed the template",
        "changed the template",
    ]
    assert [entry["seq"] for entry in held["log"]] == [1, 2, 3]
    assert held["document"]["name"] == "Second"


async def test_a_stale_base_is_a_conflict_and_leaves_the_template_as_it_was(
    context: ServerContext,
) -> None:
    server = registered(context, templates)
    async with Client(server) as client:
        made = await client.call_tool("create_report_template", {"name": "First"})
        template_id = str(made.structured_content["value"]["id"])
        await client.call_tool(
            "update_report_template",
            {"template_id": template_id, "name": "Second", "base": 1},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "update_report_template",
                {"template_id": template_id, "description": "Stale", "base": 1},
            )
        held = await client.call_tool("get_report_template", {"template_id": template_id})
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "conflict",
        f"report template {template_id} changed since it was read; read it again",
    )
    value = held.structured_content["value"]
    assert (value["document"]["name"], value["document"]["description"]) == ("Second", "")
    assert [entry["seq"] for entry in value["log"]] == [1, 2]


async def test_update_report_template_keeps_unnamed_fields_and_replaces_whole_ones(
    context: ServerContext,
) -> None:
    outline = Outline(
        methods=["gwp: Climate change"],
        groups=[TemplateGroup(id="findings", title="Findings")],
    )
    server = registered(context, templates)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report_template",
            {
                "name": "Hand",
                "description": "One",
                "language": "es",
                "look": "technical",
                "settings": {"text_size": "small", "paper": "letter"},
                "outline": outline.model_dump(mode="json"),
            },
        )
        template_id = str(made.structured_content["value"]["id"])
        named = await client.call_tool(
            "update_report_template",
            {"template_id": template_id, "description": "Two"},
        )
        replaced = await client.call_tool(
            "update_report_template",
            {
                "template_id": template_id,
                "settings": {"margins": "wide"},
                "outline": {"methods": [], "groups": []},
            },
        )
    before = named.structured_content["value"]
    assert (before["name"], before["description"], before["language"], before["look"]) == (
        "Hand",
        "Two",
        "es",
        "technical",
    )
    assert before["settings"]["text_size"] == "small"
    assert before["outline"] == outline.model_dump(mode="json")
    after = replaced.structured_content["value"]
    assert (after["name"], after["description"], after["language"], after["look"]) == (
        "Hand",
        "Two",
        "es",
        "technical",
    )
    assert after["settings"]["text_size"] is None
    assert after["settings"]["margins"] == "wide"
    assert after["outline"] == {"methods": [], "groups": []}


async def test_retiring_and_bringing_back_a_template_are_logged_writes(
    context: ServerContext,
) -> None:
    server = registered(context, templates)
    async with Client(server) as client:
        made = await client.call_tool("create_report_template", {"name": "Firm"})
        template_id = str(made.structured_content["value"]["id"])
        retired = await client.call_tool(
            "update_report_template", {"template_id": template_id, "retired": True}
        )
        held = await client.call_tool("get_report_template", {"template_id": template_id})
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "update_report_template", {"template_id": template_id, "name": "Other"}
            )
        brought = await client.call_tool(
            "update_report_template", {"template_id": template_id, "retired": False}
        )
        with pytest.raises(ToolError) as empty:
            await client.call_tool("update_report_template", {"template_id": template_id})
        read = await client.call_tool("get_report_template", {"template_id": template_id})
    assert retired.structured_content["logged"]["message"] == "retired the template"
    assert held.structured_content["value"]["retired"] is True
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "invalid",
        "the template Firm is retired; update_report_template with retired false brings it back",
    )
    assert brought.structured_content["logged"]["message"] == "brought the template back"
    no_fields = json.loads(str(empty.value))
    assert (no_fields["error"], no_fields["message"]) == (
        "invalid",
        "name at least one of name, description, language, look, settings, outline or retired",
    )
    final = read.structured_content["value"]
    assert final["retired"] is False
    assert [entry["message"] for entry in final["log"]] == [
        "created the template",
        "retired the template",
        "brought the template back",
    ]


async def test_every_template_write_logs_the_actor_it_is_given(context: ServerContext) -> None:
    actor = Actor(kind="person", id="ana", name="Ana")
    created = await templates.saved_template(
        context,
        name="Hand",
        description="",
        report_id=None,
        standing=None,
        language=None,
        look=None,
        settings=None,
        outline=None,
        actor=actor,
    )
    changed = await templates.updated_template(
        context,
        created.value.id,
        name="Renamed",
        description=None,
        language=None,
        look=None,
        settings=None,
        outline=None,
        retired=True,
        actor=actor,
        base=1,
    )
    assert (created.logged.seq, created.logged.message, created.logged.actor) == (
        1,
        "created the template",
        actor,
    )
    assert (changed.logged.seq, changed.logged.message, changed.logged.actor) == (
        2,
        "retired the template",
        actor,
    )


async def test_every_template_write_holds_the_template_lock(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor = Actor(kind="person", id="ana", name="Ana")
    fixed = uuid.uuid4()
    monkeypatch.setattr(templates.uuid, "uuid4", lambda: fixed)
    async with context.lock(fixed):
        starting = asyncio.create_task(
            templates.saved_template(
                context,
                name="Locked",
                description="",
                report_id=None,
                standing=None,
                language=None,
                look=None,
                settings=None,
                outline=None,
                actor=actor,
            )
        )
        await asyncio.sleep(0.01)
        assert not starting.done()
    await starting
    async with context.lock(fixed):
        changing = asyncio.create_task(
            templates.updated_template(
                context,
                fixed,
                name="Renamed",
                description=None,
                language=None,
                look=None,
                settings=None,
                outline=None,
                retired=None,
                actor=actor,
                base=None,
            )
        )
        await asyncio.sleep(0.01)
        assert not changing.done()
    await changing


async def test_a_saved_template_keeps_an_appendix_the_outline_holds_and_refuses_one_it_lacks(
    context: ServerContext,
) -> None:
    document = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Study",
            settings=LookSettings(appendix="findings"),
            groups=[NamedGroup(id="findings", title="Findings")],
        ),
    )
    without = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Study without appendix",
            settings=LookSettings(appendix="missing"),
        ),
    )
    server = registered(context, templates)
    async with Client(server) as client:
        saved = await client.call_tool(
            "create_report_template",
            {"name": "With appendix", "report_id": str(document.id)},
        )
        dropped_saved = await client.call_tool(
            "create_report_template",
            {"name": "Saved without group", "report_id": str(without.id)},
        )
        with pytest.raises(ToolError) as missing:
            await client.call_tool(
                "create_report_template",
                {
                    "name": "Without group",
                    "settings": LookSettings(appendix="missing").model_dump(mode="json"),
                },
            )
        template_id = str(saved.structured_content["value"]["id"])
        with pytest.raises(ToolError) as dropped:
            await client.call_tool(
                "update_report_template",
                {
                    "template_id": template_id,
                    "outline": {"methods": [], "groups": []},
                },
            )
        with pytest.raises(ToolError) as stated:
            await client.call_tool(
                "create_report_template",
                {
                    "name": "Stated without group",
                    "settings": LookSettings(appendix="missing").model_dump(mode="json"),
                    "outline": {"methods": [], "groups": []},
                },
            )
        with pytest.raises(ToolError) as restated:
            await client.call_tool(
                "update_report_template",
                {
                    "template_id": template_id,
                    "settings": LookSettings(appendix="missing").model_dump(mode="json"),
                },
            )
    assert saved.structured_content["value"]["settings"]["appendix"] == "findings"
    assert dropped_saved.structured_content["value"]["settings"]["appendix"] is None
    for caught, names in (
        (missing, "missing"),
        (stated, "missing"),
        (dropped, "findings"),
        (restated, "missing"),
    ):
        refused = json.loads(str(caught.value))
        assert refused["error"] == "invalid"
        assert f"the appendix names group {names}" in refused["message"]


async def test_a_template_written_by_hand_with_every_slot_reads_back_equal(
    context: ServerContext,
) -> None:
    settings = LookSettings(text_size="large", margins="narrow")
    outline = Outline(
        methods=["gwp: Climate change", "water: Water use"],
        groups=[
            TemplateGroup(
                id="body",
                title="Body",
                entries=[
                    ComparisonBlock(
                        id="scores",
                        aliases=["@base", "@cases"],
                        method_ids=["@method1", "@method2"],
                    ),
                    ComparisonBlock(
                        id="all",
                        aliases=["@base", "@cases"],
                        method_ids=["@methods"],
                    ),
                    RollupBlock(
                        id="rollup",
                        aliases=["@base", "@cases"],
                        method_id="@method1",
                        by="stage",
                    ),
                    AttributionBlock(
                        id="difference",
                        base_alias="@base",
                        other_alias="@case",
                        method_id="@method1",
                    ),
                    NarrativeBlock(
                        id="prose",
                        body="Base {{score:@base:@method1}}, total {{total:scores:@method2}}.",
                    ),
                ],
            )
        ],
    )
    expected = ReportTemplate(
        id=uuid.uuid4(),
        name="Hand",
        description="Every slot",
        language="es",
        look="editorial",
        settings=settings,
        outline=outline,
    )
    server = registered(context, templates)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report_template",
            {
                "name": expected.name,
                "description": expected.description,
                "language": expected.language,
                "look": expected.look,
                "settings": expected.settings.model_dump(mode="json"),
                "outline": expected.outline.model_dump(mode="json"),
            },
        )
        read = await client.call_tool(
            "get_report_template", {"template_id": made.structured_content["value"]["id"]}
        )
    assert made.structured_content["value"]["outline"] == expected.outline.model_dump(mode="json")
    assert made.structured_content["value"]["settings"] == settings.model_dump(mode="json")
    assert read.structured_content["value"]["document"] == made.structured_content["value"]


async def test_every_write_checks_the_outline_it_is_given(context: ServerContext) -> None:
    bad = Outline(
        groups=[
            TemplateGroup(
                id="prose",
                title="Prose",
                entries=[NarrativeBlock(id="entry", body="{{part:scores:row}}")],
            )
        ]
    )
    server = registered(context, templates)
    async with Client(server) as client:
        with pytest.raises(ToolError) as created:
            await client.call_tool(
                "create_report_template",
                {"name": "Bad", "outline": bad.model_dump(mode="json")},
            )
        made = await client.call_tool("create_report_template", {"name": "Good"})
        with pytest.raises(ToolError) as updated:
            await client.call_tool(
                "update_report_template",
                {
                    "template_id": made.structured_content["value"]["id"],
                    "outline": bad.model_dump(mode="json"),
                },
            )
    for caught in (created, updated):
        refused = json.loads(str(caught.value))
        assert refused["error"] == "invalid"
        assert "entry entry" in refused["message"]
        assert "names a row, a parameter or a run" in refused["message"]


async def test_add_template_sections_fills_a_report_like_one_built_by_hand(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, frame = linked_stored
    first_source = await source_of(context, widget, "s", role="reference")
    first = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="First",
            sources=[first_source],
            groups=[
                NamedGroup(
                    id="findings",
                    title="Findings",
                    blocks=[
                        ContributionBlock(
                            id="parts", alias="s", method_id=GWP_ID, by="process", show_as="chart"
                        ),
                        ComparisonBlock(id="scores", aliases=["s"], method_ids=[GWP_ID, WATER_ID]),
                        KeyResultBlock(id="headline", alias="s", method_id=GWP_ID),
                    ],
                )
            ],
        ),
    )
    second_source = await source_of(context, frame, "t", role="reference")
    second = await report_stored(
        context,
        ReportDocument(id=uuid.uuid4(), title="Second", sources=[second_source]),
    )
    hand = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Second",
            sources=[second_source],
            groups=[
                NamedGroup(
                    id="findings",
                    title="Findings",
                    blocks=[
                        ContributionBlock(
                            id="parts", alias="t", method_id=GWP_ID, by="process", show_as="chart"
                        ),
                        ComparisonBlock(id="scores", aliases=["t"], method_ids=[GWP_ID, WATER_ID]),
                        KeyResultBlock(id="headline", alias="t", method_id=GWP_ID),
                    ],
                )
            ],
        ),
    )
    server = registered(context, reports, templates)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report_template", {"name": "Firm", "report_id": str(first.id)}
        )
        template_id = made.structured_content["value"]["id"]
        await client.call_tool(
            "update_report", {"report_id": str(second.id), "template": template_id}
        )
        added = await client.call_tool(
            "add_template_sections",
            {"report_id": str(second.id), "method_ids": [GWP_ID, WATER_ID]},
        )
        stored = await context.reports.get_report(second.id)
        again = await client.call_tool(
            "add_template_sections",
            {"report_id": str(second.id), "method_ids": [GWP_ID, WATER_ID]},
        )
        after = await context.reports.get_report(second.id)
    value = added.structured_content["value"]
    assert value["placed"] == [
        {"group_id": "findings", "block_id": "parts"},
        {"group_id": "findings", "block_id": "scores"},
        {"group_id": "findings", "block_id": "headline"},
    ]
    assert value["waiting"] == []
    assert value["seq"] == stored.seq
    assert value["logged"]["message"] == ("added 3 blocks from the template Firm")
    repeat = again.structured_content["value"]
    assert (repeat["placed"], repeat["waiting"], repeat["logged"]) == ([], [], None)
    assert repeat["seq"] == stored.seq
    assert after == stored
    hydrated = await hydrate_report(context, stored)
    handmade = await hydrate_report(context, await context.reports.get_report(hand.id))
    assert hydrated.figures == handmade.figures
    for block_id in ("parts", "scores", "headline"):
        assert hydrated.blocks[block_id] == handmade.blocks[block_id]


async def test_add_template_sections_refuses_with_nothing_written(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "t", role="reference")
    bare = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Bare", sources=[source])
    )
    server = registered(context, reports, templates)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "add_template_sections",
                {"report_id": str(bare.id), "method_ids": [GWP_ID]},
            )
        before = await context.reports.get_report(bare.id)
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "invalid",
        f"report {bare.id} has no template; update_report takes one",
    )
    assert await context.reports.get_report(bare.id) == before
    spanish = await templates.create_report_template(
        context,
        name="Informe",
        language="es",
        outline=Outline(methods=["gwp: Climate change"], groups=[]),
    )
    two = await templates.create_report_template(
        context,
        name="Two methods",
        outline=Outline(methods=["gwp: Climate change", "water: Water use"], groups=[]),
    )
    async with Client(server) as client:
        await client.call_tool(
            "update_report",
            {"report_id": str(bare.id), "template": str(spanish.value.id)},
        )
        before = await context.reports.get_report(bare.id)
        with pytest.raises(ToolError) as language:
            await client.call_tool(
                "add_template_sections",
                {"report_id": str(bare.id), "method_ids": [GWP_ID]},
            )
        assert await context.reports.get_report(bare.id) == before
        await client.call_tool(
            "update_report",
            {"report_id": str(bare.id), "template": str(two.value.id)},
        )
        before = await context.reports.get_report(bare.id)
        for method_ids, message in (
            ([GWP_ID, WATER_ID, GWP_ID], "the outline takes 2 methods and 3 are given"),
            ([GWP_ID, GWP_ID], f"method {GWP_ID} is given twice"),
            (
                [GWP_ID, method_id("fixture > missing > category > unit")],
                "the database of t holds no method "
                f"{method_id('fixture > missing > category > unit')}",
            ),
        ):
            with pytest.raises(ToolError) as refused_call:
                await client.call_tool(
                    "add_template_sections",
                    {"report_id": str(bare.id), "method_ids": method_ids},
                )
            answer = json.loads(str(refused_call.value))
            assert (answer["error"], answer["message"]) == ("invalid", message)
            assert await context.reports.get_report(bare.id) == before
    refused_language = json.loads(str(language.value))
    assert (refused_language["error"], refused_language["message"]) == (
        "invalid",
        f"report {bare.id} is in English and the template Informe in Spanish; "
        "its sections are written in its language",
    )


async def test_add_template_sections_refuses_a_stale_base_as_the_report_conflict(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "t", role="reference")
    report = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Second", sources=[source])
    )
    template = await templates.create_report_template(
        context,
        name="Two methods",
        outline=Outline(methods=["gwp: Climate change", "water: Water use"], groups=[]),
    )
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    before = await context.reports.get_report(report.id)
    with pytest.raises(Conflict) as caught:
        await templates.added_sections(
            context,
            report.id,
            [GWP_ID, WATER_ID],
            actor=context.actor,
            base=before.seq - 1,
        )
    assert str(caught.value) == (f"report {report.id} changed since it was read; read it again")
    assert await context.reports.get_report(report.id) == before


async def test_add_template_sections_names_one_block_in_the_log(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "t", role="reference")
    report = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Single", sources=[source])
    )
    template = await templates.create_report_template(
        context,
        name="Single",
        outline=Outline(
            methods=["gwp: Climate change"],
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[KeyResultBlock(id="headline", alias="@base", method_id="@method1")],
                )
            ],
        ),
    )
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    await templates.update_report_template(
        context,
        str(template.value.id),
        outline=Outline(),
    )
    added = await templates.added_sections(
        context, report.id, [GWP_ID], actor=context.actor, base=None
    )
    assert added.value.logged is not None
    assert added.value.logged.message == "added 1 block from the template Single"


async def test_added_sections_holds_the_report_lock(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "t", role="reference")
    report = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Locked", sources=[source])
    )
    template = await templates.create_report_template(context, name="Empty")
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    async with context.lock(report.id):
        adding = asyncio.create_task(
            templates.added_sections(context, report.id, [], actor=context.actor, base=None)
        )
        await asyncio.sleep(0.01)
        assert not adding.done()
    answer = await adding
    assert (answer.value.placed, answer.value.logged) == ([], None)


async def test_a_monte_carlo_entry_waits_for_a_fitting_run_and_lands_in_its_place(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    running = dataclasses.replace(context, runs=MemoryRuns())
    source = await source_of(running, frame, "t", role="reference")
    report = await report_stored(
        running, ReportDocument(id=uuid.uuid4(), title="Run", sources=[source])
    )
    template = await templates.create_report_template(
        running,
        name="Run template",
        outline=Outline(
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[
                        MonteCarloEntry(id="spread", title="Spread"),
                        SourceTableBlock(id="sources"),
                    ],
                )
            ]
        ),
    )
    await reports.updated_report(
        running,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=running.actor,
        base=None,
        template=str(template.value.id),
    )
    first = await templates.added_sections(running, report.id, [], actor=running.actor, base=None)
    assert [entry.block_id for entry in first.value.placed] == ["sources"]
    assert (first.value.waiting[0].block_id, first.value.waiting[0].waits_for) == (
        "spread",
        ["a finished Monte Carlo run"],
    )
    held = await hydrate_source(running, source, source.alias, "en")
    moved = await posted_run(running, held, at_hash="0" * 64)
    await running.runs.update_run(moved.id, RunPatch(status="done", result=a_result(4.2)))
    waiting = await templates.added_sections(running, report.id, [], actor=running.actor, base=None)
    assert waiting.value.placed == []
    assert [entry.block_id for entry in waiting.value.waiting] == ["spread"]
    run = await finished_run(running, source)
    placed = await templates.added_sections(running, report.id, [], actor=running.actor, base=None)
    assert [entry.block_id for entry in placed.value.placed] == ["spread"]
    assert placed.value.waiting == []
    assert placed.value.logged is not None
    assert placed.value.logged.message == "added 1 block from the template Run template"
    stored = await running.reports.get_report(report.id)
    group, block = stored.document.block("spread")
    assert [one.id for one in group.blocks] == ["spread", "sources"]
    assert isinstance(block, SensitivityBlock)
    assert block.run_id == run.id


async def test_a_monte_carlo_entry_of_a_case_takes_that_sources_run(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, frame = linked_stored
    runs = RecordingRuns()
    running = dataclasses.replace(context, runs=runs)
    base_source = await source_of(running, frame, "base", role="reference")
    case_source = await source_of(running, widget, "other")
    report = await report_stored(
        running,
        ReportDocument(
            id=uuid.uuid4(),
            title="Case run",
            sources=[base_source, case_source],
        ),
    )
    template = await templates.create_report_template(
        running,
        name="Case run template",
        outline=Outline(
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[MonteCarloEntry(id="spread", title="Spread", alias="@case")],
                )
            ]
        ),
    )
    await reports.updated_report(
        running,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=running.actor,
        base=None,
        template=str(template.value.id),
    )
    base_run = await finished_run(running, base_source)
    runs.asked.clear()
    waited = await templates.added_sections(running, report.id, [], actor=running.actor, base=None)
    assert waited.value.placed == []
    assert [(entry.block_id, entry.waits_for) for entry in waited.value.waiting] == [
        ("spread", ["a finished Monte Carlo run"])
    ]
    assert runs.asked == [widget.id]
    case_run = await finished_run(running, case_source)
    runs.asked.clear()
    placed = await templates.added_sections(running, report.id, [], actor=running.actor, base=None)
    assert [entry.block_id for entry in placed.value.placed] == ["spread"]
    assert placed.value.waiting == []
    assert runs.asked == [widget.id]
    stored = await running.reports.get_report(report.id)
    _, block = stored.document.block("spread")
    assert isinstance(block, SensitivityBlock)
    assert (block.alias, block.run_id) == ("other", case_run.id)
    assert block.run_id != base_run.id
    runs.asked.clear()
    again = await templates.added_sections(running, report.id, [], actor=running.actor, base=None)
    assert (again.value.placed, again.value.waiting, runs.asked) == ([], [], [])


async def test_standing_prose_citing_a_placed_chart_total_lands_pinned(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "t", role="reference")
    report = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Prose", sources=[source])
    )
    template = await templates.create_report_template(
        context,
        name="Prose template",
        outline=Outline(
            methods=["gwp: Climate change"],
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[
                        ContributionBlock(
                            id="parts", alias="@base", method_id="@method1", by="process"
                        ),
                        NarrativeBlock(
                            id="read", title="Read", body="The total is {{total:parts}}."
                        ),
                    ],
                )
            ],
        ),
    )
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    added = await templates.added_sections(
        context, report.id, [GWP_ID], actor=context.actor, base=None
    )
    assert [entry.block_id for entry in added.value.placed] == ["parts", "read"]
    stored = await context.reports.get_report(report.id)
    _, block = stored.document.block("read")
    assert isinstance(block, NarrativeBlock)
    assert "total:parts" in block.pinned
    hydrated = await hydrate_report(context, stored)
    assert hydrated.blocks["read"].check.missing == []


async def test_standing_prose_citing_a_missing_metadata_key_waits_then_lands(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "t", role="reference")
    report = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Norma", sources=[source])
    )
    template = await templates.create_report_template(
        context,
        name="Norma template",
        outline=Outline(
            groups=[
                TemplateGroup(
                    id="notes",
                    title="Notes",
                    entries=[
                        NarrativeBlock(
                            id="norma",
                            title="Norma",
                            body="The mark is {{meta:@base:norma}}.",
                        )
                    ],
                )
            ]
        ),
    )
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    before = await context.reports.get_report(report.id)
    waiting = await templates.added_sections(context, report.id, [], actor=context.actor, base=None)
    assert waiting.value.placed == []
    assert waiting.value.logged is None
    assert waiting.value.seq == before.seq
    assert await context.reports.get_report(report.id) == before
    [entry] = waiting.value.waiting
    assert (entry.group_id, entry.block_id, entry.title) == ("notes", "norma", "Norma")
    assert len(entry.waits_for) == 1
    assert entry.waits_for[0].startswith("the figure ")
    assert "norma" in entry.waits_for[0]
    server = registered(context, reports, templates)
    async with Client(server) as client:
        await client.call_tool(
            "update_report_source",
            {
                "report_id": str(report.id),
                "alias": "t",
                "metadata": {"norma": "Firm standard"},
            },
        )
    landed = await templates.added_sections(context, report.id, [], actor=context.actor, base=None)
    assert [placed.block_id for placed in landed.value.placed] == ["norma"]
    assert landed.value.waiting == []
    stored = await context.reports.get_report(report.id)
    _, block = stored.document.block("norma")
    assert isinstance(block, NarrativeBlock)
    assert "meta:t:norma" in block.pinned
    hydrated = await hydrate_report(context, stored)
    assert hydrated.blocks["norma"].check.missing == []


async def test_added_template_sections_reads_values_once_only_where_prose_is_placed(
    context: ServerContext,
    linked_stored: tuple[ProductSystem, ProductSystem],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _widget, frame = linked_stored
    calls: list[uuid.UUID] = []
    original = templates.narrative_values
    hydrated_calls: list[str] = []
    original_hydrate = templates.hydrate_source

    async def counted(held: ServerContext, document: ReportDocument) -> dict:
        calls.append(document.id)
        return await original(held, document)

    monkeypatch.setattr(templates, "narrative_values", counted)
    monkeypatch.setattr(reports, "narrative_values", counted)

    async def counted_hydrate(
        held: ServerContext, source: SourceRef, label: str, language: str
    ) -> object:
        hydrated_calls.append(source.alias)
        return await original_hydrate(held, source, label, language)

    monkeypatch.setattr(templates, "hydrate_source", counted_hydrate)
    prose_source = await source_of(context, frame, "t", role="reference")
    prose = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Prose", sources=[prose_source])
    )
    prose_template = await templates.create_report_template(
        context,
        name="Prose",
        outline=Outline(
            methods=["gwp: Climate change"],
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[
                        NarrativeBlock(
                            id="read",
                            title="Read",
                            body="Score {{score:@base:@method1}}.",
                        )
                    ],
                )
            ],
        ),
    )
    prompt_source = await source_of(context, frame, "u", role="reference")
    prompted = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Prompt", sources=[prompt_source])
    )
    prompt_template = await templates.create_report_template(
        context,
        name="Prompt",
        outline=Outline(
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[NarrativeBlock(id="read", title="Read", prompt="Write it.")],
                )
            ]
        ),
    )
    existing_source = await source_of(context, frame, "v", role="reference")
    existing = await report_stored(
        context,
        ReportDocument(
            id=uuid.uuid4(),
            title="Existing",
            sources=[existing_source],
            groups=[
                NamedGroup(id="findings", title="Findings", blocks=[SourceTableBlock(id="read")])
            ],
        ),
    )
    existing_template = await templates.create_report_template(
        context,
        name="Existing",
        outline=Outline(
            groups=[
                TemplateGroup(
                    id="findings",
                    title="Findings",
                    entries=[MonteCarloEntry(id="read", title="Spread")],
                )
            ]
        ),
    )
    for report, template, methods in (
        (prose, prose_template, [GWP_ID]),
        (prompted, prompt_template, []),
        (existing, existing_template, []),
    ):
        await reports.updated_report(
            context,
            report.id,
            title=None,
            description=None,
            look=None,
            cover=None,
            language=None,
            settings=None,
            actor=context.actor,
            base=None,
            template=str(template.value.id),
        )
        await templates.added_sections(context, report.id, methods, actor=context.actor, base=None)
    assert calls == [prose.id]
    assert hydrated_calls == []


async def test_waiting_prose_leaves_no_empty_section_and_keeps_other_sections(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    _widget, frame = linked_stored
    source = await source_of(context, frame, "t", role="reference")
    report = await report_stored(
        context, ReportDocument(id=uuid.uuid4(), title="Sections", sources=[source])
    )
    template = await templates.create_report_template(
        context,
        name="Sections template",
        outline=Outline(
            groups=[
                TemplateGroup(
                    id="notes",
                    title="Notes",
                    entries=[
                        NarrativeBlock(
                            id="norma",
                            title="Norma",
                            body="The mark is {{meta:@base:norma}}.",
                        )
                    ],
                ),
                TemplateGroup(
                    id="data",
                    title="Data",
                    entries=[SourceTableBlock(id="sources")],
                ),
            ]
        ),
    )
    await reports.updated_report(
        context,
        report.id,
        title=None,
        description=None,
        look=None,
        cover=None,
        language=None,
        settings=None,
        actor=context.actor,
        base=None,
        template=str(template.value.id),
    )
    added = await templates.added_sections(context, report.id, [], actor=context.actor, base=None)
    assert [entry.block_id for entry in added.value.placed] == ["sources"]
    assert [entry.block_id for entry in added.value.waiting] == ["norma"]
    stored = await context.reports.get_report(report.id)
    assert [group.id for group in stored.document.groups] == ["data"]


async def test_template_tool_descriptions_state_their_guidance(context: ServerContext) -> None:
    server = registered(context, templates)
    async with Client(server) as client:
        described = {tool.name: tool.description for tool in await client.list_tools()}
    effects = {
        tool.name: effect_of(tool.annotations, tool.tags) for tool in await server.list_tools()
    }
    assert effects["add_template_sections"] == "write"
    for name in (
        "list_report_templates",
        "get_report_template",
        "create_report_template",
        "update_report_template",
        "add_template_sections",
    ):
        assert described[name] is not None
        assert len(described[name]) < (700 if name == "add_template_sections" else 900)
    create = described["create_report_template"]
    for fact in ("@base", "@cases", "@case", "@method1", "methods", "standing"):
        assert fact in create
    assert "each method the sections ask for, in order" in described["get_report_template"]
    add = described["add_template_sections"]
    for fact in ("method_ids", "get_report_template", "left as it is", "waiting", "again"):
        assert fact in add
