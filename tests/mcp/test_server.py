from __future__ import annotations

import dataclasses
import re

from fastmcp import Client, FastMCP
from mcp.types import Implementation

from ecosemantic.compute.words import WORDS
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.server import INSTRUCTIONS, build_server

SIGN = re.compile(r"negative\s+(?:input|amount)|negate", re.IGNORECASE)
STANDARDS = (
    re.compile(r"EN\s*15804", re.IGNORECASE),
    re.compile(r"ISO\s*14067", re.IGNORECASE),
    re.compile(r"ISO\s*14044", re.IGNORECASE),
    re.compile(r"module\s+D", re.IGNORECASE),
    re.compile(r"\bEPD\b", re.IGNORECASE),
)
PUBLISHED_METHODS = (re.compile(r"IPCC\s+2021\s*\(ISO\s+14067\)", re.IGNORECASE),)


def strings_in(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in strings_in(item)]
    if isinstance(value, list):
        return [text for item in value for text in strings_in(item)]
    return []


async def served_texts(server: FastMCP) -> list[tuple[str, str]]:
    texts: list[tuple[str, str]] = []
    async with Client(server) as client:
        texts.append(("instructions", client.instructions or ""))
        for tool in await client.list_tools():
            texts.append((f"tool {tool.name}", tool.description or ""))
            for label, schema in (("input", tool.input_schema), ("output", tool.output_schema)):
                texts.extend((f"{tool.name} {label} schema", text) for text in strings_in(schema))
        for resource in await client.list_resources():
            uri = str(resource.uri)
            texts.append((f"resource {uri} description", resource.description or ""))
            for content in await client.read_resource(resource.uri):
                text = getattr(content, "text", None)
                if isinstance(text, str):
                    texts.append((f"resource {uri}", text))
    for key, languages in WORDS.items():
        for language, text in languages.items():
            texts.append((f"words {key} {language}", text))
    return texts


async def test_no_served_text_asks_for_a_sign(full_server: FastMCP) -> None:
    offending = [
        (where, sentence, match.group(0))
        for where, text in await served_texts(full_server)
        for sentence in re.split(r"(?<=[.!?])\s+|\n", text)
        if "refus" not in sentence.lower()
        for match in SIGN.finditer(sentence)
    ]
    assert offending == []


async def test_no_served_text_names_a_standard(full_server: FastMCP) -> None:
    offending = []
    for where, text in await served_texts(full_server):
        without_methods = text
        for method in PUBLISHED_METHODS:
            without_methods = method.sub("", without_methods)
        for pattern in STANDARDS:
            for match in pattern.finditer(without_methods):
                offending.append((where, match.group(0)))
    assert offending == []


async def test_server_builds_and_serves_no_tools_yet() -> None:
    server = build_server()
    assert isinstance(server, FastMCP)
    async with Client(server) as client:
        assert await client.list_tools() == []


async def test_server_names_itself() -> None:
    server = build_server()
    assert server.name == "ecosemantic"
    assert server.version


def test_the_instructions_name_the_install_tools() -> None:
    assert "list_sources" in INSTRUCTIONS
    assert "install_database" in INSTRUCTIONS


def test_the_instructions_name_the_template_tools() -> None:
    for name in (
        "list_report_templates",
        "get_report_template",
        "create_report_template",
        "update_report_template",
        "add_template_sections",
    ):
        assert name in INSTRUCTIONS


def test_the_instructions_state_what_a_source_reports_separately() -> None:
    assert "reported_separately holds avoided_products, true or false" in INSTRUCTIONS
    assert "counted, avoided products lower the total" in INSTRUCTIONS
    assert (
        "A result per another unit is another product system that takes the first by a conversion."
        in INSTRUCTIONS
    )
    assert "takes reported_separately to sample" in INSTRUCTIONS


def test_the_instructions_say_a_run_samples_without_what_is_reported_separately() -> None:
    assert (
        "takes reported_separately to sample the model without what is reported separately"
        in INSTRUCTIONS
    )


async def test_start_monte_carlo_says_a_run_counts_what_it_leaves_unsaid(
    full_server: FastMCP,
) -> None:
    async with Client(full_server) as client:
        tools = {tool.name: tool.description or "" for tool in await client.list_tools()}
    assert (
        "reported_separately says what the run leaves out of its total: avoided_products, true "
        "or false, and stages, with no label; what it leaves unsaid is counted, so a run that "
        "says nothing samples the whole model."
    ) in tools["start_monte_carlo"]


async def test_the_served_text_of_a_report_names_reported_separately_without_old_words(
    full_server: FastMCP,
) -> None:
    names = (
        "create_report_source",
        "update_report_source",
        "create_report_block",
        "check_report",
        "start_monte_carlo",
    )
    texts = [
        text
        for where, text in await served_texts(full_server)
        if where == "instructions" or where in {f"tool {name}" for name in names}
    ]
    report_text = "\n".join(texts)
    assert "reported_separately" in report_text
    assert "apart" not in report_text.lower()
    assert "per_parameter" not in report_text


async def test_the_server_keeps_the_client_that_introduced_itself(
    context: ServerContext,
) -> None:
    held = dataclasses.replace(context, client={})
    introducing = Implementation(name="Claude Desktop", version="1.2.3")
    # a client that introduces itself with the initialize handshake rather than by discovering
    async with Client(build_server(held), client_info=introducing, mode="legacy"):
        pass
    assert held.client == {"name": "Claude Desktop", "version": "1.2.3"}


def test_the_instructions_except_arrange_graph_from_the_log_entry_rule() -> None:
    assert (
        "Every write but arrange_graph appends one entry to the product system's log and returns "
        "it; arrange_graph changes only where cards are drawn." in INSTRUCTIONS
    )
